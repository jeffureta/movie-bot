from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from moviebot.models import (
    CountryVerification,
    Movie,
    StreamingService,
    VerificationSource,
    VerificationStatus,
)


class MovieStore:
    """SQLite-backed store for movies, watch providers, and sync snapshots."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        if self.db_path != ":memory:":
            self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA foreign_keys=ON;")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS movies (
                    tmdb_id INTEGER PRIMARY KEY,
                    title TEXT NOT NULL,
                    release_date TEXT NOT NULL,
                    release_year INTEGER NOT NULL,
                    vote_average REAL NOT NULL,
                    vote_count INTEGER NOT NULL,
                    popularity REAL NOT NULL,
                    genres_json TEXT NOT NULL,
                    overview TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS watch_providers (
                    tmdb_id INTEGER NOT NULL,
                    service TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    PRIMARY KEY (tmdb_id, service, country_code)
                );
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS sync_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    year INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    availability_json TEXT NOT NULL
                );
                """
            )
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS availability_verifications (
                    tmdb_id INTEGER NOT NULL,
                    service TEXT NOT NULL,
                    country_code TEXT NOT NULL,
                    status TEXT NOT NULL,
                    source TEXT NOT NULL,
                    detail TEXT NOT NULL,
                    checked_at TEXT NOT NULL,
                    has_english_audio INTEGER,
                    has_english_subtitles INTEGER,
                    PRIMARY KEY (tmdb_id, service, country_code)
                );
                """
            )
            existing_cols = {
                str(row[1])
                for row in self._conn.execute("PRAGMA table_info(availability_verifications);").fetchall()
            }
            if "has_english_audio" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE availability_verifications ADD COLUMN has_english_audio INTEGER;"
                )
            if "has_english_subtitles" not in existing_cols:
                self._conn.execute(
                    "ALTER TABLE availability_verifications ADD COLUMN has_english_subtitles INTEGER;"
                )

    @staticmethod
    def _utc_now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    def upsert_movie(self, movie: Movie) -> None:
        now_iso = self._utc_now_iso()
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO movies (
                    tmdb_id, title, release_date, release_year,
                    vote_average, vote_count, popularity, genres_json,
                    overview, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tmdb_id) DO UPDATE SET
                    title = excluded.title,
                    release_date = excluded.release_date,
                    release_year = excluded.release_year,
                    vote_average = excluded.vote_average,
                    vote_count = excluded.vote_count,
                    popularity = excluded.popularity,
                    genres_json = excluded.genres_json,
                    overview = excluded.overview,
                    updated_at = excluded.updated_at;
                """,
                (
                    movie.tmdb_id,
                    movie.title,
                    movie.release_date,
                    movie.release_year,
                    movie.vote_average,
                    movie.vote_count,
                    movie.popularity,
                    json.dumps(list(movie.genres)),
                    movie.overview,
                    now_iso,
                ),
            )

    def get_movie(self, tmdb_id: int) -> Movie | None:
        row = self._conn.execute(
            """
            SELECT tmdb_id, title, release_date, release_year,
                   vote_average, vote_count, popularity, genres_json, overview
            FROM movies
            WHERE tmdb_id = ?;
            """,
            (tmdb_id,),
        ).fetchone()
        if row is None:
            return None
        return Movie(
            tmdb_id=int(row["tmdb_id"]),
            title=str(row["title"]),
            release_date=str(row["release_date"]),
            release_year=int(row["release_year"]),
            vote_average=float(row["vote_average"]),
            vote_count=int(row["vote_count"]),
            popularity=float(row["popularity"]),
            genres=tuple(json.loads(row["genres_json"])),
            overview=str(row["overview"]),
        )

    def upsert_watch_providers(
        self,
        tmdb_id: int,
        availability: dict[StreamingService, set[str]],
        fetched_at: str | None = None,
    ) -> None:
        timestamp = fetched_at or self._utc_now_iso()
        rows = [
            (tmdb_id, service.value, code.upper(), timestamp)
            for service, countries in availability.items()
            for code in countries
        ]
        with self._conn:
            self._conn.execute("DELETE FROM watch_providers WHERE tmdb_id = ?;", (tmdb_id,))
            if rows:
                self._conn.executemany(
                    """
                    INSERT INTO watch_providers (tmdb_id, service, country_code, fetched_at)
                    VALUES (?, ?, ?, ?);
                    """,
                    rows,
                )

    def get_watch_providers(self, tmdb_id: int) -> dict[StreamingService, set[str]]:
        rows = self._conn.execute(
            "SELECT service, country_code FROM watch_providers WHERE tmdb_id = ?;",
            (tmdb_id,),
        ).fetchall()
        result: dict[StreamingService, set[str]] = {}
        for row in rows:
            service = StreamingService(row["service"])
            result.setdefault(service, set()).add(str(row["country_code"]))
        return result

    def is_providers_fresh(
        self,
        tmdb_id: int,
        ttl_hours: int,
        now: datetime | None = None,
    ) -> bool:
        row = self._conn.execute(
            "SELECT MAX(fetched_at) AS latest_fetched_at FROM watch_providers WHERE tmdb_id = ?;",
            (tmdb_id,),
        ).fetchone()
        if row is None or row["latest_fetched_at"] is None:
            return False
        fetched_dt = datetime.fromisoformat(str(row["latest_fetched_at"]))
        if fetched_dt.tzinfo is None:
            fetched_dt = fetched_dt.replace(tzinfo=timezone.utc)
        ref_now = now or datetime.now(timezone.utc)
        if ref_now.tzinfo is None:
            ref_now = ref_now.replace(tzinfo=timezone.utc)
        return (ref_now - fetched_dt) <= timedelta(hours=ttl_hours)

    def save_snapshot(
        self,
        year: int,
        availability_payload: list[dict[str, Any]],
        created_at: str | None = None,
    ) -> int:
        timestamp = created_at or self._utc_now_iso()
        payload_json = json.dumps(availability_payload)
        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO sync_snapshots (year, created_at, availability_json)
                VALUES (?, ?, ?);
                """,
                (year, timestamp, payload_json),
            )
            return int(cur.lastrowid)

    def get_latest_snapshots(self, year: int, limit: int = 2) -> list[dict[str, Any]]:
        rows = self._conn.execute(
            """
            SELECT id, year, created_at, availability_json
            FROM sync_snapshots
            WHERE year = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?;
            """,
            (year, limit),
        ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "year": int(row["year"]),
                "created_at": str(row["created_at"]),
                "availability": json.loads(row["availability_json"]),
            }
            for row in rows
        ]

    def upsert_verification(
        self,
        tmdb_id: int,
        service: StreamingService,
        verification: CountryVerification,
    ) -> None:
        audio_val = None if verification.has_english_audio is None else int(verification.has_english_audio)
        subs_val = None if verification.has_english_subtitles is None else int(verification.has_english_subtitles)
        with self._conn:
            self._conn.execute(
                """
                INSERT INTO availability_verifications (
                    tmdb_id, service, country_code, status, source, detail, checked_at,
                    has_english_audio, has_english_subtitles
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(tmdb_id, service, country_code) DO UPDATE SET
                    status = excluded.status,
                    source = excluded.source,
                    detail = excluded.detail,
                    checked_at = excluded.checked_at,
                    has_english_audio = excluded.has_english_audio,
                    has_english_subtitles = excluded.has_english_subtitles;
                """,
                (
                    tmdb_id,
                    service.value,
                    verification.country.upper(),
                    verification.status.value,
                    verification.source.value,
                    verification.detail,
                    verification.checked_at,
                    audio_val,
                    subs_val,
                ),
            )

    def get_fresh_verification(
        self,
        tmdb_id: int,
        service: StreamingService,
        country_code: str,
        ttl_hours: int,
        now: datetime | None = None,
    ) -> CountryVerification | None:
        row = self._conn.execute(
            """
            SELECT country_code, status, source, detail, checked_at,
                   has_english_audio, has_english_subtitles
            FROM availability_verifications
            WHERE tmdb_id = ? AND service = ? AND country_code = ?;
            """,
            (tmdb_id, service.value, country_code.upper()),
        ).fetchone()
        if row is None:
            return None
        checked_dt = datetime.fromisoformat(str(row["checked_at"]))
        if checked_dt.tzinfo is None:
            checked_dt = checked_dt.replace(tzinfo=timezone.utc)
        ref_now = now or datetime.now(timezone.utc)
        if ref_now.tzinfo is None:
            ref_now = ref_now.replace(tzinfo=timezone.utc)
        if (ref_now - checked_dt) > timedelta(hours=ttl_hours):
            return None
        raw_audio = row["has_english_audio"]
        raw_subs = row["has_english_subtitles"]
        return CountryVerification(
            country=str(row["country_code"]),
            status=VerificationStatus(row["status"]),
            source=VerificationSource(row["source"]),
            checked_at=str(row["checked_at"]),
            detail=str(row["detail"]),
            has_english_audio=None if raw_audio is None else bool(raw_audio),
            has_english_subtitles=None if raw_subs is None else bool(raw_subs),
        )

    def get_stats(self) -> dict[str, Any]:
        movie_count = int(self._conn.execute("SELECT COUNT(*) FROM movies;").fetchone()[0])
        provider_count = int(self._conn.execute("SELECT COUNT(*) FROM watch_providers;").fetchone()[0])
        snapshot_count = int(self._conn.execute("SELECT COUNT(*) FROM sync_snapshots;").fetchone()[0])
        verification_count = int(
            self._conn.execute("SELECT COUNT(*) FROM availability_verifications;").fetchone()[0]
        )
        last_sync_row = self._conn.execute(
            "SELECT MAX(created_at) AS last_sync_at FROM sync_snapshots;"
        ).fetchone()
        last_sync_at = str(last_sync_row["last_sync_at"]) if last_sync_row and last_sync_row["last_sync_at"] else None
        return {
            "movie_count": movie_count,
            "provider_record_count": provider_count,
            "snapshot_count": snapshot_count,
            "verification_record_count": verification_count,
            "last_sync_at": last_sync_at,
        }

    def close(self) -> None:
        self._conn.close()
