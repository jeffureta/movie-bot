"""Live streaming availability verification package."""

from moviebot.verify.justwatch import JustWatchLiveVerifier
from moviebot.verify.netflix_probe import NetflixGeoProbe
from moviebot.verify.socks5 import (
    DEFAULT_NORDVPN_SOCKS5_HOSTS,
    Socks5Error,
    Socks5HTTPSConnection,
    resolve_socks5_host,
    socks5_connect,
)
from moviebot.verify.verifier import (
    AvailabilityVerifier,
    HybridAvailabilityVerifier,
    MockAvailabilityVerifier,
    build_verifier,
)

__all__ = [
    "AvailabilityVerifier",
    "DEFAULT_NORDVPN_SOCKS5_HOSTS",
    "HybridAvailabilityVerifier",
    "JustWatchLiveVerifier",
    "MockAvailabilityVerifier",
    "NetflixGeoProbe",
    "Socks5Error",
    "Socks5HTTPSConnection",
    "build_verifier",
    "resolve_socks5_host",
    "socks5_connect",
]
