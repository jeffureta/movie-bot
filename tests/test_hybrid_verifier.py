import unittest
from unittest.mock import MagicMock

from moviebot.config import MovieBotConfig
from moviebot.models import (
    CountryVerification,
    Movie,
    StreamingService,
    VerificationSource,
    VerificationStatus,
)
from moviebot.verify import (
    AvailabilityVerifier,
    HybridAvailabilityVerifier,
    MockAvailabilityVerifier,
    build_verifier,
)


def _make_movie(tmdb_id: int = 900001, title: str = "Aurora Protocol") -> Movie:
    return Movie(
        tmdb_id=tmdb_id,
        title=title,
        release_date="2024-03-15",
        release_year=2024,
        overview="",
        vote_average=7.5,
        vote_count=100,
        popularity=10.0,
        genres=("Action",),
    )


class TestMockAvailabilityVerifier(unittest.TestCase):
    def test_aurora_protocol_netflix_rules(self) -> None:
        verifier = MockAvailabilityVerifier()
        movie = _make_movie(900001, "Aurora Protocol")
        us = verifier.verify(movie, StreamingService.NETFLIX, "us")
        gb = verifier.verify(movie, StreamingService.NETFLIX, "GB")
        self.assertEqual(us.status, VerificationStatus.VERIFIED)
        self.assertEqual(us.source, VerificationSource.MOCK)
        self.assertEqual(gb.status, VerificationStatus.UNAVAILABLE)
        self.assertEqual(gb.source, VerificationSource.MOCK)

    def test_other_mock_pairs(self) -> None:
        verifier = MockAvailabilityVerifier()
        movie = _make_movie(12345, "Other Film")
        self.assertEqual(
            verifier.verify(movie, StreamingService.AMAZON, "DE").status,
            VerificationStatus.VERIFIED,
        )
        self.assertEqual(
            verifier.verify(movie, StreamingService.AMAZON, "XX").status,
            VerificationStatus.INCONCLUSIVE,
        )


class TestHybridAvailabilityVerifier(unittest.TestCase):
    def test_netflix_uses_probe_when_proxy_and_id_available(self) -> None:
        jw = MagicMock()
        jw.resolve_netflix_title_id.return_value = "81234567"
        probe = MagicMock()
        probe.probe.return_value = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.NORDVPN_SOCKS5,
            checked_at="2026-12-08T00:00:00+00:00",
            detail="ok",
        )
        verifier = HybridAvailabilityVerifier(justwatch=jw, netflix_probe=probe)
        res = verifier.verify(_make_movie(), StreamingService.NETFLIX, "US")
        self.assertEqual(res.status, VerificationStatus.VERIFIED)
        self.assertEqual(res.source, VerificationSource.NORDVPN_SOCKS5)
        probe.probe.assert_called_once()

    def test_netflix_falls_back_to_justwatch_when_probe_inconclusive(self) -> None:
        jw = MagicMock()
        jw.resolve_netflix_title_id.return_value = "81234567"
        jw.verify.return_value = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.JUSTWATCH_GRAPHQL,
            checked_at="2026-12-08T00:00:00+00:00",
            detail="jw ok",
        )
        probe = MagicMock()
        probe.probe.return_value = CountryVerification(
            country="US",
            status=VerificationStatus.INCONCLUSIVE,
            source=VerificationSource.NORDVPN_SOCKS5,
            checked_at="2026-12-08T00:00:00+00:00",
            detail="blocked",
        )
        verifier = HybridAvailabilityVerifier(justwatch=jw, netflix_probe=probe)
        res = verifier.verify(_make_movie(), StreamingService.NETFLIX, "US")
        self.assertEqual(res.source, VerificationSource.JUSTWATCH_GRAPHQL)
        jw.verify.assert_called_once()

    def test_non_netflix_uses_justwatch(self) -> None:
        jw = MagicMock()
        jw.verify.return_value = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.JUSTWATCH_GRAPHQL,
            checked_at="2026-12-08T00:00:00+00:00",
            detail="jw ok",
        )
        probe = MagicMock()
        verifier = HybridAvailabilityVerifier(justwatch=jw, netflix_probe=probe)
        res = verifier.verify(_make_movie(), StreamingService.DISNEY, "US")
        self.assertEqual(res.source, VerificationSource.JUSTWATCH_GRAPHQL)
        probe.probe.assert_not_called()


class TestBuildVerifier(unittest.TestCase):
    def test_build_verifier_mock_vs_live(self) -> None:
        mock_cfg = MovieBotConfig(transport_mode="mock")
        self.assertIsInstance(build_verifier(mock_cfg), MockAvailabilityVerifier)

        live_cfg = MovieBotConfig(transport_mode="tmdb")
        v = build_verifier(live_cfg)
        self.assertIsInstance(v, HybridAvailabilityVerifier)
        self.assertIsInstance(v, AvailabilityVerifier)


if __name__ == "__main__":
    unittest.main()
