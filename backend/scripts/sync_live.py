"""Run the incremental live sync once or as a standalone worker.

Usage (from ``backend/``)::

    .\\.venv\\Scripts\\python.exe -m scripts.sync_live --once
    .\\.venv\\Scripts\\python.exe -m scripts.sync_live --once --reconcile-season
    .\\.venv\\Scripts\\python.exe -m scripts.sync_live --watch --interval 600
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, datetime

from app.core.config import settings
from app.db.session import SessionLocal
from data_pipeline.ingest.providers import NBA_APIProvider
from data_pipeline.jobs.live_sync import (
    DEFAULT_BOX_BATCH,
    DEFAULT_HORIZON_DAYS,
    DEFAULT_LOOKBACK_DAYS,
    LiveSyncReport,
    sync_live,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Incrementally sync recent NBA results and missing box scores"
    )
    parser.add_argument(
        "--once",
        action="store_true",
        help="Run one pass and exit (default unless --watch is set)",
    )
    parser.add_argument(
        "--watch",
        action="store_true",
        help="Keep running, syncing every --interval seconds",
    )
    parser.add_argument(
        "--interval",
        type=int,
        default=settings.live_sync_interval_seconds,
        help="Seconds between passes in --watch mode (default: 600)",
    )
    parser.add_argument(
        "--today",
        default=None,
        help="Override the NBA game date (ISO YYYY-MM-DD); useful for repairs",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=DEFAULT_LOOKBACK_DAYS,
        help="Days before today to refresh (default: 2)",
    )
    parser.add_argument(
        "--horizon-days",
        type=int,
        default=DEFAULT_HORIZON_DAYS,
        help="Days after today to keep scheduled (default: 8)",
    )
    parser.add_argument(
        "--box-batch",
        type=int,
        default=DEFAULT_BOX_BATCH,
        help="Maximum missing box scores to fetch in one pass (default: 40)",
    )
    parser.add_argument(
        "--reconcile-season",
        action="store_true",
        help="Read the current season's league game log on the first pass",
    )
    return parser


def run_pass(args: argparse.Namespace, *, reconcile: bool) -> LiveSyncReport:
    session = SessionLocal()
    try:
        provider = NBA_APIProvider()
        report = sync_live(
            session,
            provider,
            today=date.fromisoformat(args.today) if args.today else None,
            lookback_days=args.lookback_days,
            horizon_days=args.horizon_days,
            box_batch=args.box_batch,
            reconcile_season=reconcile,
        )
        return report
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def _print_report(report: LiveSyncReport) -> None:
    print(f"[{datetime.now().isoformat(timespec='seconds')}] {report.summary()}")
    for error in report.errors:
        print(f"  error: {error}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.watch and args.once:
        print("error: use either --once or --watch, not both", file=sys.stderr)
        return 2

    if not args.watch:
        try:
            report = run_pass(args, reconcile=args.reconcile_season)
        except Exception as exc:
            print(f"live sync failed: {exc.__class__.__name__}: {exc}", file=sys.stderr)
            return 1
        _print_report(report)
        return 1 if report.errors else 0

    reconcile_every = max(1, settings.live_sync_reconcile_hours) * 3600
    last_reconcile: float | None = None
    print(
        f"live sync worker started; interval={args.interval}s "
        f"lookback={args.lookback_days}d horizon={args.horizon_days}d",
        flush=True,
    )
    try:
        while True:
            started = time.monotonic()
            reconcile = (
                last_reconcile is None
                or started - last_reconcile >= reconcile_every
            )
            try:
                report = run_pass(args, reconcile=reconcile)
            except Exception as exc:
                print(
                    f"live sync failed: {exc.__class__.__name__}: {exc}",
                    file=sys.stderr,
                    flush=True,
                )
            else:
                if reconcile:
                    last_reconcile = started
                _print_report(report)
            time.sleep(max(60, args.interval))
    except KeyboardInterrupt:
        print("live sync worker stopped", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
