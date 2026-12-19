from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class StreamingService(str, Enum):
    NETFLIX = "netflix"
    AMAZON = "amazon"
    DISNEY = "disney"
    PARAMOUNT = "paramount"

    @property
    def display_name(self) -> str:
        names = {
            StreamingService.NETFLIX: "Netflix",
            StreamingService.AMAZON: "Amazon Prime Video",
            StreamingService.DISNEY: "Disney+",
            StreamingService.PARAMOUNT: "Paramount+",
        }
        return names[self]


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    UNAVAILABLE = "unavailable"
    INCONCLUSIVE = "inconclusive"


class VerificationSource(str, Enum):
    NORDVPN_SOCKS5 = "nordvpn_socks5"
    JUSTWATCH_GRAPHQL = "justwatch_graphql"
    MOCK = "mock"


@dataclass(frozen=True, slots=True)
class CountryVerification:
    country: str
    status: VerificationStatus
    source: VerificationSource
    checked_at: str
    detail: str = ""
    has_english_audio: bool | None = None
    has_english_subtitles: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "country": self.country,
            "status": self.status.value,
            "source": self.source.value,
            "checked_at": self.checked_at,
            "detail": self.detail,
        }
        if self.has_english_audio is not None:
            payload["has_english_audio"] = self.has_english_audio
        if self.has_english_subtitles is not None:
            payload["has_english_subtitles"] = self.has_english_subtitles
        return payload


@dataclass(frozen=True, slots=True)
class VerificationReport:
    movie: Movie
    service: StreamingService
    verifications: tuple[CountryVerification, ...]
    verified_countries: tuple[str, ...]
    unavailable_countries: tuple[str, ...]
    inconclusive_countries: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "movie": self.movie.to_dict(),
            "service": self.service.value,
            "display_name": self.service.display_name,
            "verifications": [v.to_dict() for v in self.verifications],
            "verified_countries": list(self.verified_countries),
            "unavailable_countries": list(self.unavailable_countries),
            "inconclusive_countries": list(self.inconclusive_countries),
        }


@dataclass(frozen=True, slots=True)
class Movie:
    tmdb_id: int
    title: str
    release_date: str
    release_year: int
    vote_average: float
    vote_count: int
    popularity: float
    genres: tuple[str, ...]
    overview: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "tmdb_id": self.tmdb_id,
            "title": self.title,
            "release_date": self.release_date,
            "release_year": self.release_year,
            "vote_average": self.vote_average,
            "vote_count": self.vote_count,
            "popularity": self.popularity,
            "genres": list(self.genres),
            "overview": self.overview,
        }


@dataclass(frozen=True, slots=True)
class PlatformAvailability:
    service: StreamingService
    priority_countries: tuple[str, ...]
    other_countries: tuple[str, ...]
    all_countries: tuple[str, ...]
    total_countries: int
    verifications: tuple[CountryVerification, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        from moviebot.nordvpn import is_dub_risk_country

        by_country = {v.country: v for v in self.verifications}
        dub_risk = [
            c
            for c in self.all_countries
            if is_dub_risk_country(c)
            and (
                (v := by_country.get(c)) is None
                or (v.has_english_audio is not True and v.has_english_subtitles is not True)
            )
        ]
        payload: dict[str, Any] = {
            "service": self.service.value,
            "display_name": self.service.display_name,
            "priority_countries": list(self.priority_countries),
            "other_countries": list(self.other_countries),
            "all_countries": list(self.all_countries),
            "total_countries": self.total_countries,
            "recommended_country": self.all_countries[0] if self.all_countries else None,
            "dub_risk_countries": dub_risk,
        }
        if self.verifications:
            payload["verifications"] = [v.to_dict() for v in self.verifications]
        return payload


@dataclass(frozen=True, slots=True)
class MovieAvailability:
    movie: Movie
    platforms: tuple[PlatformAvailability, ...]
    cached_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "movie": self.movie.to_dict(),
            "platforms": [p.to_dict() for p in self.platforms],
            "cached_at": self.cached_at,
        }


@dataclass(frozen=True, slots=True)
class AvailabilityDiff:
    year: int
    new_movies: tuple[dict[str, Any], ...]
    added_availability: tuple[dict[str, Any], ...]
    previous_snapshot_at: str | None
    current_snapshot_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "year": self.year,
            "new_movies": list(self.new_movies),
            "added_availability": list(self.added_availability),
            "previous_snapshot_at": self.previous_snapshot_at,
            "current_snapshot_at": self.current_snapshot_at,
        }


@dataclass(frozen=True, slots=True)
class CacheStatus:
    transport_mode: str
    credentials_configured: bool
    db_path: str
    movie_count: int
    provider_record_count: int
    snapshot_count: int
    last_sync_at: str | None
    nordvpn_socks_configured: bool = False
    verification_record_count: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "transport_mode": self.transport_mode,
            "credentials_configured": self.credentials_configured,
            "db_path": self.db_path,
            "movie_count": self.movie_count,
            "provider_record_count": self.provider_record_count,
            "snapshot_count": self.snapshot_count,
            "last_sync_at": self.last_sync_at,
            "nordvpn_socks_configured": self.nordvpn_socks_configured,
            "verification_record_count": self.verification_record_count,
        }


class MovieBotError(Exception):
    error_code: str = "MOVIEBOT_ERROR"

    def __init__(self, message: str, hint: str = "", error_code: str | None = None) -> None:
        super().__init__(message)
        if error_code is not None:
            self.error_code = error_code
        self.message = message
        self.hint = hint


class AuthRequiredError(MovieBotError):
    error_code = "AUTH_REQUIRED"


class RateLimitedError(MovieBotError):
    error_code = "RATE_LIMITED"


class TransportTimeoutError(MovieBotError):
    error_code = "TRANSPORT_TIMEOUT"


class TransportError(MovieBotError):
    error_code = "TRANSPORT_ERROR"


class InvalidArgumentError(MovieBotError):
    error_code = "INVALID_ARGUMENT"


class NoDataError(MovieBotError):
    error_code = "NO_DATA"
