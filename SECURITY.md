# Security Policy for `movie-bot`

## Reporting a Vulnerability

If you discover a security vulnerability or credential leak vector in `movie-bot`, please report it privately instead of opening a public issue:

- Use **GitHub Security Advisories** ("Report a vulnerability" under the repository's **Security** tab), or contact the repository maintainer directly.
- Include reproduction steps, affected modules, and any suggested mitigation.

## Credential & Data Hygiene

- Store `TMDB_ACCESS_TOKEN`, `TMDB_API_KEY`, `NORDVPN_SOCKS_USER`, and `NORDVPN_SOCKS_PASS` exclusively in environment variables or your local `.env` (gitignored).
- Run `python3 -m unittest tests.test_privacy_hygiene -v` to verify no secrets, personal paths, or local database files are tracked.
