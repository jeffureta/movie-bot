from __future__ import annotations

import unittest
from datetime import datetime, timezone

from moviebot.config import MovieBotConfig
from moviebot.models import StreamingService
from moviebot.service import MovieService
from moviebot.store import MovieStore
from moviebot.transport.base import MockMovieTransport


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


if __name__ == "__main__":
    unittest.main()
