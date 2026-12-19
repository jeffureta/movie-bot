# movie-bot

Save money on movies by having a bot search which country a movie is available to watch via flat-rate streaming across your subscribed services and NordVPN regions.

## Prerequisites

- **NordVPN**
- **OpenMausBot**
- **A subscription to a streaming platform**

## Architecture

- **CLI (`moviebot`)**: Deterministic, JSON-capable command-line interface for querying streaming availability, searching titles, computing availability diffs, and inspecting configured platforms/countries.
- **Transport Layer**: Supports **Mock Mode** (`MOVIEBOT_TRANSPORT=mock`) for offline/CI testing and **Live TMDB Mode** (`MOVIEBOT_TRANSPORT=tmdb`) using TMDB's Watch Providers API.
- **Local Cache**: SQLite-backed availability snapshot cache (`MOVIEBOT_CACHE_TTL_HOURS`, default `24`) to minimize API calls and enable diffing between snapshots.
- **OpenMausBot Integration**: Sanitized `SOUL.template.md`, `SKILL.template.md`, and `routines.template.json` templates for natural-language movie discovery.

## Installation

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Usage

### 1. Mock Mode (No API Key Required)

```bash
MOVIEBOT_TRANSPORT=mock moviebot available --json
```

### 2. Live TMDB Mode

1. Copy `.env.example` to `.env`:
   ```bash
   cp .env.example .env
   ```
2. Set `TMDB_ACCESS_TOKEN` (TMDB v4 Read Access Token) or `TMDB_API_KEY` in `.env`.
3. Run a query:
   ```bash
   moviebot available --json
   ```

## CLI Reference

All commands support `--json` for machine-readable output.

- `moviebot available [--days N] [--service NAME] [--country CODE] [--json]`
  List newly released movies currently available on your subscribed flatrate streaming services across configured priority/NordVPN regions.
- `moviebot search <query> [--json]`
  Search for a specific movie title and display its flatrate streaming availability by service and country.
- `moviebot diff [--json]`
  Compare the latest availability snapshot against the previous snapshot to highlight newly added titles.
- `moviebot status [--json]`
  Show current transport mode, cache TTL, candidate limits, and database status.
- `moviebot platforms [--json]`
  List configured `SubscribedService` providers.
- `moviebot countries [--json]`
  List configured `PriorityRegion` and `NordVPNRegion` country codes.

## OpenMausBot Integration

Templates for integrating `movie-bot` with OpenMausBot live under `docs/openmausbot/`:

- `docs/openmausbot/SOUL.template.md` — Persona, call budget (`<= 5` calls), `AUTH_REQUIRED` handoff, and grouped-by-movie Markdown formatting with NordVPN country hints.
- `docs/openmausbot/SKILL.template.md` — Intent-to-CLI playbook mapping natural-language requests to `moviebot ... --json` commands.
- `docs/openmausbot/routines.template.json` — Optional weekly Friday "New on Streaming" digest routine.

Replace `{{WORKSPACE_DIR}}` with your local workspace path when deploying templates.

## Privacy & Safety Guarantees

- **No hardcoded secrets or PII**: Credentials are loaded exclusively from environment variables or `.env` (gitignored).
- **Local-only state**: Cache databases (`*.db`, `*.sqlite*`) and `data/config.json` are excluded from version control.
- **Automated hygiene checks**: `tests/test_privacy_hygiene.py` scans the repository for personal paths, email addresses, API tokens, and untracked secret/database artifacts.

## Testing

Run the full test suite:

```bash
python3 -m unittest discover -s tests -v
```

Run only the privacy hygiene suite:

```bash
python3 -m unittest tests.test_privacy_hygiene -v
```

## Regional Verification (`verify` & `--verify`)

Verify whether a movie is actually available in specific NordVPN countries:

```bash
moviebot verify "Inception" --platform netflix --country US,GB,JP
moviebot search "Inception" --verify --json
moviebot available --verify --limit 5
```

### Verification Environment Variables

- `NORDVPN_SOCKS_USER` / `NORDVPN_SOCKS_PASS`: Optional NordVPN SOCKS5 proxy credentials for live regional verification.
- `MOVIEBOT_VERIFY_TTL_HOURS`: Cache TTL for verification records (default: `12`).
- `MOVIEBOT_VERIFY_MAX_COUNTRIES`: Maximum countries to verify per `(movie, platform)` when `--country` is not specified (default: `5`).

## Contributing & Security

- Contributions are welcome—see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.
- To report a security issue privately, see [SECURITY.md](SECURITY.md).

<!-- kat:coffee:start -->
### ☕ Buy Me a Coffee

- [Stripe](https://buy.stripe.com/fZu5kD4IrgmI6ss2Jt0Ba00)
- [PayPal](https://paypal.me/jeffureta)
<!-- kat:coffee:end -->
