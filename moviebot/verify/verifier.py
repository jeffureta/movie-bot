"""Availability verifier protocol, hybrid verifier, mock verifier, and factory."""

from __future__ import annotations

import os
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Protocol, runtime_checkable

from moviebot.config import MovieBotConfig
from moviebot.models import (
    CountryVerification,
    Movie,
    StreamingService,
    VerificationSource,
    VerificationStatus,
)
from moviebot.verify.justwatch import JustWatchLiveVerifier
from moviebot.verify.netflix_probe import NetflixGeoProbe
from moviebot.verify.socks5 import resolve_socks5_host

_MOCK_VERIFIED_COUNTRIES = frozenset({"US", "CA", "DE", "FR", "JP", "AU", "BR"})


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@runtime_checkable
class AvailabilityVerifier(Protocol):
    def verify(
        self,
        movie: Movie,
        service: StreamingService,
        country_code: str,
    ) -> CountryVerification:
        ...


class MockAvailabilityVerifier:
    """Deterministic offline verifier for tests and mock transport mode."""

    def verify(
        self,
        movie: Movie,
        service: StreamingService,
        country_code: str,
    ) -> CountryVerification:
        code = country_code.strip().upper()
        checked_at = _utc_now_iso()
        if movie.tmdb_id == 900001 and service == StreamingService.NETFLIX:
            if code == "US":
                return CountryVerification(
                    country=code,
                    status=VerificationStatus.VERIFIED,
                    source=VerificationSource.MOCK,
                    checked_at=checked_at,
                    detail="Mock verified for Aurora Protocol in US",
                )
            if code == "GB":
                return CountryVerification(
                    country=code,
                    status=VerificationStatus.UNAVAILABLE,
                    source=VerificationSource.MOCK,
                    checked_at=checked_at,
                    detail="Mock unavailable for Aurora Protocol in GB",
                )

        if code in _MOCK_VERIFIED_COUNTRIES:
            return CountryVerification(
                country=code,
                status=VerificationStatus.VERIFIED,
                source=VerificationSource.MOCK,
                checked_at=checked_at,
                detail=f"Mock verified in {code}",
            )
        return CountryVerification(
            country=code,
            status=VerificationStatus.INCONCLUSIVE,
            source=VerificationSource.MOCK,
            checked_at=checked_at,
            detail=f"Mock inconclusive in {code}",
        )


class HybridAvailabilityVerifier:
    """Uses NetflixGeoProbe over SOCKS5 when configured, falling back to JustWatchLiveVerifier."""

    def __init__(
        self,
        *,
        justwatch: JustWatchLiveVerifier | None = None,
        netflix_probe: NetflixGeoProbe | None = None,
        socks5_overrides: Mapping[str, str] | Sequence[tuple[str, str]] = (),
    ) -> None:
        self._justwatch = justwatch or JustWatchLiveVerifier()
        self._netflix_probe = netflix_probe
        self._socks5_overrides = socks5_overrides

    def verify(
        self,
        movie: Movie,
        service: StreamingService,
        country_code: str,
    ) -> CountryVerification:
        code = country_code.strip().upper()
        if service == StreamingService.NETFLIX and self._netflix_probe is not None:
            proxy_host = resolve_socks5_host(code, self._socks5_overrides)
            if proxy_host:
                netflix_id = self._justwatch.resolve_netflix_title_id(movie, code)
                if netflix_id:
                    probe_result = self._netflix_probe.probe(netflix_id, code, proxy_host)
                    if probe_result.status != VerificationStatus.INCONCLUSIVE:
                        return probe_result

        return self._justwatch.verify(movie, service, code)


def build_verifier(config: MovieBotConfig) -> AvailabilityVerifier:
    """Build an AvailabilityVerifier from MovieBotConfig."""
    if config.transport_mode.strip().lower() == "mock":
        return MockAvailabilityVerifier()

    timeout = float(getattr(config, "timeout_seconds", 10) or 10)
    justwatch = JustWatchLiveVerifier(timeout=timeout)

    username = (
        getattr(config, "nordvpn_socks5_username", None)
        or os.environ.get("NORDVPN_SOCKS5_USERNAME")
        or ""
    ).strip()
    password = (
        getattr(config, "nordvpn_socks5_password", None)
        or os.environ.get("NORDVPN_SOCKS5_PASSWORD")
        or ""
    ).strip()

    netflix_probe = (
        NetflixGeoProbe(username=username, password=password, timeout=timeout)
        if username and password
        else None
    )
    return HybridAvailabilityVerifier(justwatch=justwatch, netflix_probe=netflix_probe)
