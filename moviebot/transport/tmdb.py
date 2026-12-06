from __future__ import annotations

import json
import re
import socket
import time
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from moviebot.models import (
    AuthRequiredError,
    Movie,
    RateLimitedError,
    TransportError,
    TransportTimeoutError,
)

_API_KEY_RE = re.compile(r"api_key=[^&\s\"']+")
_MAX_RETRY_AFTER_SECONDS = 5.0


def _redact_secrets(text: str) -> str:
    return _API_KEY_RE.sub("api_key=REDACTED", text)


class TMDBTransport:
    """Pure stdlib urllib.request client for TMDB v3 API."""

    BASE_URL = "https://api.themoviedb.org/3"

    def __init__(
        self,
        tmdb_api_key: str | None = None,
        tmdb_access_token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
    ) -> None:
        self._api_key = tmdb_api_key
        self._access_token = tmdb_access_token
        self._timeout = timeout
        self._max_retries = max_retries
        self._genre_map: dict[int, str] | None = None

    def _require_credentials(self) -> None:
        if not self._access_token and not self._api_key:
            raise AuthRequiredError(
                "TMDB credentials are not configured.",
                hint="Set TMDB_ACCESS_TOKEN or TMDB_API_KEY in your environment.",
            )

    def _request_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._require_credentials()
        query: dict[str, Any] = dict(params or {})
        headers = {"Accept": "application/json"}
        if self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"
        elif self._api_key:
            query["api_key"] = self._api_key

        url = f"{self.BASE_URL}{path}"
        if query:
            url = f"{url}?{urlencode(query)}"

        for attempt in range(self._max_retries + 1):
            req = Request(url, headers=headers, method="GET")
            try:
                with urlopen(req, timeout=self._timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    return json.loads(raw)
            except HTTPError as exc:
                if exc.code == 401:
                    raise AuthRequiredError(
                        _redact_secrets(f"TMDB authentication failed (HTTP 401): {exc.reason}"),
                        hint="Verify TMDB_ACCESS_TOKEN or TMDB_API_KEY.",
                    ) from None
                if exc.code == 429:
                    if attempt < self._max_retries:
                        retry_after = 1.0
                        if exc.headers and exc.headers.get("Retry-After"):
                            try:
                                retry_after = min(float(exc.headers["Retry-After"]), _MAX_RETRY_AFTER_SECONDS)
                            except ValueError:
                                retry_after = 1.0
                        time.sleep(max(0.0, retry_after))
                        continue
                    raise RateLimitedError(
                        "TMDB rate limit exceeded after retries.",
                        hint="Wait briefly and retry.",
                    ) from None
                raise TransportError(
                    _redact_secrets(f"TMDB HTTP {exc.code}: {exc.reason}")
                ) from None
            except URLError as exc:
                if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                    raise TransportTimeoutError(
                        _redact_secrets(f"TMDB request timed out after {self._timeout}s")
                    ) from None
                raise TransportError(
                    _redact_secrets(f"TMDB network error: {exc.reason}")
                ) from None
            except (TimeoutError, socket.timeout):
                raise TransportTimeoutError(
                    _redact_secrets(f"TMDB request timed out after {self._timeout}s")
                ) from None

        raise TransportError("TMDB request failed unexpectedly.")

    def _get_genre_map(self) -> dict[int, str]:
        if self._genre_map is None:
            data = self._request_json("/genre/movie/list", {"language": "en-US"})
            genres = data.get("genres") or []
            self._genre_map = {
                int(g["id"]): str(g["name"])
                for g in genres
                if isinstance(g, dict) and "id" in g and "name" in g
            }
        return self._genre_map

    def _parse_movie(self, item: dict[str, Any], genre_map: dict[int, str]) -> Movie:
        release_date = str(item.get("release_date") or "")
        release_year = int(release_date[:4]) if len(release_date) >= 4 and release_date[:4].isdigit() else 0
        genre_ids = item.get("genre_ids") or []
        genres = tuple(genre_map[gid] for gid in genre_ids if gid in genre_map)
        return Movie(
            tmdb_id=int(item["id"]),
            title=str(item.get("title") or ""),
            release_date=release_date,
            release_year=release_year,
            vote_average=float(item.get("vote_average") or 0.0),
            vote_count=int(item.get("vote_count") or 0),
            popularity=float(item.get("popularity") or 0.0),
            genres=genres,
            overview=str(item.get("overview") or ""),
        )

    def discover_movies(self, year: int, min_votes: int, max_candidates: int) -> list[Movie]:
        genre_map = self._get_genre_map()
        movies: list[Movie] = []
        page = 1
        while len(movies) < max_candidates:
            data = self._request_json(
                "/discover/movie",
                {
                    "primary_release_year": year,
                    "sort_by": "popularity.desc",
                    "vote_count.gte": min_votes,
                    "page": page,
                },
            )
            results = data.get("results") or []
            if not results:
                break
            for item in results:
                movies.append(self._parse_movie(item, genre_map))
                if len(movies) >= max_candidates:
                    break
            total_pages = int(data.get("total_pages") or 1)
            if page >= total_pages:
                break
            page += 1
        return movies

    def get_watch_providers(self, tmdb_id: int) -> dict[str, Any]:
        return self._request_json(f"/movie/{tmdb_id}/watch/providers")

    def search_movies(self, query: str, year: int | None = None) -> list[Movie]:
        genre_map = self._get_genre_map()
        params: dict[str, Any] = {"query": query}
        if year is not None:
            params["primary_release_year"] = year
        data = self._request_json("/search/movie", params)
        results = data.get("results") or []
        return [self._parse_movie(item, genre_map) for item in results]
