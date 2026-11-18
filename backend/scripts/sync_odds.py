"""Import NBA player-prop lines from a sportsbook API or a CSV file.

Usage (from ``backend/``)::

    # The Odds API (requires ODDS_API_KEY in backend/.env)
    .\\.venv\\Scripts\\python.exe -m scripts.sync_odds --days 2
    .\\.venv\\Scripts\\python.exe -m scripts.sync_odds --date 2026-11-17

    # Offline/demo path: no key, no quota
    .\\.venv\\Scripts\\python.exe -m scripts.sync_odds --csv data/odds/sample.csv

Every run stores immutable snapshots: a re-import of an unchanged quote is a
no-op, while a moved line or price becomes a new row for the replay history.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Game
from data_pipeline.ingest.odds import PropOddsProvider
from data_pipeline.ingest.providers.odds_api import OddsApiError, OddsApiProvider
from data_pipeline.ingest.providers.odds_csv import CsvOddsError, CsvOddsProvider
from data_pipeline.jobs.odds_sync import OddsSyncReport, sync_prop_lines

EASTERN = ZoneInfo("America/New_York")
DEFAULT_DAYS = 3


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import sportsbook player-prop lines into the archive"
    )
    parser.add_argument(
        "--date",
        action="append",
        type=_parse_date,
        default=None,
        help="Game date to sync (repeatable). Defaults to upcoming stored games.",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS,
        help=f"Days of upcoming games to sync when --date is omitted (default: {DEFAULT_DAYS})",
    )
    parser.add_argument(
        "--csv",
        default=None,
        help="Read quotes from this CSV instead of The Odds API",
    )
    parser.add_argument(
        "--max-events",
        type=int,
        default=None,
        help="Stop the Odds API sync after this many events (quota guard)",
    )
    return parser


def _upcoming_dates(days: int) -> list[date]:
    today = datetime.now(EASTERN).date()
    with SessionLocal() as session:
        rows = (
            session.execute(
                select(Game.game_date)
                .where(
                    Game.game_date >= today,
                    Game.game_date < today + timedelta(days=days),
                )
                .distinct()
                .order_by(Game.game_date)
            )
            .scalars()
            .all()
        )
    return [row for row in rows if row is not None]


def _build_provider(args: argparse.Namespace) -> PropOddsProvider:
    if args.csv:
        return CsvOddsProvider(args.csv)
    if not settings.odds_api_key.strip():
        raise OddsApiError(
            "ODDS_API_KEY is not set; add it to backend/.env or pass --csv"
        )
    return OddsApiProvider(
        settings.odds_api_key,
        base_url=settings.odds_api_base_url,
        regions=settings.odds_api_regions,
        bookmakers=settings.odds_api_bookmakers,
        timeout=settings.odds_http_timeout_seconds,
        max_events=args.max_events,
    )


def _print_report(report: OddsSyncReport) -> None:
    print(report.summary())
    if report.unmatched_game_labels:
        print("  unmatched games:", file=sys.stderr)
        for label in report.unmatched_game_labels:
            print(f"    {label}", file=sys.stderr)
    if report.unmatched_player_names:
        print("  unmatched players:", file=sys.stderr)
        for name in report.unmatched_player_names:
            print(f"    {name}", file=sys.stderr)
    if report.quota_remaining is not None:
        print(f"  odds API credits remaining: {report.quota_remaining}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.days < 1:
        print("error: --days must be at least 1", file=sys.stderr)
        return 2

    dates = sorted(set(args.date or [])) or _upcoming_dates(args.days)
    if not dates:
        print(
            "no scheduled games found in the window; pass --date explicitly",
            file=sys.stderr,
        )
        return 1

    try:
        provider = _build_provider(args)
        with SessionLocal() as session:
            report = sync_prop_lines(session, provider, dates)
    except (OddsApiError, CsvOddsError, ValueError) as exc:
        print(f"odds sync failed: {exc}", file=sys.stderr)
        return 1
    _print_report(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
