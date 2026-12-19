from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from moviebot.config import MovieBotConfig, load_config
from moviebot.models import (
    AvailabilityDiff,
    CacheStatus,
    InvalidArgumentError,
    MovieAvailability,
    MovieBotError,
    PlatformAvailability,
    StreamingService,
    VerificationReport,
    VerificationStatus,
)
from moviebot.nordvpn import COUNTRY_NAMES, DEFAULT_PRIORITY_COUNTRIES, is_dub_risk_country
from moviebot.service import MovieService
from moviebot.store import MovieStore
from moviebot.transport import MockMovieTransport, MovieTransport, TMDBTransport
from moviebot.verify.verifier import build_verifier


def _build_common_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", dest="json_output", help="Emit JSON output")
    common.add_argument("--transport", choices=("tmdb", "mock"), default=None, help="Transport backend")
    common.add_argument("--db", dest="db_path", default=None, help="SQLite database path")
    return common


def build_parser() -> argparse.ArgumentParser:
    common = _build_common_parser()
    parser = argparse.ArgumentParser(
        prog="moviebot",
        description="Discover movies available on subscribed streaming services across NordVPN countries.",
        parents=[common],
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    avail = subparsers.add_parser("available", parents=[common], help="List available movies")
    avail.add_argument("--year", type=int, default=None)
    avail.add_argument("--platform", action="append", dest="platforms", default=None)
    avail.add_argument("--country", type=str, default=None)
    avail.add_argument("--genre", type=str, default=None)
    avail.add_argument("--min-rating", type=float, default=None)
    avail.add_argument("--min-votes", type=int, default=None)
    avail.add_argument("--limit", type=int, default=None)
    avail.add_argument("--refresh", action="store_true")
    avail.add_argument("--no-snapshot", action="store_true")
    avail.add_argument("--verify", action="store_true")
    avail.add_argument("--english-only", action="store_true", help="Exclude dub-risk and confirmed no-English regions")
    avail.add_argument("--home-region", type=str, default=None, help="Override home region for proximity scoring (ISO-2)")

    search = subparsers.add_parser("search", parents=[common], help="Search movie availability")
    search.add_argument("query", type=str)
    search.add_argument("--year", type=int, default=None)
    search.add_argument("--refresh", action="store_true")
    search.add_argument("--verify", action="store_true")
    search.add_argument("--english-only", action="store_true", help="Exclude dub-risk and confirmed no-English regions")
    search.add_argument("--home-region", type=str, default=None, help="Override home region for proximity scoring (ISO-2)")

    verify = subparsers.add_parser("verify", parents=[common], help="Verify regional streaming availability")
    verify.add_argument("target", type=str, help="Movie title or TMDB ID")
    verify.add_argument("--year", type=int, default=None)
    verify.add_argument("--platform", action="append", dest="platforms", default=None)
    verify.add_argument("--country", action="append", dest="countries", default=None)
    verify.add_argument("--refresh", action="store_true")

    diff = subparsers.add_parser("diff", parents=[common], help="Show availability diff")
    diff.add_argument("--year", type=int, default=None)

    subparsers.add_parser("status", parents=[common], help="Show cache and transport status")
    subparsers.add_parser("platforms", parents=[common], help="List supported streaming platforms")
    subparsers.add_parser("countries", parents=[common], help="List supported NordVPN countries")
    return parser


def _parse_platforms(raw_platforms: list[str] | None) -> list[StreamingService] | None:
    if not raw_platforms:
        return None
    parsed: list[StreamingService] = []
    for item in raw_platforms:
        for part in item.split(","):
            token = part.strip().lower()
            if not token:
                continue
            try:
                parsed.append(StreamingService(token))
            except ValueError as exc:
                valid = ", ".join(s.value for s in StreamingService)
                raise InvalidArgumentError(
                    f"Unknown platform '{token}'.",
                    hint=f"Valid platforms: {valid}.",
                ) from exc
    return parsed or None


def _parse_countries(raw_countries: list[str] | None) -> list[str] | None:
    if not raw_countries:
        return None
    parsed: list[str] = []
    for item in raw_countries:
        for part in item.split(","):
            token = part.strip().upper()
            if token:
                parsed.append(token)
    return parsed or None


def _format_platform_line(p: PlatformAvailability) -> str:
    by_country = {v.country: v for v in p.verifications}

    def _fmt(code: str) -> str:
        v = by_country.get(code)
        tags: list[str] = []
        if v is not None:
            if v.status == VerificationStatus.VERIFIED:
                tags.append("verified")
            elif v.status == VerificationStatus.INCONCLUSIVE:
                tags.append("inconclusive")
            if v.has_english_audio is False and v.has_english_subtitles is False:
                tags.append("no-en")
        if not tags or ("no-en" not in tags and (v is None or (v.has_english_audio is not True and v.has_english_subtitles is not True))):
            if is_dub_risk_country(code):
                tags.append("dub-risk")
        return f"{code} [{' '.join(tags)}]" if tags else code

    if p.priority_countries:
        shown = ", ".join(_fmt(c) for c in p.priority_countries)
        extra = len(p.other_countries)
        suffix = f" (+{extra} more)" if extra > 0 else ""
        return f"- {p.service.display_name} -> {shown}{suffix}"
    shown = ", ".join(_fmt(c) for c in p.all_countries[:5])
    extra = max(0, len(p.all_countries) - 5)
    suffix = f" (+{extra} more)" if extra > 0 else ""
    return f"- {p.service.display_name} -> {shown}{suffix}"


def _format_verification_reports_markdown(reports: list[VerificationReport]) -> str:
    if not reports:
        return "No verification results."
    blocks: list[str] = []
    for rep in reports:
        m = rep.movie
        sources = sorted({v.source.value for v in rep.verifications})
        source_label = ", ".join(sources) if sources else "unknown"
        lines = [
            f"### {m.title} ({m.release_date}) — {rep.service.display_name} [{source_label}]",
            f"- Verified: {', '.join(rep.verified_countries) if rep.verified_countries else 'None'}",
            f"- Unavailable: {', '.join(rep.unavailable_countries) if rep.unavailable_countries else 'None'}",
            f"- Inconclusive: {', '.join(rep.inconclusive_countries) if rep.inconclusive_countries else 'None'}",
        ]
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _format_movies_markdown(items: list[MovieAvailability]) -> str:
    if not items:
        return "No matching movies found."
    blocks: list[str] = []
    for item in items:
        m = item.movie
        lines = [
            f"### {m.title} ({m.release_date}) — Rating: {m.vote_average:.1f} ({m.vote_count} votes)",
        ]
        for plat in item.platforms:
            lines.append(_format_platform_line(plat))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _format_diff_markdown(diff: AvailabilityDiff) -> str:
    lines = [
        f"## Availability Diff ({diff.year})",
        f"- Current snapshot: {diff.current_snapshot_at}",
        f"- Previous snapshot: {diff.previous_snapshot_at or 'None'}",
        f"- New movies: {len(diff.new_movies)}",
        f"- Movies with added availability: {len(diff.added_availability)}",
    ]
    return "\n".join(lines)


def _format_status_markdown(status: CacheStatus) -> str:
    return "\n".join(
        [
            "## MovieBot Status",
            f"- Transport: {status.transport_mode}",
            f"- Credentials configured: {status.credentials_configured}",
            f"- NordVPN SOCKS5 configured: {status.nordvpn_socks_configured}",
            f"- Database: {status.db_path}",
            f"- Movies cached: {status.movie_count}",
            f"- Provider records: {status.provider_record_count}",
            f"- Verification records: {status.verification_record_count}",
            f"- Snapshots: {status.snapshot_count}",
            f"- Last sync: {status.last_sync_at or 'Never'}",
        ]
    )


def _build_transport(config: MovieBotConfig) -> MovieTransport:
    if config.transport_mode == "mock":
        return MockMovieTransport()
    return TMDBTransport(config)


def _emit_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, indent=2))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    use_json = bool(args.json_output)

    try:
        config = load_config()
        if args.transport is not None:
            config = replace(config, transport_mode=args.transport)
        if args.db_path is not None:
            config = replace(config, db_path=args.db_path)
        if getattr(args, "home_region", None):
            config = replace(config, home_region=str(args.home_region).strip().upper())

        if args.command == "platforms":
            data = [
                {"id": s.value, "display_name": s.display_name}
                for s in StreamingService
            ]
            if use_json:
                _emit_json({"ok": True, "data": data})
            else:
                print("\n".join(f"- {d['id']}: {d['display_name']}" for d in data))
            return 0

        if args.command == "countries":
            data = {
                "priority_countries": list(DEFAULT_PRIORITY_COUNTRIES),
                "all_countries": dict(sorted(COUNTRY_NAMES.items())),
            }
            if use_json:
                _emit_json({"ok": True, "data": data})
            else:
                print(f"Priority NordVPN countries: {', '.join(DEFAULT_PRIORITY_COUNTRIES)}")
                print(f"Total NordVPN countries: {len(COUNTRY_NAMES)}")
            return 0

        store = MovieStore(config.db_path)
        try:
            transport = _build_transport(config)
            verifier = build_verifier(config)
            service = MovieService(config, store, transport, verifier=verifier)

            if args.command == "available":
                platforms = _parse_platforms(args.platforms)
                items = service.get_available_movies(
                    year=args.year,
                    platforms=platforms,
                    country=args.country,
                    genre=args.genre,
                    min_rating=args.min_rating,
                    min_votes=args.min_votes,
                    limit=args.limit,
                    refresh=args.refresh,
                    record_snapshot=not args.no_snapshot,
                    verify=args.verify,
                    english_only=args.english_only,
                )
                if use_json:
                    _emit_json({"ok": True, "data": [i.to_dict() for i in items]})
                else:
                    print(_format_movies_markdown(items))
                return 0

            if args.command == "search":
                items = service.search_movie_availability(
                    query=args.query,
                    year=args.year,
                    refresh=args.refresh,
                    verify=args.verify,
                    english_only=args.english_only,
                )
                if use_json:
                    _emit_json({"ok": True, "data": [i.to_dict() for i in items]})
                else:
                    print(_format_movies_markdown(items))
                return 0

            if args.command == "verify":
                platforms = _parse_platforms(args.platforms)
                countries = _parse_countries(args.countries)
                reports = service.verify_movie_availability(
                    target=args.target,
                    platforms=platforms,
                    countries=countries,
                    year=args.year,
                    refresh=args.refresh,
                )
                if use_json:
                    _emit_json({"ok": True, "data": [r.to_dict() for r in reports]})
                else:
                    print(_format_verification_reports_markdown(reports))
                return 0

            if args.command == "diff":
                diff = service.get_availability_diff(year=args.year)
                if use_json:
                    _emit_json({"ok": True, "data": diff.to_dict()})
                else:
                    print(_format_diff_markdown(diff))
                return 0

            if args.command == "status":
                status = service.get_status()
                if use_json:
                    _emit_json({"ok": True, "data": status.to_dict()})
                else:
                    print(_format_status_markdown(status))
                return 0
        finally:
            store.close()

    except MovieBotError as exc:
        if use_json:
            _emit_json(
                {
                    "ok": False,
                    "error_code": exc.error_code,
                    "message": exc.message,
                    "hint": exc.hint,
                }
            )
        else:
            print(f"Error [{exc.error_code}]: {exc.message}", file=sys.stderr)
            if exc.hint:
                print(f"Hint: {exc.hint}", file=sys.stderr)
        return 1
    return 0
