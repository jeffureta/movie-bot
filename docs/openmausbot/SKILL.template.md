# Movie Bot — SKILL Playbook

Maps natural-language user intents to deterministic `moviebot` CLI commands in `{{WORKSPACE_DIR}}`.

## Intent-to-CLI Mapping

| User Intent | CLI Command |
| :--- | :--- |
| *"Which new movies are available now on streaming"* | `moviebot available --json` |
| *"Where can I watch `<title>`?"* | `moviebot search "<title>" --json` |
| *"Verify where `<title>` is actually streaming"* | `moviebot verify "<title>" --json` |
| *"Search `<title>` and verify regional availability"* | `moviebot search "<title>" --verify --json` |
| *"What's newly added on Netflix?"* | `moviebot available --service Netflix --json` (or `moviebot diff --json`) |
| *"What changed since last check?"* | `moviebot diff --json` |
| *"Which streaming services are configured?"* | `moviebot platforms --json` |
| *"Which NordVPN countries are checked?"* | `moviebot countries --json` |
| *"Is movie-bot healthy / using mock or live?"* | `moviebot status --json` |

## Execution Notes

- Always pass `--json` when invoking `moviebot` from an agent turn.
- Stay within the `<= 5` call budget defined in `SOUL.template.md`.
- If the CLI returns an authentication error, surface `AUTH_REQUIRED` immediately.
