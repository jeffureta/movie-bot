import json
import unittest

from moviebot.models import Movie, StreamingService, VerificationSource, VerificationStatus
from moviebot.verify.justwatch import JustWatchLiveVerifier


def _make_movie(title: str = "Aurora Protocol", release_date: str = "2024-03-15") -> Movie:
    year = int(release_date[:4]) if len(release_date) >= 4 and release_date[:4].isdigit() else None
    return Movie(
        tmdb_id=900001,
        title=title,
        release_date=release_date,
        release_year=year,
        overview="",
        vote_average=7.5,
        vote_count=100,
        popularity=10.0,
        genres=("Action",),
    )


def _graphql_response(edges: list[dict]) -> bytes:
    return json.dumps({"data": {"popularTitles": {"edges": edges}}}).encode("utf-8")


class TestJustWatchLiveVerifier(unittest.TestCase):
    def test_verify_flatrate_match_returns_verified(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.netflix.com/title/81234567",
                            "package": {"shortName": "nfx"},
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(), StreamingService.NETFLIX, "US")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)
        self.assertEqual(res.source, VerificationSource.JUSTWATCH_GRAPHQL)
        self.assertEqual(res.country, "US")

    def test_verify_ignores_rent_or_buy_offers(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "RENT",
                            "standardWebURL": "https://www.amazon.com/gp/video/detail/B001",
                            "package": {"shortName": "amp"},
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(), StreamingService.AMAZON, "US")
        self.assertEqual(res.status, VerificationStatus.UNAVAILABLE)

    def test_verify_year_tolerance_plus_minus_one(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol!", "originalReleaseYear": 2025},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.disneyplus.com/movies/aurora",
                            "package": {"shortName": "dnp"},
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(release_date="2024-01-01"), StreamingService.DISNEY, "GB")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)

    def test_verify_request_error_returns_inconclusive(self) -> None:
        def failing_req(url, body, headers, timeout):
            raise OSError("network down")

        verifier = JustWatchLiveVerifier(request_fn=failing_req)
        res = verifier.verify(_make_movie(), StreamingService.PARAMOUNT, "US")
        self.assertEqual(res.status, VerificationStatus.INCONCLUSIVE)
        self.assertEqual(res.source, VerificationSource.JUSTWATCH_GRAPHQL)

    def test_resolve_netflix_title_id(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.netflix.com/watch/81234567?trackId=123",
                            "package": {"shortName": "nfx"},
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        self.assertEqual(verifier.resolve_netflix_title_id(_make_movie(), "US"), "81234567")

    def test_verify_extracts_english_audio_and_subtitles(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.amazon.com/gp/video/detail/B001",
                            "package": {"shortName": "amp"},
                            "audioLanguages": ["en", "fr"],
                            "subtitleLanguages": ["en"],
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(), StreamingService.AMAZON, "FR")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)
        self.assertTrue(res.has_english_audio)
        self.assertTrue(res.has_english_subtitles)

    def test_verify_detects_no_english_audio_or_subtitles(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.amazon.fr/gp/video/detail/B001",
                            "package": {"shortName": "amp"},
                            "audioLanguages": ["fr"],
                            "subtitleLanguages": ["fr"],
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(), StreamingService.AMAZON, "FR")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)
        self.assertFalse(res.has_english_audio)
        self.assertFalse(res.has_english_subtitles)

    def test_verify_missing_language_fields_leave_none(self) -> None:
        payload = _graphql_response([
            {
                "node": {
                    "content": {"title": "Aurora Protocol", "originalReleaseYear": 2024},
                    "offers": [
                        {
                            "monetizationType": "FLATRATE",
                            "standardWebURL": "https://www.amazon.com/gp/video/detail/B001",
                            "package": {"shortName": "amp"},
                        }
                    ],
                }
            }
        ])
        verifier = JustWatchLiveVerifier(request_fn=lambda url, body, headers, timeout: payload)
        res = verifier.verify(_make_movie(), StreamingService.AMAZON, "US")
        self.assertIsNone(res.has_english_audio)
        self.assertIsNone(res.has_english_subtitles)


if __name__ == "__main__":
    unittest.main()
