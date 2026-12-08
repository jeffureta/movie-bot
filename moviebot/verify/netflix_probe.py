"""Netflix geo-availability probe over NordVPN SOCKS5."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from moviebot.models import CountryVerification, VerificationSource, VerificationStatus
from moviebot.verify.socks5 import Socks5Error, Socks5HTTPSConnection

_UNAVAILABLE_MARKERS = (
    "remind me",
    "not available in your country",
    "unavailable in your region",
    "title not available",
)

_PLAYABLE_MARKERS = (
    '"playable":true',
    '"videoid":',
    'property="og:title"',
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _redact(text: str, username: str, password: str) -> str:
    out = text
    if username:
        out = out.replace(username, "***")
    if password:
        out = out.replace(password, "***")
    return out


class NetflixGeoProbe:
    """Probes https://www.netflix.com/title/<netflix_id> via Socks5HTTPSConnection."""

    def __init__(
        self,
        *,
        username: str,
        password: str,
        proxy_port: int = 1080,
        timeout: float = 10.0,
        connection_factory: Callable[..., Any] | None = None,
    ) -> None:
        self._username = username
        self._password = password
        self._proxy_port = proxy_port
        self._timeout = timeout
        self._connection_factory = connection_factory or Socks5HTTPSConnection

    def probe(self, netflix_id: str, country_code: str, proxy_host: str) -> CountryVerification:
        code = country_code.strip().upper()
        checked_at = _utc_now_iso()
        conn = None
        try:
            conn = self._connection_factory(
                host="www.netflix.com",
                port=443,
                proxy_host=proxy_host,
                proxy_port=self._proxy_port,
                username=self._username,
                password=self._password,
                timeout=self._timeout,
            )
            conn.request(
                "GET",
                f"/title/{netflix_id}",
                headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"},
            )
            resp = conn.getresponse()
            status = int(resp.status)
            body = resp.read().decode("utf-8", errors="replace").lower()
        except (Socks5Error, OSError, TimeoutError) as exc:
            return CountryVerification(
                country=code,
                status=VerificationStatus.INCONCLUSIVE,
                source=VerificationSource.NORDVPN_SOCKS5,
                checked_at=checked_at,
                detail=_redact(f"SOCKS5 probe error: {exc}", self._username, self._password),
            )
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass

        if status == 404 or any(marker in body for marker in _UNAVAILABLE_MARKERS):
            return CountryVerification(
                country=code,
                status=VerificationStatus.UNAVAILABLE,
                source=VerificationSource.NORDVPN_SOCKS5,
                checked_at=checked_at,
                detail=f"Netflix title {netflix_id} unavailable in {code} (HTTP {status})",
            )

        if status == 200 and any(marker in body for marker in _PLAYABLE_MARKERS):
            return CountryVerification(
                country=code,
                status=VerificationStatus.VERIFIED,
                source=VerificationSource.NORDVPN_SOCKS5,
                checked_at=checked_at,
                detail=f"Netflix title {netflix_id} playable in {code}",
            )

        return CountryVerification(
            country=code,
            status=VerificationStatus.INCONCLUSIVE,
            source=VerificationSource.NORDVPN_SOCKS5,
            checked_at=checked_at,
            detail=f"Ambiguous Netflix probe response (HTTP {status})",
        )
