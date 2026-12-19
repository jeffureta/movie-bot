"""JustWatch GraphQL live availability verifier (pure Python stdlib)."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from moviebot.models import (
    CountryVerification,
    Movie,
    StreamingService,
    VerificationSource,
    VerificationStatus,
)

JUSTWATCH_GRAPHQL_URL = "https://apis.justwatch.com/graphql"

SERVICE_SHORT_NAMES: dict[StreamingService, set[str]] = {
    StreamingService.NETFLIX: {"nfx", "nfa"},
    StreamingService.AMAZON: {"amp", "prv"},
    StreamingService.DISNEY: {"dnp"},
    StreamingService.PARAMOUNT: {"pmp", "prp"},
}

_NETFLIX_ID_RE = re.compile(r"netflix\.com/(?:title|watch)/(\d+)")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

_GRAPHQL_QUERY = """
query GetPopularTitles($country: Country!, $language: Language!, $filter: TitleFilter) {
  popularTitles(country: $country, filter: $filter, first: 5) {
    edges {
      node {
        content(country: $country, language: $language) {
          title
          originalReleaseYear
        }
        offers(country: $country, platform: WEB) {
          monetizationType
          standardWebURL
          audioLanguages
          subtitleLanguages
          package {
            shortName
          }
        }
      }
    }
  }
}
""".strip()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _is_english_lang(value: Any) -> bool:
    text = str(value).strip().lower()
    return text == "en" or text.startswith(("en-", "en_", "eng"))


def _extract_english_flags(offers: list[dict[str, Any]]) -> tuple[bool | None, bool | None]:
    saw_audio = False
    has_en_audio = False
    saw_subs = False
    has_en_subs = False
    for offer in offers:
        audio = offer.get("audioLanguages")
        if isinstance(audio, list):
            saw_audio = True
            if any(_is_english_lang(lang) for lang in audio):
                has_en_audio = True
        subs = offer.get("subtitleLanguages")
        if isinstance(subs, list):
            saw_subs = True
            if any(_is_english_lang(lang) for lang in subs):
                has_en_subs = True
    return (has_en_audio if saw_audio else None, has_en_subs if saw_subs else None)


def _normalize_title(title: str) -> str:
    return _NON_ALNUM_RE.sub(" ", title.lower()).strip()


def _extract_year(release_date: str) -> int | None:
    if len(release_date) >= 4 and release_date[:4].isdigit():
        return int(release_date[:4])
    return None


def _default_request(url: str, body: bytes, headers: dict[str, str], timeout: float) -> bytes:
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


class JustWatchLiveVerifier:
    """Verifies streaming availability via JustWatch's public GraphQL API."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        request_fn: Callable[[str, bytes, dict[str, str], float], bytes] | None = None,
    ) -> None:
        self._timeout = timeout
        self._request_fn = request_fn or _default_request

    def _query_edges(self, movie: Movie, country_code: str) -> list[dict[str, Any]]:
        payload = json.dumps({
            "query": _GRAPHQL_QUERY,
            "variables": {
                "country": country_code.strip().upper(),
                "language": "en",
                "filter": {"searchQuery": movie.title},
            },
        }).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "movie-bot/1.0",
        }
        raw = self._request_fn(JUSTWATCH_GRAPHQL_URL, payload, headers, self._timeout)
        data = json.loads(raw.decode("utf-8"))
        edges = data.get("data", {}).get("popularTitles", {}).get("edges", [])
        return edges if isinstance(edges, list) else []

    def _find_matching_node(self, movie: Movie, edges: list[dict[str, Any]]) -> dict[str, Any] | None:
        target_title = _normalize_title(movie.title)
        target_year = _extract_year(movie.release_date)

        for edge in edges:
            node = edge.get("node") if isinstance(edge, dict) else None
            if not isinstance(node, dict):
                continue
            content = node.get("content") or {}
            node_title = _normalize_title(str(content.get("title", "")))
            if node_title != target_title:
                continue
            node_year = content.get("originalReleaseYear")
            if target_year is not None and isinstance(node_year, int):
                if abs(node_year - target_year) > 1:
                    continue
            return node
        return None

    def _matching_flatrate_offers(
        self, node: dict[str, Any], service: StreamingService
    ) -> list[dict[str, Any]]:
        short_names = SERVICE_SHORT_NAMES.get(service, set())
        offers = node.get("offers") or []
        matched: list[dict[str, Any]] = []
        for offer in offers:
            if not isinstance(offer, dict):
                continue
            if str(offer.get("monetizationType", "")).upper() != "FLATRATE":
                continue
            pkg = offer.get("package") or {}
            if str(pkg.get("shortName", "")).lower() in short_names:
                matched.append(offer)
        return matched

    def resolve_netflix_title_id(self, movie: Movie, country_code: str) -> str | None:
        """Resolve the numeric Netflix title ID from JustWatch offers, if available."""
        try:
            edges = self._query_edges(movie, country_code)
        except (OSError, urllib.error.URLError, ValueError):
            return None
        node = self._find_matching_node(movie, edges)
        if node is None:
            return None
        for offer in self._matching_flatrate_offers(node, StreamingService.NETFLIX):
            url = str(offer.get("standardWebURL", ""))
            match = _NETFLIX_ID_RE.search(url)
            if match:
                return match.group(1)
        return None

    def verify(
        self,
        movie: Movie,
        service: StreamingService,
        country_code: str,
    ) -> CountryVerification:
        """Check whether the movie has a FLATRATE offer for service in country_code."""
        code = country_code.strip().upper()
        checked_at = _utc_now_iso()
        try:
            edges = self._query_edges(movie, code)
        except (OSError, urllib.error.URLError, ValueError) as exc:
            return CountryVerification(
                country=code,
                status=VerificationStatus.INCONCLUSIVE,
                source=VerificationSource.JUSTWATCH_GRAPHQL,
                checked_at=checked_at,
                detail=f"JustWatch request failed: {exc}",
            )

        node = self._find_matching_node(movie, edges)
        if node is None:
            return CountryVerification(
                country=code,
                status=VerificationStatus.UNAVAILABLE,
                source=VerificationSource.JUSTWATCH_GRAPHQL,
                checked_at=checked_at,
                detail="No matching title found on JustWatch",
            )

        offers = self._matching_flatrate_offers(node, service)
        if offers:
            has_en_audio, has_en_subs = _extract_english_flags(offers)
            return CountryVerification(
                country=code,
                status=VerificationStatus.VERIFIED,
                source=VerificationSource.JUSTWATCH_GRAPHQL,
                checked_at=checked_at,
                detail=f"Flatrate offer found ({len(offers)})",
                has_english_audio=has_en_audio,
                has_english_subtitles=has_en_subs,
            )

        return CountryVerification(
            country=code,
            status=VerificationStatus.UNAVAILABLE,
            source=VerificationSource.JUSTWATCH_GRAPHQL,
            checked_at=checked_at,
            detail="No flatrate offer for service",
        )
