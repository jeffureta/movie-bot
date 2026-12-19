from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timezone
from typing import Any

from moviebot.config import MovieBotConfig
from moviebot.models import (
    AvailabilityDiff,
    CacheStatus,
    CountryVerification,
    Movie,
    MovieAvailability,
    NoDataError,
    PlatformAvailability,
    StreamingService,
    VerificationReport,
    VerificationStatus,
)
from moviebot.nordvpn import rank_countries_for_english_stability
from moviebot.providers import extract_flatrate_availability
from moviebot.store import MovieStore
from moviebot.transport.base import MovieTransport
from moviebot.verify.verifier import AvailabilityVerifier


class MovieService:
    """Core orchestration service for discovering and filtering streaming availability."""

    def __init__(
        self,
        config: MovieBotConfig,
        store: MovieStore,
        transport: MovieTransport,
        verifier: AvailabilityVerifier | None = None,
    ) -> None:
        self.config = config
        self.store = store
        self.transport = transport
        self.verifier = verifier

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
        english_only: bool = False,
    ) -> tuple[PlatformAvailability, ...]:
        platforms: list[PlatformAvailability] = []
        for service in StreamingService:
            if platform_filter is not None and service not in platform_filter:
                continue
            codes = raw_availability.get(service)
            if not codes:
                continue
            priority, other = rank_countries_for_english_stability(
                codes,
                priority_countries=self.config.priority_countries,
                nordvpn_only=True,
                home_region=self.config.home_region,
                english_only=english_only,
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

    def _verify_country(
        self,
        movie: Movie,
        service: StreamingService,
        country_code: str,
        refresh: bool,
    ) -> CountryVerification:
        if self.verifier is None:
            raise ValueError("No verifier configured for MovieService.")
        code = country_code.strip().upper()
        if not refresh:
            cached = self.store.get_fresh_verification(
                movie.tmdb_id,
                service,
                code,
                self.config.verify_ttl_hours,
            )
            if cached is not None:
                return cached
        result = self.verifier.verify(movie, service, code)
        self.store.upsert_verification(movie.tmdb_id, service, result)
        return result

    def _verify_platform_availability(
        self,
        movie: Movie,
        plat: PlatformAvailability,
        country_filter: str | None,
        refresh: bool,
        english_only: bool = False,
    ) -> PlatformAvailability | None:
        if self.verifier is None:
            return plat
        targets = (
            [country_filter]
            if country_filter is not None
            else list(plat.all_countries[: self.config.verify_max_countries])
        )
        verifications: list[CountryVerification] = []
        unavailable: set[str] = set()
        language_signals: dict[str, tuple[bool | None, bool | None]] = {}
        for code in targets:
            v = self._verify_country(movie, plat.service, code, refresh=refresh)
            verifications.append(v)
            if v.status == VerificationStatus.UNAVAILABLE:
                unavailable.add(code)
            elif v.has_english_audio is not None or v.has_english_subtitles is not None:
                language_signals[code] = (v.has_english_audio, v.has_english_subtitles)

        remaining = [c for c in plat.all_countries if c not in unavailable]
        if not remaining:
            return None
        priority, other = rank_countries_for_english_stability(
            remaining,
            priority_countries=self.config.priority_countries,
            nordvpn_only=True,
            home_region=self.config.home_region,
            english_only=english_only,
            language_signals=language_signals,
        )
        all_countries = priority + other
        if not all_countries:
            return None
        return PlatformAvailability(
            service=plat.service,
            priority_countries=priority,
            other_countries=other,
            all_countries=all_countries,
            total_countries=len(all_countries),
            verifications=tuple(verifications),
        )

    def _evaluate_movies(
        self,
        movies: Iterable[Movie],
        refresh: bool,
        platform_filter: set[StreamingService] | None = None,
        country_filter: str | None = None,
        genre_filter: str | None = None,
        min_rating: float | None = None,
        verify: bool = False,
        english_only: bool = False,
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
                english_only=english_only,
            )
            if verify and self.verifier is not None:
                verified_platforms: list[PlatformAvailability] = []
                for plat in platforms:
                    updated = self._verify_platform_availability(
                        movie,
                        plat,
                        country_filter=country_filter,
                        refresh=refresh,
                        english_only=english_only,
                    )
                    if updated is not None:
                        verified_platforms.append(updated)
                platforms = tuple(verified_platforms)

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
        verify: bool = False,
        english_only: bool = False,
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
            verify=verify,
            english_only=english_only,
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
        verify: bool = False,
        english_only: bool = False,
    ) -> list[MovieAvailability]:
        movies = self.transport.search_movies(query=query, year=year)
        return self._evaluate_movies(movies, refresh=refresh, verify=verify, english_only=english_only)

    def verify_movie_availability(
        self,
        target: str,
        platforms: Iterable[StreamingService] | None = None,
        countries: Iterable[str] | None = None,
        year: int | None = None,
        refresh: bool = False,
    ) -> list[VerificationReport]:
        stripped = target.strip()
        if stripped.isdigit():
            movie = self.store.get_movie(int(stripped))
            if movie is None:
                raise NoDataError(
                    f"Movie with TMDB ID {stripped} not found in local cache.",
                    hint="Search by title first to cache the movie.",
                )
            movies = [movie]
        else:
            movies = self.transport.search_movies(query=stripped, year=year)
            if not movies:
                raise NoDataError(f"No movies found matching '{stripped}'.")

        platform_filter = set(platforms) if platforms is not None else None
        explicit_countries = (
            [c.strip().upper() for c in countries if c.strip()]
            if countries is not None
            else None
        )

        reports: list[VerificationReport] = []
        for movie in movies:
            self.store.upsert_movie(movie)
            raw_avail = self._get_or_fetch_providers(movie.tmdb_id, refresh=refresh)
            plat_availabilities = self._build_platform_availabilities(
                raw_avail,
                platform_filter=platform_filter,
            )
            for plat in plat_availabilities:
                candidate_countries = (
                    explicit_countries
                    if explicit_countries is not None
                    else list(plat.all_countries[: self.config.verify_max_countries])
                )
                verifications: list[CountryVerification] = []
                verified: list[str] = []
                unavailable: list[str] = []
                inconclusive: list[str] = []
                for code in candidate_countries:
                    v = self._verify_country(movie, plat.service, code, refresh=refresh)
                    verifications.append(v)
                    if v.status == VerificationStatus.VERIFIED:
                        verified.append(code)
                    elif v.status == VerificationStatus.UNAVAILABLE:
                        unavailable.append(code)
                    else:
                        inconclusive.append(code)
                reports.append(
                    VerificationReport(
                        movie=movie,
                        service=plat.service,
                        verifications=tuple(verifications),
                        verified_countries=tuple(verified),
                        unavailable_countries=tuple(unavailable),
                        inconclusive_countries=tuple(inconclusive),
                    )
                )
        return reports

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
            nordvpn_socks_configured=self.config.has_nordvpn_socks_credentials,
            db_path=self.config.db_path,
            movie_count=stats["movie_count"],
            provider_record_count=stats["provider_record_count"],
            verification_record_count=stats["verification_record_count"],
            snapshot_count=stats["snapshot_count"],
            last_sync_at=stats["last_sync_at"],
        )
