from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from moviebot.nordvpn import DEFAULT_PRIORITY_COUNTRIES


@dataclass(frozen=True, slots=True)
class MovieBotConfig:
    tmdb_access_token: str | None = None
    tmdb_api_key: str | None = None
    transport_mode: str = "tmdb"
    db_path: str = "data/moviebot.db"
    cache_ttl_hours: int = 24
    min_votes: int = 20
    max_candidates: int = 100
    timeout_seconds: int = 15
    priority_countries: tuple[str, ...] = DEFAULT_PRIORITY_COUNTRIES
    nordvpn_socks_user: str | None = None
    nordvpn_socks_pass: str | None = None
    nordvpn_socks_hosts: tuple[tuple[str, str], ...] = ()
    verify_ttl_hours: int = 6
    verify_max_countries: int = 5
    verify_timeout_seconds: int = 10
    home_region: str = "PH"

    @property
    def has_tmdb_credentials(self) -> bool:
        return bool(self.tmdb_access_token or self.tmdb_api_key)

    @property
    def has_nordvpn_socks_credentials(self) -> bool:
        return bool(self.nordvpn_socks_user and self.nordvpn_socks_pass)

    def to_safe_dict(self) -> dict[str, Any]:
        return {
            "has_tmdb_credentials": self.has_tmdb_credentials,
            "has_nordvpn_socks_credentials": self.has_nordvpn_socks_credentials,
            "transport_mode": self.transport_mode,
            "db_path": self.db_path,
            "cache_ttl_hours": self.cache_ttl_hours,
            "min_votes": self.min_votes,
            "max_candidates": self.max_candidates,
            "timeout_seconds": self.timeout_seconds,
            "priority_countries": list(self.priority_countries),
            "verify_ttl_hours": self.verify_ttl_hours,
            "verify_max_countries": self.verify_max_countries,
            "verify_timeout_seconds": self.verify_timeout_seconds,
            "home_region": self.home_region,
        }


def _parse_dotenv(path: Path) -> dict[str, str]:
    if not path.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            result[key] = value
    return result


def _normalize_credential(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    lowered = text.lower()
    if (
        lowered.startswith("your_")
        or lowered.endswith("_here")
        or lowered in {"changeme", "replace_me", "placeholder"}
    ):
        return None
    return text


def _parse_priority_countries(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        items = [part.strip().upper() for part in value.split(",") if part.strip()]
        return tuple(items) if items else DEFAULT_PRIORITY_COUNTRIES
    if isinstance(value, (list, tuple)):
        items = [str(part).strip().upper() for part in value if str(part).strip()]
        return tuple(items) if items else DEFAULT_PRIORITY_COUNTRIES
    return DEFAULT_PRIORITY_COUNTRIES


def _parse_socks_hosts(value: Any) -> tuple[tuple[str, str], ...]:
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return ()
        if stripped.startswith("{"):
            parsed = json.loads(stripped)
            if isinstance(parsed, dict):
                return tuple(
                    (str(k).strip().upper(), str(v).strip())
                    for k, v in parsed.items()
                    if str(k).strip() and str(v).strip()
                )
        pairs: list[tuple[str, str]] = []
        for item in stripped.split(","):
            part = item.strip()
            if "=" not in part:
                continue
            cc, host = part.split("=", 1)
            cc_clean = cc.strip().upper()
            host_clean = host.strip()
            if cc_clean and host_clean:
                pairs.append((cc_clean, host_clean))
        return tuple(pairs)
    if isinstance(value, dict):
        return tuple(
            (str(k).strip().upper(), str(v).strip())
            for k, v in value.items()
            if str(k).strip() and str(v).strip()
        )
    if isinstance(value, (list, tuple)):
        pairs = []
        for entry in value:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                cc_clean = str(entry[0]).strip().upper()
                host_clean = str(entry[1]).strip()
                if cc_clean and host_clean:
                    pairs.append((cc_clean, host_clean))
        return tuple(pairs)
    return ()


def load_config(
    base_dir: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> MovieBotConfig:
    """Load config with precedence: defaults -> data/config.json -> .env -> env."""
    root = base_dir if base_dir is not None else Path.cwd()
    effective_env = os.environ if env is None else env

    values: dict[str, Any] = {
        "tmdb_access_token": None,
        "tmdb_api_key": None,
        "transport_mode": "tmdb",
        "db_path": str(root / "data" / "moviebot.db"),
        "cache_ttl_hours": 24,
        "min_votes": 20,
        "max_candidates": 100,
        "timeout_seconds": 15,
        "priority_countries": DEFAULT_PRIORITY_COUNTRIES,
        "nordvpn_socks_user": None,
        "nordvpn_socks_pass": None,
        "nordvpn_socks_hosts": (),
        "verify_ttl_hours": 6,
        "verify_max_countries": 5,
        "verify_timeout_seconds": 10,
        "home_region": "PH",
    }

    config_json_path = root / "data" / "config.json"
    if config_json_path.is_file():
        raw_json = json.loads(config_json_path.read_text(encoding="utf-8"))
        if isinstance(raw_json, dict):
            for key in values:
                if key in raw_json and raw_json[key] is not None:
                    if key == "priority_countries":
                        values[key] = _parse_priority_countries(raw_json[key])
                    elif key == "nordvpn_socks_hosts":
                        values[key] = _parse_socks_hosts(raw_json[key])
                    elif key in ("tmdb_access_token", "tmdb_api_key", "nordvpn_socks_user", "nordvpn_socks_pass"):
                        values[key] = _normalize_credential(raw_json[key])
                    elif key == "home_region":
                        values[key] = str(raw_json[key]).strip().upper() or "PH"
                    else:
                        values[key] = raw_json[key]

    env_key_map: dict[str, tuple[str, Any]] = {
        "TMDB_ACCESS_TOKEN": ("tmdb_access_token", _normalize_credential),
        "TMDB_API_KEY": ("tmdb_api_key", _normalize_credential),
        "MOVIEBOT_TRANSPORT": ("transport_mode", str),
        "MOVIEBOT_DB_PATH": ("db_path", str),
        "MOVIEBOT_CACHE_TTL_HOURS": ("cache_ttl_hours", int),
        "MOVIEBOT_MIN_VOTES": ("min_votes", int),
        "MOVIEBOT_MAX_CANDIDATES": ("max_candidates", int),
        "MOVIEBOT_TIMEOUT_SECONDS": ("timeout_seconds", int),
        "MOVIEBOT_PRIORITY_COUNTRIES": ("priority_countries", _parse_priority_countries),
        "NORDVPN_SOCKS_USER": ("nordvpn_socks_user", _normalize_credential),
        "NORDVPN_SOCKS_PASS": ("nordvpn_socks_pass", _normalize_credential),
        "MOVIEBOT_NORDVPN_SOCKS_HOSTS": ("nordvpn_socks_hosts", _parse_socks_hosts),
        "MOVIEBOT_VERIFY_TTL_HOURS": ("verify_ttl_hours", int),
        "MOVIEBOT_VERIFY_MAX_COUNTRIES": ("verify_max_countries", int),
        "MOVIEBOT_VERIFY_TIMEOUT_SECONDS": ("verify_timeout_seconds", int),
        "MOVIEBOT_HOME_REGION": ("home_region", lambda v: str(v).strip().upper() or "PH"),
    }

    dotenv_values = _parse_dotenv(root / ".env")
    for source in (dotenv_values, effective_env):
        for env_key, (field_name, caster) in env_key_map.items():
            raw_val = source.get(env_key)
            if raw_val is not None and raw_val != "":
                values[field_name] = caster(raw_val)

    return MovieBotConfig(**values)
