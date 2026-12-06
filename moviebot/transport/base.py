from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Protocol

from moviebot.models import Movie


class MovieTransport(Protocol):
    """Transport protocol for discovering movies and fetching watch providers."""

    def discover_movies(self, year: int, min_votes: int, max_candidates: int) -> list[Movie]: ...

    def get_watch_providers(self, tmdb_id: int) -> dict[str, Any]: ...

    def search_movies(self, query: str, year: int | None = None) -> list[Movie]: ...


class MockMovieTransport:
    """Deterministic in-memory transport for offline tests and demos."""

    def __init__(self, base_year: int | None = None) -> None:
        year = base_year or datetime.now(timezone.utc).year
        self._movies: tuple[Movie, ...] = (
            Movie(
                tmdb_id=900001,
                title="Aurora Protocol",
                release_date=f"{year}-02-14",
                release_year=year,
                vote_average=8.1,
                vote_count=640,
                popularity=245.5,
                genres=("Sci-Fi", "Thriller"),
                overview="A deep-space relay uncovers a signal from beneath Europa.",
            ),
            Movie(
                tmdb_id=900002,
                title="The Lisbon Cipher",
                release_date=f"{year}-03-22",
                release_year=year,
                vote_average=7.6,
                vote_count=410,
                popularity=198.2,
                genres=("Mystery", "Drama"),
                overview="An archivist decodes a centuries-old maritime ledger.",
            ),
            Movie(
                tmdb_id=900003,
                title="Starlight Harbor",
                release_date=f"{year}-04-05",
                release_year=year,
                vote_average=7.9,
                vote_count=520,
                popularity=175.0,
                genres=("Animation", "Family"),
                overview="Two siblings restore an abandoned lighthouse.",
            ),
            Movie(
                tmdb_id=900004,
                title="Iron Meridian",
                release_date=f"{year}-01-19",
                release_year=year,
                vote_average=7.2,
                vote_count=310,
                popularity=154.3,
                genres=("Action", "Adventure"),
                overview="A mountain rescue team faces an unexpected blizzard.",
            ),
            Movie(
                tmdb_id=900005,
                title="Silent Conservatory",
                release_date=f"{year}-05-01",
                release_year=year,
                vote_average=6.9,
                vote_count=180,
                popularity=110.4,
                genres=("Drama",),
                overview="A cellist returns to her hometown conservatory.",
            ),
            Movie(
                tmdb_id=900006,
                title="Festival Ghost",
                release_date=f"{year}-06-11",
                release_year=year,
                vote_average=7.4,
                vote_count=120,
                popularity=92.0,
                genres=("Documentary",),
                overview="A touring indie film still awaiting streaming distribution.",
            ),
        )
        self._providers: dict[int, dict[str, Any]] = {
            900001: {
                "id": 900001,
                "results": {
                    "US": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]},
                    "GB": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]},
                    "JP": {"flatrate": [{"provider_id": 9, "provider_name": "Amazon Prime Video"}]},
                    "RU": {"flatrate": [{"provider_id": 8, "provider_name": "Netflix"}]},
                },
            },
            900002: {
                "id": 900002,
                "results": {
                    "DE": {"flatrate": [{"provider_id": 119, "provider_name": "Amazon Prime Video"}]},
                    "FR": {"flatrate": [{"provider_id": 531, "provider_name": "Paramount+"}]},
                    "CN": {"flatrate": [{"provider_id": 119, "provider_name": "Amazon Prime Video"}]},
                },
            },
            900003: {
                "id": 900003,
                "results": {
                    "CA": {"flatrate": [{"provider_id": 337, "provider_name": "Disney+"}]},
                    "AU": {"flatrate": [{"provider_id": 337, "provider_name": "Disney+"}]},
                    "US": {"rent": [{"provider_id": 8, "provider_name": "Netflix"}]},
                },
            },
            900004: {
                "id": 900004,
                "results": {
                    "US": {"flatrate": [{"provider_id": 531, "provider_name": "Paramount+"}]},
                    "KP": {"flatrate": [{"provider_id": 2303, "provider_name": "Paramount+"}]},
                },
            },
            900005: {
                "id": 900005,
                "results": {
                    "BR": {"flatrate": [{"provider_id": 1796, "provider_name": "Netflix with Ads"}]},
                    "MX": {"buy": [{"provider_id": 9, "provider_name": "Amazon Prime Video"}]},
                },
            },
            900006: {
                "id": 900006,
                "results": {
                    "US": {"rent": [{"provider_id": 2, "provider_name": "Apple TV"}]},
                },
            },
        }

    def discover_movies(self, year: int, min_votes: int, max_candidates: int) -> list[Movie]:
        filtered = [
            m for m in self._movies if m.release_year == year and m.vote_count >= min_votes
        ]
        filtered.sort(key=lambda m: m.popularity, reverse=True)
        return filtered[:max_candidates]

    def get_watch_providers(self, tmdb_id: int) -> dict[str, Any]:
        return self._providers.get(tmdb_id, {"id": tmdb_id, "results": {}})

    def search_movies(self, query: str, year: int | None = None) -> list[Movie]:
        q = query.strip().lower()
        results = [
            m
            for m in self._movies
            if q in m.title.lower() and (year is None or m.release_year == year)
        ]
        return results
