"""Import NBA team moneyline, spread, and total lines.

Usage (from ``backend/``)::

    .\\.venv\\Scripts\\python.exe -m scripts.sync_market_odds --days 8

The bulk endpoint returns every upcoming NBA game in one request. Three
markets cost three credits per region unit; the default bookmaker list
(1xBet, Betway, Pinnacle) fits inside one region unit.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.models import Game
from data_pipeline.ingest.providers.odds_api import OddsApiError, OddsApiProvider
from data_pipeline.ingest.providers.team_odds_csv import (
    TeamCsvOddsError,
    TeamCsvOddsProvider,
)
from data_pipeline.jobs.odds_sync import TeamMarketSyncReport, sync_team_market_lines

EASTERN = ZoneInfo("America/New_York")


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Import NBA team moneyline, spread, and total lines"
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
        default=8,
        help="Days of upcoming games when --date is omitted (default: 8)",
    )
    parser.add_argument(
        "--bookmakers",
        default=settings.odds_team_bookmakers,
        help="Comma-separated The Odds API bookmaker keys",
    )
    parser.add_argument(
        "--regions",
        default=settings.odds_team_regions,
        help="Comma-separated regions; ignored when --bookmakers is set",
    )
    parser.add_argument(
        "--markets",
        default=settings.odds_team_markets,
        help="Comma-separated market keys (default: h2h,spreads,totals)",
    )
    parser.add_argument(
        "--min-credits",
        type=int,
        default=settings.odds_team_min_credits,
        help="Keep at least this many API credits in reserve",
    )
    parser.add_argument(
        "--csv",
        default=None,
        help="Read team-market quotes from this CSV instead of The Odds API",
    )
    parser.add_argument(
        "--report-json",
        default=None,
        help="Write the run report to this JSON file",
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
                    Game.status == "scheduled",
                )
                .distinct()
                .order_by(Game.game_date)
            )
            .scalars()
            .all()
        )
    return [row for row in rows if row is not None]


def _print_report(report: TeamMarketSyncReport) -> None:
    print(report.summary())
    if report.unmatched_game_labels:
        print("  unmatched games:", file=sys.stderr)
        for label in report.unmatched_game_labels:
            print(f"    {label}", file=sys.stderr)
    if report.quota_remaining is not None:
        print(
            "  odds API credits: "
            f"remaining={report.quota_remaining}, "
            f"used={report.quota_used}, "
            f"last request={report.quota_last_cost}"
        )


def _write_report(report: TeamMarketSyncReport, path: str) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    payload = asdict(report)
    payload["generated_at"] = datetime.now(UTC).isoformat()
    destination.write_text(
        json.dumps(payload, indent=2, sort_keys=True),
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.days < 1:
        print("error: --days must be at least 1", file=sys.stderr)
        return 2
    if args.min_credits < 0:
        print("error: --min-credits must be 0 or greater", file=sys.stderr)
        return 2
    if not args.csv and not settings.odds_api_key.strip():
        print(
            "error: ODDS_API_KEY is not set; add it to backend/.env or pass --csv",
            file=sys.stderr,
        )
        return 1

    dates = sorted(set(args.date or [])) or _upcoming_dates(args.days)
    if not dates:
        print(
            "no scheduled games found in the window; pass --date explicitly",
            file=sys.stderr,
        )
        return 1

    try:
        provider = (
            TeamCsvOddsProvider(args.csv)
            if args.csv
            else OddsApiProvider(
                settings.odds_api_key,
                base_url=settings.odds_api_base_url,
                regions=args.regions,
                bookmakers=args.bookmakers,
                timeout=settings.odds_http_timeout_seconds,
                min_credits=args.min_credits,
            )
        )
        with SessionLocal() as session:
            report = sync_team_market_lines(
                session,
                provider,
                dates,
                markets=args.markets,
            )
    except (OddsApiError, TeamCsvOddsError) as exc:
        print(f"team odds sync failed: {exc}", file=sys.stderr)
        return 1
    _print_report(report)
    if args.report_json:
        _write_report(report, args.report_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
