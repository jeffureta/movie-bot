from __future__ import annotations

from typing import Any

from moviebot.models import StreamingService

SERVICE_PROVIDER_IDS: dict[StreamingService, frozenset[int]] = {
    StreamingService.NETFLIX: frozenset({8, 1796}),
    StreamingService.AMAZON: frozenset({9, 119, 2100}),
    StreamingService.DISNEY: frozenset({337}),
    StreamingService.PARAMOUNT: frozenset({531, 2303}),
}

_PROVIDER_ID_TO_SERVICE: dict[int, StreamingService] = {
    provider_id: service
    for service, provider_ids in SERVICE_PROVIDER_IDS.items()
    for provider_id in provider_ids
}


def extract_flatrate_availability(raw_watch_providers: dict[str, Any]) -> dict[StreamingService, set[str]]:
    """Parse TMDB /movie/{id}/watch/providers 'results' dict, reading ONLY 'flatrate'."""
    results = raw_watch_providers.get("results")
    if not isinstance(results, dict):
        return {}

    availability: dict[StreamingService, set[str]] = {}
    for country_code, country_data in results.items():
        if not isinstance(country_code, str) or not isinstance(country_data, dict):
            continue
        flatrate = country_data.get("flatrate")
        if not isinstance(flatrate, list):
            continue
        code = country_code.upper()
        for entry in flatrate:
            if not isinstance(entry, dict):
                continue
            provider_id = entry.get("provider_id")
            if isinstance(provider_id, int):
                service = _PROVIDER_ID_TO_SERVICE.get(provider_id)
                if service is not None:
                    availability.setdefault(service, set()).add(code)

    return availability
