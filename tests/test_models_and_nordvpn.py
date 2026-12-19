import unittest

from moviebot.models import (
    AuthRequiredError,
    AvailabilityDiff,
    CacheStatus,
    InvalidArgumentError,
    Movie,
    MovieAvailability,
    MovieBotError,
    NoDataError,
    PlatformAvailability,
    RateLimitedError,
    StreamingService,
    TransportError,
    TransportTimeoutError,
)
from moviebot.nordvpn import (
    COUNTRY_NAMES,
    DEFAULT_PRIORITY_COUNTRIES,
    NORDVPN_COUNTRIES,
    filter_and_sort_countries,
)
from moviebot.providers import SERVICE_PROVIDER_IDS, extract_flatrate_availability


class TestModels(unittest.TestCase):
    def test_streaming_service_enum_and_display_name(self):
        self.assertEqual(StreamingService.NETFLIX.value, "netflix")
        self.assertEqual(StreamingService.NETFLIX.display_name, "Netflix")
        self.assertEqual(StreamingService.AMAZON.value, "amazon")
        self.assertEqual(StreamingService.AMAZON.display_name, "Amazon Prime Video")
        self.assertEqual(StreamingService.DISNEY.value, "disney")
        self.assertEqual(StreamingService.DISNEY.display_name, "Disney+")
        self.assertEqual(StreamingService.PARAMOUNT.value, "paramount")
        self.assertEqual(StreamingService.PARAMOUNT.display_name, "Paramount+")

    def test_dataclasses_to_dict(self):
        movie = Movie(
            tmdb_id=101,
            title="Test Movie",
            release_date="2025-05-01",
            release_year=2025,
            vote_average=7.8,
            vote_count=120,
            popularity=45.6,
            genres=("Action", "Sci-Fi"),
            overview="A test movie.",
        )
        m_dict = movie.to_dict()
        self.assertEqual(m_dict["tmdb_id"], 101)
        self.assertEqual(m_dict["genres"], ["Action", "Sci-Fi"])

        plat = PlatformAvailability(
            service=StreamingService.NETFLIX,
            priority_countries=("US", "GB"),
            other_countries=("AL",),
            all_countries=("US", "GB", "AL"),
            total_countries=3,
        )
        p_dict = plat.to_dict()
        self.assertEqual(p_dict["service"], "netflix")
        self.assertEqual(p_dict["display_name"], "Netflix")
        self.assertEqual(p_dict["priority_countries"], ["US", "GB"])
        self.assertEqual(p_dict["total_countries"], 3)

        ma = MovieAvailability(
            movie=movie,
            platforms=(plat,),
            cached_at="2026-01-01T00:00:00Z",
        )
        ma_dict = ma.to_dict()
        self.assertEqual(ma_dict["movie"]["tmdb_id"], 101)
        self.assertEqual(len(ma_dict["platforms"]), 1)
        self.assertEqual(ma_dict["cached_at"], "2026-01-01T00:00:00Z")

        diff = AvailabilityDiff(
            year=2025,
            new_movies=({"tmdb_id": 101},),
            added_availability=({"tmdb_id": 102, "service": "disney"},),
            previous_snapshot_at=None,
            current_snapshot_at="2026-01-02T00:00:00Z",
        )
        d_dict = diff.to_dict()
        self.assertEqual(d_dict["year"], 2025)
        self.assertEqual(d_dict["new_movies"], [{"tmdb_id": 101}])
        self.assertIsNone(d_dict["previous_snapshot_at"])

        cs = CacheStatus(
            transport_mode="tmdb",
            credentials_configured=True,
            db_path="data/moviebot.db",
            movie_count=10,
            provider_record_count=20,
            snapshot_count=2,
            last_sync_at="2026-01-02T00:00:00Z",
        )
        cs_dict = cs.to_dict()
        self.assertEqual(cs_dict["transport_mode"], "tmdb")
        self.assertTrue(cs_dict["credentials_configured"])

    def test_errors(self):
        err = AuthRequiredError("Missing token", hint="Set TMDB_ACCESS_TOKEN")
        self.assertIsInstance(err, MovieBotError)
        self.assertEqual(err.error_code, "AUTH_REQUIRED")
        self.assertEqual(err.message, "Missing token")
        self.assertEqual(err.hint, "Set TMDB_ACCESS_TOKEN")
        self.assertEqual(str(err), "Missing token")

        self.assertEqual(RateLimitedError("Slow down").error_code, "RATE_LIMITED")
        self.assertEqual(TransportTimeoutError("Timed out").error_code, "TRANSPORT_TIMEOUT")
        self.assertEqual(TransportError("Failed").error_code, "TRANSPORT_ERROR")
        self.assertEqual(InvalidArgumentError("Bad arg").error_code, "INVALID_ARGUMENT")
        self.assertEqual(NoDataError("Empty").error_code, "NO_DATA")


class TestProviders(unittest.TestCase):
    def test_service_provider_ids(self):
        self.assertEqual(SERVICE_PROVIDER_IDS[StreamingService.NETFLIX], frozenset({8, 1796}))
        self.assertEqual(SERVICE_PROVIDER_IDS[StreamingService.AMAZON], frozenset({9, 119, 2100}))
        self.assertEqual(SERVICE_PROVIDER_IDS[StreamingService.DISNEY], frozenset({337}))
        self.assertEqual(SERVICE_PROVIDER_IDS[StreamingService.PARAMOUNT], frozenset({531, 2303}))

    def test_extract_flatrate_availability(self):
        raw = {
            "results": {
                "US": {
                    "flatrate": [
                        {"provider_id": 8, "provider_name": "Netflix"},
                        {"provider_id": 9999, "provider_name": "Unknown"},
                    ],
                    "rent": [{"provider_id": 337, "provider_name": "Disney+"}],
                    "buy": [{"provider_id": 9, "provider_name": "Amazon"}],
                },
                "GB": {
                    "flatrate": [
                        {"provider_id": 119, "provider_name": "Amazon Prime Video"},
                        {"provider_id": 531, "provider_name": "Paramount+"},
                    ],
                    "ads": [{"provider_id": 8, "provider_name": "Netflix"}],
                    "free": [{"provider_id": 337, "provider_name": "Disney+"}],
                },
                "JP": {
                    "flatrate": [{"provider_id": 337, "provider_name": "Disney+"}],
                },
            }
        }
        avail = extract_flatrate_availability(raw)
        self.assertEqual(avail[StreamingService.NETFLIX], {"US"})
        self.assertEqual(avail[StreamingService.AMAZON], {"GB"})
        self.assertEqual(avail[StreamingService.DISNEY], {"JP"})
        self.assertEqual(avail[StreamingService.PARAMOUNT], {"GB"})

    def test_extract_flatrate_availability_empty(self):
        self.assertEqual(extract_flatrate_availability({}), {})
        self.assertEqual(extract_flatrate_availability({"results": {}}), {})


class TestNordVPN(unittest.TestCase):
    def test_countries_and_names(self):
        self.assertEqual(len(NORDVPN_COUNTRIES), 109)
        for code in NORDVPN_COUNTRIES:
            self.assertIn(code, COUNTRY_NAMES)
            self.assertEqual(len(code), 2)
            self.assertTrue(code.isupper())

    def test_default_priority_countries(self):
        expected = (
            "US", "GB", "CA", "AU", "JP", "DE", "FR", "NL", "SG",
            "PH", "KR", "ES", "IT", "SE", "CH", "BR", "MX", "IN",
        )
        self.assertEqual(DEFAULT_PRIORITY_COUNTRIES, expected)

    def test_filter_and_sort_countries_nordvpn_only(self):
        codes = {"US", "GB", "AL", "XX", "ZZ", "BR", "jp"}
        prio, other = filter_and_sort_countries(codes, nordvpn_only=True)
        # US, GB, JP, BR are in DEFAULT_PRIORITY_COUNTRIES in that order
        self.assertEqual(prio, ("US", "GB", "JP", "BR"))
        # AL is in NORDVPN_COUNTRIES; XX and ZZ are not
        self.assertEqual(other, ("AL",))

    def test_filter_and_sort_countries_all(self):
        codes = {"US", "XX", "AL"}
        prio, other = filter_and_sort_countries(codes, nordvpn_only=False)
        self.assertEqual(prio, ("US",))
        self.assertEqual(other, ("AL", "XX"))

    def test_is_dub_risk_country(self):
        from moviebot.nordvpn import is_dub_risk_country

        self.assertTrue(is_dub_risk_country("FR"))
        self.assertTrue(is_dub_risk_country("de"))
        self.assertTrue(is_dub_risk_country("JP"))
        self.assertFalse(is_dub_risk_country("US"))
        self.assertFalse(is_dub_risk_country("SG"))
        self.assertFalse(is_dub_risk_country("PH"))

    def test_rank_countries_english_stability_from_ph(self):
        from moviebot.nordvpn import rank_countries_for_english_stability

        codes = {"FR", "DE", "US", "SG", "AU", "PH"}
        prio, other = rank_countries_for_english_stability(codes, home_region="PH")
        # PH (same), SG (SEA), AU (Oceania), US (North America) all beat dub-risk FR/DE
        self.assertEqual(prio, ("PH", "SG", "AU", "US", "DE", "FR"))
        self.assertEqual(other, ())

    def test_rank_countries_english_stability_from_us(self):
        from moviebot.nordvpn import rank_countries_for_english_stability

        codes = {"FR", "CA", "SG", "GB", "US"}
        prio, other = rank_countries_for_english_stability(codes, home_region="US")
        # US (same), CA (North America), GB (West Europe adjacent), SG (intercontinental), FR (dub-risk)
        self.assertEqual(prio, ("US", "CA", "GB", "SG", "FR"))
        self.assertEqual(other, ())

    def test_rank_countries_with_verified_language_signals(self):
        from moviebot.nordvpn import rank_countries_for_english_stability

        codes = {"FR", "DE", "US", "SG"}
        language_signals = {
            "FR": (True, True),   # Confirmed English audio + subs
            "DE": (False, False), # Confirmed no English
        }
        prio, other = rank_countries_for_english_stability(
            codes,
            home_region="PH",
            language_signals=language_signals,
        )
        # FR confirmed English -> tier 0 (top), SG & US -> tier 1 (English catalog), DE -> tier 4 (no-en)
        self.assertEqual(prio[0], "FR")
        self.assertEqual(prio[-1], "DE")
        self.assertEqual(other, ())

    def test_rank_countries_english_only_filters_dub_risk_and_no_en(self):
        from moviebot.nordvpn import rank_countries_for_english_stability

        codes = {"FR", "DE", "US", "SG", "JP"}
        language_signals = {
            "JP": (True, False),  # Verified English audio overrides dub-risk
            "US": (False, False), # Verified no-English gets filtered out
        }
        prio, other = rank_countries_for_english_stability(
            codes,
            home_region="PH",
            english_only=True,
            language_signals=language_signals,
        )
        self.assertEqual(prio, ("JP", "SG"))
        self.assertEqual(other, ())


class TestVerificationModels(unittest.TestCase):
    def test_verification_enums(self):
        from moviebot.models import VerificationSource, VerificationStatus

        self.assertEqual(VerificationStatus.VERIFIED.value, "verified")
        self.assertEqual(VerificationStatus.UNAVAILABLE.value, "unavailable")
        self.assertEqual(VerificationStatus.INCONCLUSIVE.value, "inconclusive")

        self.assertEqual(VerificationSource.NORDVPN_SOCKS5.value, "nordvpn_socks5")
        self.assertEqual(VerificationSource.JUSTWATCH_GRAPHQL.value, "justwatch_graphql")
        self.assertEqual(VerificationSource.MOCK.value, "mock")

    def test_country_verification_to_dict(self):
        from moviebot.models import (
            CountryVerification,
            VerificationSource,
            VerificationStatus,
        )

        cv = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.NORDVPN_SOCKS5,
            checked_at="2026-12-08T15:00:00+00:00",
            detail="HTTP 200",
        )
        self.assertEqual(
            cv.to_dict(),
            {
                "country": "US",
                "status": "verified",
                "source": "nordvpn_socks5",
                "checked_at": "2026-12-08T15:00:00+00:00",
                "detail": "HTTP 200",
            },
        )

    def test_verification_report_to_dict(self):
        from moviebot.models import (
            CountryVerification,
            Movie,
            StreamingService,
            VerificationReport,
            VerificationSource,
            VerificationStatus,
        )

        movie = Movie(
            tmdb_id=101,
            title="Example",
            release_date="2025-01-01",
            release_year=2025,
            vote_average=7.5,
            vote_count=100,
            popularity=50.0,
            genres=("Drama",),
            overview="Overview",
        )
        cv = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.MOCK,
            checked_at="2026-12-08T15:00:00+00:00",
        )
        report = VerificationReport(
            movie=movie,
            service=StreamingService.NETFLIX,
            verifications=(cv,),
            verified_countries=("US",),
            unavailable_countries=(),
            inconclusive_countries=(),
        )
        d = report.to_dict()
        self.assertEqual(d["movie"]["tmdb_id"], 101)
        self.assertEqual(d["service"], "netflix")
        self.assertEqual(d["display_name"], "Netflix")
        self.assertEqual(len(d["verifications"]), 1)
        self.assertEqual(d["verified_countries"], ["US"])
        self.assertEqual(d["unavailable_countries"], [])
        self.assertEqual(d["inconclusive_countries"], [])

    def test_platform_availability_verifications_optional(self):
        from moviebot.models import (
            CountryVerification,
            PlatformAvailability,
            StreamingService,
            VerificationSource,
            VerificationStatus,
        )

        pa_empty = PlatformAvailability(
            service=StreamingService.NETFLIX,
            priority_countries=("US",),
            other_countries=(),
            all_countries=("US",),
            total_countries=1,
        )
        self.assertNotIn("verifications", pa_empty.to_dict())

        cv = CountryVerification(
            country="US",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.MOCK,
            checked_at="2026-12-08T15:00:00+00:00",
        )
        pa_with = PlatformAvailability(
            service=StreamingService.NETFLIX,
            priority_countries=("US",),
            other_countries=(),
            all_countries=("US",),
            total_countries=1,
            verifications=(cv,),
        )
        self.assertIn("verifications", pa_with.to_dict())
        self.assertEqual(len(pa_with.to_dict()["verifications"]), 1)

    def test_platform_availability_recommended_and_dub_risk(self):
        from moviebot.models import (
            CountryVerification,
            PlatformAvailability,
            StreamingService,
            VerificationSource,
            VerificationStatus,
        )

        cv_fr_en = CountryVerification(
            country="FR",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.JUSTWATCH_GRAPHQL,
            checked_at="2026-12-19T11:00:00+00:00",
            has_english_audio=True,
            has_english_subtitles=True,
        )
        pa = PlatformAvailability(
            service=StreamingService.AMAZON,
            priority_countries=("FR", "ES"),
            other_countries=("LU",),
            all_countries=("FR", "LU", "ES"),
            total_countries=3,
            verifications=(cv_fr_en,),
        )
        d = pa.to_dict()
        self.assertEqual(d["recommended_country"], "FR")
        # FR is verified with English audio/subs so it is excluded from dub_risk_countries
        self.assertEqual(d["dub_risk_countries"], ["ES"])

    def test_cache_status_verification_fields(self):
        from moviebot.models import CacheStatus

        cs = CacheStatus(
            transport_mode="tmdb",
            credentials_configured=True,
            db_path="data/moviebot.db",
            movie_count=10,
            provider_record_count=20,
            snapshot_count=2,
            last_sync_at=None,
            nordvpn_socks_configured=True,
            verification_record_count=5,
        )
        d = cs.to_dict()
        self.assertTrue(d["nordvpn_socks_configured"])
        self.assertEqual(d["verification_record_count"], 5)


if __name__ == "__main__":
    unittest.main()
