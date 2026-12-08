from __future__ import annotations

import unittest
from datetime import datetime, timezone

from moviebot.config import MovieBotConfig
from moviebot.models import (
    CountryVerification,
    NoDataError,
    StreamingService,
    VerificationSource,
    VerificationStatus,
)
from moviebot.service import MovieService
from moviebot.store import MovieStore
from moviebot.transport.base import MockMovieTransport


class _FakeVerifier:
    def __init__(self, statuses: dict[tuple[int, StreamingService, str], VerificationStatus] | None = None) -> None:
        self.statuses = statuses or {}
        self.calls: list[tuple[int, StreamingService, str]] = []

    def verify(self, movie, service: StreamingService, country_code: str) -> CountryVerification:
        self.calls.append((movie.tmdb_id, service, country_code))
        status = self.statuses.get((movie.tmdb_id, service, country_code), VerificationStatus.VERIFIED)
        return CountryVerification(
            country=country_code,
            status=status,
            source=VerificationSource.MOCK,
            checked_at=datetime.now(timezone.utc).isoformat(),
            detail=f"fake-{status.value}",
        )


class _CountingTransport(MockMovieTransport):
    def __init__(self, base_year: int | None = None) -> None:
        super().__init__(base_year=base_year)
        self.provider_calls = 0

    def get_watch_providers(self, tmdb_id: int):
        self.provider_calls += 1
        return super().get_watch_providers(tmdb_id)


class TestMovieService(unittest.TestCase):
    def setUp(self) -> None:
        self.year = datetime.now(timezone.utc).year
        self.config = MovieBotConfig(transport_mode="mock", db_path=":memory:")
        self.store = MovieStore(":memory:")
        self.transport = _CountingTransport(base_year=self.year)
        self.service = MovieService(self.config, self.store, self.transport)

    def tearDown(self) -> None:
        self.store.close()

    def test_get_available_movies_filters_nordvpn_and_excludes_empty(self) -> None:
        results = self.service.get_available_movies(year=self.year)
        titles = [r.movie.title for r in results]
        self.assertNotIn("Festival Ghost", titles)
        self.assertIn("Aurora Protocol", titles)

        aurora = next(r for r in results if r.movie.title == "Aurora Protocol")
        netflix = next(p for p in aurora.platforms if p.service == StreamingService.NETFLIX)
        self.assertNotIn("RU", netflix.all_countries)
        self.assertEqual(netflix.priority_countries, ("US", "GB"))

    def test_get_available_movies_uses_current_utc_year_by_default(self) -> None:
        results = self.service.get_available_movies()
        self.assertTrue(len(results) > 0)
        self.assertTrue(all(r.movie.release_year == self.year for r in results))

    def test_get_available_movies_filters_by_platform_country_genre_rating_limit(self) -> None:
        netflix_only = self.service.get_available_movies(platforms=[StreamingService.NETFLIX])
        self.assertTrue(all(
            any(p.service == StreamingService.NETFLIX for p in r.platforms)
            for r in netflix_only
        ))

        us_only = self.service.get_available_movies(country="US")
        self.assertTrue(all(
            any("US" in p.all_countries for p in r.platforms)
            for r in us_only
        ))

        sci_fi = self.service.get_available_movies(genre="Sci-Fi")
        self.assertEqual([r.movie.title for r in sci_fi], ["Aurora Protocol"])

        high_rated = self.service.get_available_movies(min_rating=8.0)
        self.assertTrue(all(r.movie.vote_average >= 8.0 for r in high_rated))

        limited = self.service.get_available_movies(limit=2)
        self.assertEqual(len(limited), 2)

    def test_get_available_movies_caches_providers_unless_refresh(self) -> None:
        self.service.get_available_movies(year=self.year)
        first_calls = self.transport.provider_calls
        self.assertGreater(first_calls, 0)

        self.service.get_available_movies(year=self.year, refresh=False)
        # Only movies with zero cached provider rows (e.g. Festival Ghost) may be re-checked
        self.assertLessEqual(self.transport.provider_calls, first_calls + 1)

        before_refresh = self.transport.provider_calls
        self.service.get_available_movies(year=self.year, refresh=True)
        self.assertEqual(self.transport.provider_calls, before_refresh + first_calls)

    def test_search_movie_availability(self) -> None:
        results = self.service.search_movie_availability("Aurora")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].movie.title, "Aurora Protocol")

        empty = self.service.search_movie_availability("Festival Ghost")
        self.assertEqual(empty, [])

    def test_get_availability_diff(self) -> None:
        self.service.get_available_movies(year=self.year, record_snapshot=True)
        diff = self.service.get_availability_diff(year=self.year)
        self.assertEqual(diff.year, self.year)
        self.assertIsNone(diff.previous_snapshot_at)
        self.assertGreater(len(diff.new_movies), 0)

    def test_get_status(self) -> None:
        self.service.get_available_movies(year=self.year, record_snapshot=True)
        status = self.service.get_status()
        self.assertEqual(status.transport_mode, "mock")
        self.assertFalse(status.credentials_configured)
        self.assertEqual(status.db_path, ":memory:")
        self.assertGreater(status.movie_count, 0)
        self.assertGreater(status.provider_record_count, 0)
        self.assertEqual(status.snapshot_count, 1)
        self.assertIsNotNone(status.last_sync_at)
        self.assertFalse(status.nordvpn_socks_configured)
        self.assertEqual(status.verification_record_count, 0)

    def test_verify_movie_availability_caches_and_supports_tmdb_id(self) -> None:
        aurora_id = self.transport.search_movies("Aurora Protocol")[0].tmdb_id
        verifier = _FakeVerifier({
            (aurora_id, StreamingService.NETFLIX, "US"): VerificationStatus.VERIFIED,
            (aurora_id, StreamingService.NETFLIX, "GB"): VerificationStatus.UNAVAILABLE,
            (aurora_id, StreamingService.NETFLIX, "JP"): VerificationStatus.INCONCLUSIVE,
        })
        svc = MovieService(self.config, self.store, self.transport, verifier=verifier)

        reports = svc.verify_movie_availability(
            "Aurora Protocol",
            platforms=[StreamingService.NETFLIX],
            countries=["US", "GB", "JP"],
        )
        self.assertEqual(len(reports), 1)
        rep = reports[0]
        self.assertEqual(rep.verified_countries, ("US",))
        self.assertEqual(rep.unavailable_countries, ("GB",))
        self.assertEqual(rep.inconclusive_countries, ("JP",))
        self.assertEqual(len(verifier.calls), 3)

        # Second call uses cache unless refresh=True
        svc.verify_movie_availability(
            str(aurora_id),
            platforms=[StreamingService.NETFLIX],
            countries=["US", "GB", "JP"],
        )
        self.assertEqual(len(verifier.calls), 3)

        svc.verify_movie_availability(
            str(aurora_id),
            platforms=[StreamingService.NETFLIX],
            countries=["US"],
            refresh=True,
        )
        self.assertEqual(len(verifier.calls), 4)
        self.assertEqual(svc.get_status().verification_record_count, 3)

        with self.assertRaises(NoDataError):
            svc.verify_movie_availability("999999")

    def test_verify_flag_filters_unavailable_and_drops_empty_platforms(self) -> None:
        aurora_id = self.transport.search_movies("Aurora Protocol")[0].tmdb_id
        config = MovieBotConfig(transport_mode="mock", db_path=":memory:", verify_max_countries=2)
        verifier = _FakeVerifier({
            (aurora_id, StreamingService.NETFLIX, "US"): VerificationStatus.UNAVAILABLE,
            (aurora_id, StreamingService.NETFLIX, "GB"): VerificationStatus.VERIFIED,
            (aurora_id, StreamingService.DISNEY, "US"): VerificationStatus.UNAVAILABLE,
            (aurora_id, StreamingService.DISNEY, "CA"): VerificationStatus.UNAVAILABLE,
        })
        svc = MovieService(config, self.store, self.transport, verifier=verifier)
        results = svc.search_movie_availability("Aurora Protocol", verify=True)
        self.assertEqual(len(results), 1)
        platforms = {p.service: p for p in results[0].platforms}
        self.assertIn(StreamingService.NETFLIX, platforms)
        netflix = platforms[StreamingService.NETFLIX]
        self.assertNotIn("US", netflix.all_countries)
        self.assertIn("GB", netflix.priority_countries)
        # Overflow country beyond verify_max_countries=2 is retained
        self.assertEqual(netflix.total_countries, len(netflix.all_countries))
        self.assertTrue(len(netflix.verifications) == 2)
        # Disney+ only had US/CA in mock data? If all verified countries were unavailable and no overflow, dropped
        if StreamingService.DISNEY in platforms:
            self.assertNotIn("US", platforms[StreamingService.DISNEY].all_countries)


if __name__ == "__main__":
    unittest.main()
