# Contributing to `movie-bot`

Thank you for helping improve `movie-bot`!

## Development Setup

1. Fork the repository and create a feature branch from `main`.
2. Create a virtual environment and install in editable mode:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e .
   ```
3. Run the full test suite (including privacy hygiene checks) before opening a pull request:
   ```bash
   python3 -m unittest discover -s tests -v
   ```

## Guidelines

- **Privacy & Secret Hygiene:** Never commit `.env` files, TMDB tokens, NordVPN SOCKS5 credentials, personal paths, or local SQLite databases.
- **Keep Mock Mode Working:** New CLI commands should support `MOVIEBOT_TRANSPORT=mock` and include unit tests under `tests/`.
- **Keep Pull Requests Focused:** Describe the problem, user impact, and how you tested your change.
