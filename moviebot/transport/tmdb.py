from __future__ import annotations

import json
import logging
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

logger = logging.getLogger(__name__)

_API_KEY_RE = re.compile(r"api_key=[^&\s\"']+")
_BEARER_RE = re.compile(r"Bearer\s+[^\s\"']+", re.IGNORECASE)
_HEX32_RE = re.compile(r"^[0-9a-fA-F]{32}$")
_JWT_RE = re.compile(r"^eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$")
_MAX_RETRY_AFTER_SECONDS = 5.0


def _redact_secrets(text: str, extra_secrets: tuple[str, ...] = ()) -> str:
    redacted = _API_KEY_RE.sub("api_key=REDACTED", text)
    redacted = _BEARER_RE.sub("Bearer REDACTED", redacted)
    for secret in extra_secrets:
        if secret:
            redacted = redacted.replace(secret, "REDACTED")
    return redacted


def _extract_tmdb_status_message(
    exc: HTTPError,
    extra_secrets: tuple[str, ...] = (),
) -> str | None:
    try:
        raw = exc.read()
    except (OSError, ValueError):
        return None
    if not raw:
        return None
    try:
        text = raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else str(raw)
        payload = json.loads(text)
    except (UnicodeDecodeError, ValueError, TypeError):
        return None
    if not isinstance(payload, dict):
        return None
    status_message = payload.get("status_message")
    if not isinstance(status_message, str):
        return None
    cleaned = _redact_secrets(status_message.strip(), extra_secrets)
    return cleaned or None


def _credential_mismatch_hint(env_var: str, value: str) -> str | None:
    if env_var == "TMDB_ACCESS_TOKEN" and _HEX32_RE.match(value):
        return (
            "TMDB_ACCESS_TOKEN looks like a 32-character v3 API key; "
            "move it to TMDB_API_KEY or supply a v4 Read Access Token."
        )
    if env_var == "TMDB_API_KEY" and _JWT_RE.match(value):
        return (
            "TMDB_API_KEY looks like a JWT Read Access Token; "
            "move it to TMDB_ACCESS_TOKEN or supply a 32-character v3 API key."
        )
    return None


class TMDBTransport:
    """Pure stdlib urllib.request client for TMDB v3 API."""

    BASE_URL = "https://api.themoviedb.org/3"

    def __init__(
        self,
        tmdb_api_key: Any = None,
        tmdb_access_token: str | None = None,
        timeout: float = 10.0,
        max_retries: int = 2,
    ) -> None:
        if hasattr(tmdb_api_key, "tmdb_api_key") or hasattr(tmdb_api_key, "tmdb_access_token"):
            cfg = tmdb_api_key
            tmdb_api_key = getattr(cfg, "tmdb_api_key", None)
            if tmdb_access_token is None:
                tmdb_access_token = getattr(cfg, "tmdb_access_token", None)
        self._api_key = tmdb_api_key.strip() or None if isinstance(tmdb_api_key, str) else None
        self._access_token = (
            tmdb_access_token.strip() or None if isinstance(tmdb_access_token, str) else None
        )
        self._timeout = timeout
        self._max_retries = max_retries
        self._genre_map: dict[int, str] | None = None
        self._preferred_auth: str | None = None

    def _require_credentials(self) -> None:
        if not self._access_token and not self._api_key:
            raise AuthRequiredError(
                "TMDB credentials are not configured.",
                hint="Set TMDB_ACCESS_TOKEN or TMDB_API_KEY in your environment.",
            )

    def _request_json(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._require_credentials()
        extra_secrets = tuple(s for s in (self._access_token, self._api_key) if s)

        if self._preferred_auth == "api_key" and self._api_key:
            candidates = ["api_key"]
        else:
            candidates = []
            if self._access_token:
                candidates.append("access_token")
            if self._api_key:
                candidates.append("api_key")

        auth_failures: list[tuple[str, str, str | None]] = []

        for idx, candidate in enumerate(candidates):
            query: dict[str, Any] = dict(params or {})
            headers = {"Accept": "application/json"}
            if candidate == "access_token":
                assert self._access_token is not None
                headers["Authorization"] = f"Bearer {self._access_token}"
                env_var_name = "TMDB_ACCESS_TOKEN"
                secret_value = self._access_token
            else:
                assert self._api_key is not None
                query["api_key"] = self._api_key
                env_var_name = "TMDB_API_KEY"
                secret_value = self._api_key

            url = f"{self.BASE_URL}{path}"
            if query:
                url = f"{url}?{urlencode(query)}"

            for attempt in range(self._max_retries + 1):
                req = Request(url, headers=headers, method="GET")
                try:
                    with urlopen(req, timeout=self._timeout) as resp:
                        raw = resp.read().decode("utf-8")
                        if candidate == "api_key" and self._access_token:
                            self._preferred_auth = "api_key"
                        return json.loads(raw)
                except HTTPError as exc:
                    if exc.code == 401:
                        detail = _extract_tmdb_status_message(exc, extra_secrets) or _redact_secrets(
                            str(exc.reason), extra_secrets
                        )
                        mismatch_hint = _credential_mismatch_hint(env_var_name, secret_value)
                        auth_failures.append((env_var_name, detail, mismatch_hint))
                        has_next = idx + 1 < len(candidates)
                        if has_next and candidate == "access_token":
                            logger.warning(
                                "TMDB_ACCESS_TOKEN rejected with HTTP 401; "
                                "falling back to TMDB_API_KEY for this session."
                            )
                        break
                    if exc.code == 429:
                        if attempt < self._max_retries:
                            retry_after = 1.0
                            if exc.headers and exc.headers.get("Retry-After"):
                                try:
                                    retry_after = min(
                                        float(exc.headers["Retry-After"]),
                                        _MAX_RETRY_AFTER_SECONDS,
                                    )
                                except ValueError:
                                    retry_after = 1.0
                            time.sleep(max(0.0, retry_after))
                            continue
                        raise RateLimitedError(
                            "TMDB rate limit exceeded after retries.",
                            hint="Wait briefly and retry.",
                        ) from None
                    raise TransportError(
                        _redact_secrets(f"TMDB HTTP {exc.code}: {exc.reason}", extra_secrets)
                    ) from None
                except URLError as exc:
                    if isinstance(exc.reason, (TimeoutError, socket.timeout)):
                        raise TransportTimeoutError(
                            _redact_secrets(
                                f"TMDB request timed out after {self._timeout}s",
                                extra_secrets,
                            )
                        ) from None
                    raise TransportError(
                        _redact_secrets(f"TMDB network error: {exc.reason}", extra_secrets)
                    ) from None
                except (TimeoutError, socket.timeout):
                    raise TransportTimeoutError(
                        _redact_secrets(
                            f"TMDB request timed out after {self._timeout}s",
                            extra_secrets,
                        )
                    ) from None

        if auth_failures:
            env_names = " and ".join(name for name, _, _ in auth_failures)
            last_detail = auth_failures[-1][1]
            hints = [hint for _, _, hint in auth_failures if hint]
            hint = " ".join(hints) if hints else "Verify TMDB_ACCESS_TOKEN or TMDB_API_KEY."
            raise AuthRequiredError(
                _redact_secrets(
                    f"TMDB authentication failed (HTTP 401) for {env_names}: {last_detail}",
                    extra_secrets,
                ),
                hint=hint,
            )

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
