from __future__ import annotations

from collections.abc import Iterable

COUNTRY_NAMES: dict[str, str] = {
    "AL": "Albania",
    "DZ": "Algeria",
    "AD": "Andorra",
    "AR": "Argentina",
    "AM": "Armenia",
    "AU": "Australia",
    "AT": "Austria",
    "AZ": "Azerbaijan",
    "BS": "Bahamas",
    "BD": "Bangladesh",
    "BE": "Belgium",
    "BZ": "Belize",
    "BT": "Bhutan",
    "BO": "Bolivia",
    "BA": "Bosnia and Herzegovina",
    "BR": "Brazil",
    "BN": "Brunei",
    "BG": "Bulgaria",
    "KH": "Cambodia",
    "CA": "Canada",
    "CL": "Chile",
    "CO": "Colombia",
    "CR": "Costa Rica",
    "HR": "Croatia",
    "CY": "Cyprus",
    "CZ": "Czechia",
    "DK": "Denmark",
    "DO": "Dominican Republic",
    "EC": "Ecuador",
    "EG": "Egypt",
    "SV": "El Salvador",
    "EE": "Estonia",
    "FI": "Finland",
    "FR": "France",
    "GE": "Georgia",
    "DE": "Germany",
    "GH": "Ghana",
    "GR": "Greece",
    "GL": "Greenland",
    "GU": "Guam",
    "GT": "Guatemala",
    "HN": "Honduras",
    "HK": "Hong Kong",
    "HU": "Hungary",
    "IS": "Iceland",
    "IN": "India",
    "ID": "Indonesia",
    "IE": "Ireland",
    "IM": "Isle of Man",
    "IL": "Israel",
    "IT": "Italy",
    "JM": "Jamaica",
    "JP": "Japan",
    "JE": "Jersey",
    "KZ": "Kazakhstan",
    "KE": "Kenya",
    "KR": "South Korea",
    "LA": "Laos",
    "LV": "Latvia",
    "LB": "Lebanon",
    "LI": "Liechtenstein",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "MY": "Malaysia",
    "MT": "Malta",
    "MX": "Mexico",
    "MD": "Moldova",
    "MC": "Monaco",
    "MN": "Mongolia",
    "ME": "Montenegro",
    "MA": "Morocco",
    "MM": "Myanmar",
    "NP": "Nepal",
    "NL": "Netherlands",
    "NZ": "New Zealand",
    "NG": "Nigeria",
    "MK": "North Macedonia",
    "NO": "Norway",
    "PK": "Pakistan",
    "PA": "Panama",
    "PG": "Papua New Guinea",
    "PY": "Paraguay",
    "PE": "Peru",
    "PH": "Philippines",
    "PL": "Poland",
    "PT": "Portugal",
    "PR": "Puerto Rico",
    "RO": "Romania",
    "RS": "Serbia",
    "SG": "Singapore",
    "SK": "Slovakia",
    "SI": "Slovenia",
    "ZA": "South Africa",
    "ES": "Spain",
    "LK": "Sri Lanka",
    "SE": "Sweden",
    "CH": "Switzerland",
    "TW": "Taiwan",
    "TH": "Thailand",
    "TT": "Trinidad and Tobago",
    "TR": "Turkey",
    "UA": "Ukraine",
    "AE": "United Arab Emirates",
    "GB": "United Kingdom",
    "US": "United States",
    "UY": "Uruguay",
    "UZ": "Uzbekistan",
    "VE": "Venezuela",
    "VN": "Vietnam",
}

NORDVPN_COUNTRIES: frozenset[str] = frozenset(COUNTRY_NAMES.keys())

DEFAULT_PRIORITY_COUNTRIES: tuple[str, ...] = (
    "US",
    "GB",
    "CA",
    "AU",
    "JP",
    "DE",
    "FR",
    "NL",
    "SG",
    "PH",
    "KR",
    "ES",
    "IT",
    "SE",
    "CH",
    "BR",
    "MX",
    "IN",
)


def filter_and_sort_countries(
    codes: Iterable[str],
    priority_countries: tuple[str, ...] = DEFAULT_PRIORITY_COUNTRIES,
    nordvpn_only: bool = True,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Filter country codes (optionally to NordVPN countries) and split into (priority, other_sorted)."""
    normalized = {code.strip().upper() for code in codes if code and code.strip()}
    if nordvpn_only:
        normalized &= NORDVPN_COUNTRIES

    priority_set = set(priority_countries)
    priority_matches = tuple(c for c in priority_countries if c in normalized)
    other_matches = tuple(sorted(normalized - priority_set))
    return priority_matches, other_matches


ENGLISH_CATALOG_COUNTRIES: frozenset[str] = frozenset({
    "US", "GB", "CA", "AU", "NZ", "IE", "SG", "PH", "IN", "ZA",
    "HK", "MY", "NL", "SE", "NO", "DK", "FI", "IS", "MT", "CY",
    "PR", "JM", "BS", "BZ", "TT",
})

DUB_RISK_COUNTRIES: frozenset[str] = frozenset({
    "FR", "DE", "IT", "ES", "JP", "KR", "BR", "MX", "AT", "CH",
    "BE", "PL", "TR", "AR", "CL", "CO", "PE", "VE", "EC", "UY",
    "PY", "BO", "CR", "PA", "DO", "GT", "HN", "SV", "TW", "TH",
    "VN", "ID",
})

_MACRO_REGION_MAP: dict[str, str] = {
    # SEA
    "PH": "SEA", "SG": "SEA", "MY": "SEA", "TH": "SEA", "VN": "SEA", "ID": "SEA",
    "BN": "SEA", "KH": "SEA", "LA": "SEA", "MM": "SEA",
    # East Asia
    "JP": "EAST_ASIA", "KR": "EAST_ASIA", "HK": "EAST_ASIA", "TW": "EAST_ASIA", "MN": "EAST_ASIA",
    # Oceania
    "AU": "OCEANIA", "NZ": "OCEANIA", "PG": "OCEANIA", "GU": "OCEANIA",
    # South Asia
    "IN": "SOUTH_ASIA", "PK": "SOUTH_ASIA", "BD": "SOUTH_ASIA", "LK": "SOUTH_ASIA", "NP": "SOUTH_ASIA", "BT": "SOUTH_ASIA",
    # North America
    "US": "NORTH_AMERICA", "CA": "NORTH_AMERICA", "MX": "NORTH_AMERICA", "PR": "NORTH_AMERICA",
    "JM": "NORTH_AMERICA", "BS": "NORTH_AMERICA", "BZ": "NORTH_AMERICA", "TT": "NORTH_AMERICA",
    "CR": "NORTH_AMERICA", "PA": "NORTH_AMERICA", "DO": "NORTH_AMERICA", "GT": "NORTH_AMERICA",
    "HN": "NORTH_AMERICA", "SV": "NORTH_AMERICA",
    # West Europe
    "GB": "WEST_EUROPE", "IE": "WEST_EUROPE", "FR": "WEST_EUROPE", "DE": "WEST_EUROPE",
    "NL": "WEST_EUROPE", "BE": "WEST_EUROPE", "LU": "WEST_EUROPE", "CH": "WEST_EUROPE",
    "AT": "WEST_EUROPE", "ES": "WEST_EUROPE", "PT": "WEST_EUROPE", "IT": "WEST_EUROPE",
    "AD": "WEST_EUROPE", "MC": "WEST_EUROPE", "LI": "WEST_EUROPE", "IM": "WEST_EUROPE",
    "JE": "WEST_EUROPE", "MT": "WEST_EUROPE", "CY": "WEST_EUROPE",
    # North Europe
    "SE": "NORTH_EUROPE", "NO": "NORTH_EUROPE", "DK": "NORTH_EUROPE", "FI": "NORTH_EUROPE",
    "IS": "NORTH_EUROPE", "EE": "NORTH_EUROPE", "LV": "NORTH_EUROPE", "LT": "NORTH_EUROPE", "GL": "NORTH_EUROPE",
    # East Europe
    "PL": "EAST_EUROPE", "CZ": "EAST_EUROPE", "SK": "EAST_EUROPE", "HU": "EAST_EUROPE",
    "RO": "EAST_EUROPE", "BG": "EAST_EUROPE", "HR": "EAST_EUROPE", "SI": "EAST_EUROPE",
    "RS": "EAST_EUROPE", "BA": "EAST_EUROPE", "ME": "EAST_EUROPE", "MK": "EAST_EUROPE",
    "AL": "EAST_EUROPE", "GR": "EAST_EUROPE", "UA": "EAST_EUROPE", "MD": "EAST_EUROPE",
    # Middle East & Africa
    "AE": "MEA", "IL": "MEA", "TR": "MEA", "EG": "MEA", "ZA": "MEA", "KE": "MEA",
    "NG": "MEA", "GH": "MEA", "MA": "MEA", "DZ": "MEA", "LB": "MEA", "GE": "MEA",
    "AM": "MEA", "AZ": "MEA", "KZ": "MEA", "UZ": "MEA",
    # LatAm
    "BR": "LATAM", "AR": "LATAM", "CL": "LATAM", "CO": "LATAM", "PE": "LATAM",
    "VE": "LATAM", "EC": "LATAM", "UY": "LATAM", "PY": "LATAM", "BO": "LATAM",
}

_ADJACENT_REGIONS: dict[str, frozenset[str]] = {
    "SEA": frozenset({"EAST_ASIA", "OCEANIA", "SOUTH_ASIA"}),
    "EAST_ASIA": frozenset({"SEA", "OCEANIA", "SOUTH_ASIA"}),
    "OCEANIA": frozenset({"SEA", "EAST_ASIA"}),
    "SOUTH_ASIA": frozenset({"SEA", "EAST_ASIA", "MEA"}),
    "NORTH_AMERICA": frozenset({"WEST_EUROPE", "LATAM"}),
    "WEST_EUROPE": frozenset({"NORTH_EUROPE", "EAST_EUROPE", "NORTH_AMERICA", "MEA"}),
    "NORTH_EUROPE": frozenset({"WEST_EUROPE", "EAST_EUROPE"}),
    "EAST_EUROPE": frozenset({"WEST_EUROPE", "NORTH_EUROPE", "MEA"}),
    "MEA": frozenset({"WEST_EUROPE", "EAST_EUROPE", "SOUTH_ASIA"}),
    "LATAM": frozenset({"NORTH_AMERICA"}),
}


def is_dub_risk_country(code: str) -> bool:
    """Return True if the country is known for dubbing-heavy localized catalogs."""
    return code.strip().upper() in DUB_RISK_COUNTRIES


def _proximity_tier(code: str, home_region: str) -> int:
    c = code.strip().upper()
    h = home_region.strip().upper()
    if c == h:
        return 0
    c_macro = _MACRO_REGION_MAP.get(c)
    h_macro = _MACRO_REGION_MAP.get(h)
    if not c_macro or not h_macro:
        return 3
    if c_macro == h_macro:
        return 1
    if c_macro in _ADJACENT_REGIONS.get(h_macro, frozenset()):
        return 2
    return 3


def rank_countries_for_english_stability(
    codes: Iterable[str],
    priority_countries: tuple[str, ...] = DEFAULT_PRIORITY_COUNTRIES,
    nordvpn_only: bool = True,
    home_region: str = "GB",
    english_only: bool = False,
    language_signals: dict[str, tuple[bool | None, bool | None]] | None = None,
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Rank NordVPN countries balancing English availability and home-region proximity.

    language_signals maps ISO-2 country code -> (has_english_audio, has_english_subtitles).
    """
    normalized = {code.strip().upper() for code in codes if code and code.strip()}
    if nordvpn_only:
        normalized &= NORDVPN_COUNTRIES

    signals = {k.strip().upper(): v for k, v in (language_signals or {}).items()}
    priority_index = {c: idx for idx, c in enumerate(priority_countries)}
    priority_set = set(priority_countries)

    def _classify_english_tier(code: str) -> int:
        sig = signals.get(code)
        if sig is not None:
            has_audio, has_subs = sig
            if has_audio is True or has_subs is True:
                return 0  # Confirmed English
            if has_audio is False and has_subs is False:
                return 4  # Confirmed no English
        if code in ENGLISH_CATALOG_COUNTRIES:
            return 1
        if code in DUB_RISK_COUNTRIES:
            return 3
        return 2  # Neutral / unknown

    kept: list[str] = []
    for code in normalized:
        eng_tier = _classify_english_tier(code)
        if english_only and eng_tier >= 3:
            continue
        kept.append(code)

    def _sort_key(code: str) -> tuple[int, int, int, str]:
        eng_tier = _classify_english_tier(code)
        prox_tier = _proximity_tier(code, home_region)
        prio_idx = priority_index.get(code, len(priority_countries))
        return (eng_tier, prox_tier, prio_idx, code)

    kept.sort(key=_sort_key)
    priority_matches = tuple(c for c in kept if c in priority_set)
    other_matches = tuple(c for c in kept if c not in priority_set)
    return priority_matches, other_matches
