# Ubiquitous Language

Canonical domain dictionary for `movie-bot`.

## Core Terms

- **`SubscribedService`**: A streaming platform to which the user holds an active subscription (e.g., Netflix, Disney+, Amazon Prime Video, Apple TV+, Max). Only providers matching configured `SubscribedService` entries are included in availability results.
- **`FlatrateAvailability`**: Subscription-included ("flatrate") streaming availability for a movie on a `SubscribedService` in a specific country. Excludes transactional rental (`rent`) and purchase (`buy`) offers.
- **`NordVPNRegion`**: An ISO 3166-1 alpha-2 country code reachable via NordVPN (e.g., `US`, `GB`, `CA`, `AU`, `JP`, `DE`, `FR`, `NL`, `SG`, `PH`) where a user can connect to access regional streaming catalogs.
- **`PriorityRegion`**: An ordered subset of `NordVPNRegion` codes configured via `MOVIEBOT_PRIORITY_COUNTRIES` that are queried and surfaced first when checking availability.
- **`AvailabilitySnapshot`**: A point-in-time record of `FlatrateAvailability` results for candidate movies across `PriorityRegion`s, persisted in the local SQLite cache with a TTL (`MOVIEBOT_CACHE_TTL_HOURS`).
- **`AvailabilityDiff`**: The delta between two `AvailabilitySnapshot` records, identifying movies or `(movie, service, country)` tuples newly added since the previous snapshot.

- **VerificationStatus**: Outcome of regional playback/catalog verification (`verified`, `unavailable`, `inconclusive`).
- **VerificationSource**: Backend used to verify regional availability (`nordvpn_socks5`, `justwatch_graphql`, `mock`).
- **AvailabilityVerification**: Cached per-`(movie, service, country)` verification record (`CountryVerification` / `VerificationReport`) with status, source, timestamp, and detail.
- **`HomeRegion`**: Configurable ISO 3166-1 alpha-2 country code (`MOVIEBOT_HOME_REGION`, default `PH`) used as the anchor for geographic proximity / connection-stability tie-breaking when ranking `NordVPNRegion` candidates.
- **`EnglishCatalogRegion`**: A `NordVPNRegion` whose streaming catalogs reliably include English audio or subtitles (ranked ahead of neutral and dub-risk regions by default).
- **`DubRiskRegion`**: A `NordVPNRegion` known for dubbing-heavy localized licenses that may omit English audio/subtitles (tagged `[dub-risk]` and demoted to the bottom unless verified with English, or excluded with `--english-only`).
