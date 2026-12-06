from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from moviebot.config import MovieBotConfig
from moviebot.models import (
    AvailabilityDiff,
    CacheStatus,
    Movie,
    MovieAvailability,
    NoDataError,
    PlatformAvailability,
    StreamingService,
)
from moviebot.nordvpn import filter_and_sort_countries
from moviebot.providers import extract_flatrate_availability
from moviebot.store import MovieStore
from moviebot.transport.base import MovieTransport


class MovieService:
    """Core orchestration service for discovering and filtering streaming availability."""

    def __init__(
        self,
        config: MovieBotConfig,
        store: MovieStore,
        transport: MovieTransport,
    ) -> None:
        self.config = config
        self.store = store
        self.transport = transport

    @staticmethod
    def _current_utc_year() -> int:
        return datetime.now(timezone.utc).year

    def _get_or_fetch_providers(
        self,
        tmdb_id: int,
        refresh: bool,
    ) -> dict[StreamingService, set[str]]:
        if not refresh and self.store.is_providers_fresh(tmdb_id, self.config.cache_ttl_hours):
            return self.store.get_watch_providers(tmdb_id)
        raw = self.transport.get_watch_providers(tmdb_id)
        availability = extract_flatrate_availability(raw)
        self.store.upsert_watch_providers(tmdb_id, availability)
        return availability

    def _build_platform_availabilities(
        self,
        raw_availability: dict[StreamingService, set[str]],
        platform_filter: set[StreamingService] | None = None,
        country_filter: str | None = None,
    ) -> tuple[PlatformAvailability, ...]:
        platforms: list[PlatformAvailability] = []
        for service in StreamingService:
            if platform_filter is not None and service not in platform_filter:
                continue
            codes = raw_availability.get(service)
            if not codes:
                continue
            priority, other = filter_and_sort_countries(
                codes,
                priority_countries=self.config.priority_countries,
                nordvpn_only=True,
            )
            all_countries = priority + other
            if not all_countries:
                continue
            if country_filter is not None and country_filter not in all_countries:
                continue
            platforms.append(
                PlatformAvailability(
                    service=service,
                    priority_countries=priority,
                    other_countries=other,
                    all_countries=all_countries,
                    total_countries=len(all_countries),
                )
            )
        return tuple(platforms)

    def _evaluate_movies(
        self,
        movies: Iterable[Movie],
        refresh: bool,
        platform_filter: set[StreamingService] | None = None,
        country_filter: str | None = None,
        genre_filter: str | None = None,
        min_rating: float | None = None,
    ) -> list[MovieAvailability]:
        results: list[MovieAvailability] = []
        normalized_genre = genre_filter.strip().lower() if genre_filter else None

        for movie in movies:
            if min_rating is not None and movie.vote_average < min_rating:
                continue
            if normalized_genre is not None and not any(
                g.lower() == normalized_genre for g in movie.genres
            ):
                continue

            self.store.upsert_movie(movie)
            raw_avail = self._get_or_fetch_providers(movie.tmdb_id, refresh=refresh)
            platforms = self._build_platform_availabilities(
                raw_avail,
                platform_filter=platform_filter,
                country_filter=country_filter,
            )
            if not platforms:
                continue
            results.append(MovieAvailability(movie=movie, platforms=platforms))
        return results

    def get_available_movies(
        self,
        year: int | None = None,
        platforms: Iterable[StreamingService] | None = None,
        country: str | None = None,
        genre: str | None = None,
        min_rating: float | None = None,
        min_votes: int | None = None,
        limit: int | None = None,
        refresh: bool = False,
        record_snapshot: bool = True,
    ) -> list[MovieAvailability]:
        target_year = year if year is not None else self._current_utc_year()
        effective_min_votes = min_votes if min_votes is not None else self.config.min_votes
        platform_filter = set(platforms) if platforms is not None else None
        country_filter = country.strip().upper() if country else None

        movies = self.transport.discover_movies(
            year=target_year,
            min_votes=effective_min_votes,
            max_candidates=self.config.max_candidates,
        )
        results = self._evaluate_movies(
            movies,
            refresh=refresh,
            platform_filter=platform_filter,
            country_filter=country_filter,
            genre_filter=genre,
            min_rating=min_rating,
        )
        if record_snapshot and results:
            self.store.save_snapshot(target_year, [item.to_dict() for item in results])

        if limit is not None and limit >= 0:
            return results[:limit]
        return results

    def search_movie_availability(
        self,
        query: str,
        year: int | None = None,
        refresh: bool = False,
    ) -> list[MovieAvailability]:
        movies = self.transport.search_movies(query=query, year=year)
        return self._evaluate_movies(movies, refresh=refresh)

    def get_availability_diff(self, year: int | None = None) -> AvailabilityDiff:
        target_year = year if year is not None else self._current_utc_year()
        snapshots = self.store.get_latest_snapshots(target_year, limit=2)
        if not snapshots:
            raise NoDataError(
                f"No availability snapshots found for {target_year}.",
                hint=f"Run 'available --year {target_year}' first to record a snapshot.",
            )

        current = snapshots[0]
        previous = snapshots[1] if len(snapshots) > 1 else None
        prev_by_id: dict[int, dict[str, Any]] = {}
        if previous is not None:
            for item in previous["availability"]:
                prev_by_id[int(item["movie"]["tmdb_id"])] = item

        new_movies: list[dict[str, Any]] = []
        added_availability: list[dict[str, Any]] = []

        for item in current["availability"]:
            tmdb_id = int(item["movie"]["tmdb_id"])
            if tmdb_id not in prev_by_id:
                new_movies.append(item)
                continue

            prev_item = prev_by_id[tmdb_id]
            prev_platforms = {
                p["service"]: set(p["all_countries"]) for p in prev_item.get("platforms", [])
            }
            gained: list[dict[str, Any]] = []
            for plat in item.get("platforms", []):
                svc = plat["service"]
                new_countries = sorted(set(plat["all_countries"]) - prev_platforms.get(svc, set()))
                if new_countries:
                    gained.append({"service": svc, "countries": new_countries})
            if gained:
                added_availability.append({"movie": item["movie"], "added_platforms": gained})

        return AvailabilityDiff(
            year=target_year,
            new_movies=tuple(new_movies),
            added_availability=tuple(added_availability),
            previous_snapshot_at=previous["created_at"] if previous is not None else None,
            current_snapshot_at=current["created_at"],
        )

    def get_status(self) -> CacheStatus:
        stats = self.store.get_stats()
        return CacheStatus(
            transport_mode=self.config.transport_mode,
            credentials_configured=self.config.has_tmdb_credentials,
            db_path=self.config.db_path,
            movie_count=stats["movie_count"],
            provider_record_count=stats["provider_record_count"],
            snapshot_count=stats["snapshot_count"],
            last_sync_at=stats["last_sync_at"],
        )
