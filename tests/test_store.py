from __future__ import annotations

import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from moviebot.models import Movie, StreamingService
from moviebot.store import MovieStore


class TestMovieStore(unittest.TestCase):
    def setUp(self) -> None:
        self.store = MovieStore(":memory:")

    def tearDown(self) -> None:
        self.store.close()

    def _sample_movie(self, tmdb_id: int = 101, title: str = "Test Movie") -> Movie:
        return Movie(
            tmdb_id=tmdb_id,
            title=title,
            release_date="2026-03-15",
            release_year=2026,
            vote_average=7.8,
            vote_count=420,
            popularity=123.4,
            genres=("Action", "Sci-Fi"),
            overview="A test movie.",
        )

    def test_wal_mode_enabled_for_file_db(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "movies.db"
            file_store = MovieStore(db_path)
            try:
                cur = file_store._conn.execute("PRAGMA journal_mode;")
                mode = cur.fetchone()[0]
                self.assertEqual(mode.lower(), "wal")
            finally:
                file_store.close()

    def test_upsert_and_get_movie(self) -> None:
        movie = self._sample_movie()
        self.store.upsert_movie(movie)
        loaded = self.store.get_movie(101)
        self.assertEqual(loaded, movie)
        self.assertIsNone(self.store.get_movie(9999))

        updated = Movie(
            tmdb_id=101,
            title="Updated Title",
            release_date="2026-03-15",
            release_year=2026,
            vote_average=8.2,
            vote_count=500,
            popularity=200.0,
            genres=("Action",),
            overview="Updated overview.",
        )
        self.store.upsert_movie(updated)
        self.assertEqual(self.store.get_movie(101), updated)

    def test_upsert_and_get_watch_providers_replaces_existing(self) -> None:
        self.store.upsert_watch_providers(
            101,
            {
                StreamingService.NETFLIX: {"US", "GB"},
                StreamingService.DISNEY: {"CA"},
            },
            fetched_at="2026-05-01T12:00:00+00:00",
        )
        loaded = self.store.get_watch_providers(101)
        self.assertEqual(
            loaded,
            {
                StreamingService.NETFLIX: {"US", "GB"},
                StreamingService.DISNEY: {"CA"},
            },
        )

        # Upserting again replaces previous providers for that tmdb_id
        self.store.upsert_watch_providers(
            101,
            {StreamingService.AMAZON: {"DE"}},
            fetched_at="2026-05-02T12:00:00+00:00",
        )
        self.assertEqual(
            self.store.get_watch_providers(101),
            {StreamingService.AMAZON: {"DE"}},
        )

    def test_is_providers_fresh(self) -> None:
        now = datetime(2026, 5, 10, 12, 0, 0, tzinfo=timezone.utc)
        self.assertFalse(self.store.is_providers_fresh(101, ttl_hours=24, now=now))

        recent = (now - timedelta(hours=2)).isoformat()
        self.store.upsert_watch_providers(
            101,
            {StreamingService.NETFLIX: {"US"}},
            fetched_at=recent,
        )
        self.assertTrue(self.store.is_providers_fresh(101, ttl_hours=24, now=now))

        stale = (now - timedelta(hours=25)).isoformat()
        self.store.upsert_watch_providers(
            102,
            {StreamingService.NETFLIX: {"US"}},
            fetched_at=stale,
        )
        self.assertFalse(self.store.is_providers_fresh(102, ttl_hours=24, now=now))

    def test_save_and_get_latest_snapshots(self) -> None:
        id1 = self.store.save_snapshot(
            2026,
            [{"tmdb_id": 101}],
            created_at="2026-05-01T00:00:00+00:00",
        )
        id2 = self.store.save_snapshot(
            2026,
            [{"tmdb_id": 101}, {"tmdb_id": 102}],
            created_at="2026-05-02T00:00:00+00:00",
        )
        self.store.save_snapshot(
            2025,
            [{"tmdb_id": 50}],
            created_at="2026-05-03T00:00:00+00:00",
        )
        self.assertGreater(id2, id1)

        latest = self.store.get_latest_snapshots(2026, limit=2)
        self.assertEqual(len(latest), 2)
        self.assertEqual(latest[0]["created_at"], "2026-05-02T00:00:00+00:00")
        self.assertEqual(len(latest[0]["availability"]), 2)
        self.assertEqual(latest[1]["created_at"], "2026-05-01T00:00:00+00:00")

    def test_get_stats(self) -> None:
        self.store.upsert_movie(self._sample_movie(101))
        self.store.upsert_watch_providers(
            101,
            {StreamingService.NETFLIX: {"US", "GB"}},
            fetched_at="2026-05-01T10:00:00+00:00",
        )
        self.store.save_snapshot(
            2026,
            [{"tmdb_id": 101}],
            created_at="2026-05-01T10:05:00+00:00",
        )
        stats = self.store.get_stats()
        self.assertEqual(stats["movie_count"], 1)
        self.assertEqual(stats["provider_record_count"], 2)
        self.assertEqual(stats["snapshot_count"], 1)
        self.assertEqual(stats["last_sync_at"], "2026-05-01T10:05:00+00:00")
        self.assertEqual(stats["verification_record_count"], 0)

    def test_upsert_and_get_fresh_verification(self) -> None:
        from moviebot.models import (
            CountryVerification,
            VerificationSource,
            VerificationStatus,
        )

        now = datetime(2026, 5, 1, 12, 0, 0, tzinfo=timezone.utc)
        fresh_ts = (now - timedelta(hours=2)).isoformat()
        stale_ts = (now - timedelta(hours=8)).isoformat()

        cv_fresh = CountryVerification(
            country="us",
            status=VerificationStatus.VERIFIED,
            source=VerificationSource.NORDVPN_SOCKS5,
            checked_at=fresh_ts,
            detail="HTTP 200",
        )
        self.store.upsert_verification(101, StreamingService.NETFLIX, cv_fresh)

        got = self.store.get_fresh_verification(
            101, StreamingService.NETFLIX, "US", ttl_hours=6, now=now
        )
        self.assertIsNotNone(got)
        assert got is not None
        self.assertEqual(got.country, "US")
        self.assertEqual(got.status, VerificationStatus.VERIFIED)
        self.assertEqual(got.source, VerificationSource.NORDVPN_SOCKS5)
        self.assertEqual(got.detail, "HTTP 200")
        self.assertEqual(self.store.get_stats()["verification_record_count"], 1)

        # Upsert with stale timestamp overwrites the existing row
        cv_stale = CountryVerification(
            country="US",
            status=VerificationStatus.UNAVAILABLE,
            source=VerificationSource.JUSTWATCH_GRAPHQL,
            checked_at=stale_ts,
            detail="Not found",
        )
        self.store.upsert_verification(101, StreamingService.NETFLIX, cv_stale)
        self.assertIsNone(
            self.store.get_fresh_verification(
                101, StreamingService.NETFLIX, "us", ttl_hours=6, now=now
            )
        )
        self.assertEqual(self.store.get_stats()["verification_record_count"], 1)


if __name__ == "__main__":
    unittest.main()
