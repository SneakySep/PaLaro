"""Replay completed slates and print a parlay calibration report.

Examples (from ``backend/``)::

    python -m scripts.backtest_parlay
    python -m scripts.backtest_parlay --start 2026-10-01 --end 2026-11-16
    python -m scripts.backtest_parlay --book-lines --min-edge 0.03
    python -m scripts.backtest_parlay --output ml/reports/parlay_backtest.json
"""

from __future__ import annotations

import argparse
import json
from datetime import date
from pathlib import Path

from app.db.session import SessionLocal
from data_pipeline.backtest.parlay import (
    BacktestConfig,
    render_markdown,
    run_backtest,
)


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Replay completed slates and measure parlay calibration."
    )
    parser.add_argument("--start", type=_parse_date, default=None)
    parser.add_argument("--end", type=_parse_date, default=None)
    parser.add_argument(
        "--season",
        type=int,
        default=None,
        help="NBA season start year. Defaults to the current season.",
    )
    parser.add_argument(
        "--legs",
        type=int,
        nargs="+",
        default=[2, 3, 4, 5, 6],
        help="Leg counts to sample (default: 2 3 4 5 6).",
    )
    parser.add_argument(
        "--samples-per-bucket",
        type=int,
        default=12,
        help="Samples per date, composition, and leg count (default: 12).",
    )
    parser.add_argument(
        "--draws",
        type=int,
        default=5_000,
        help="Monte Carlo draws per slate (default: 5000).",
    )
    parser.add_argument("--seed", type=int, default=17)
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write the full JSON report to this path.",
    )
    parser.add_argument(
        "--book-lines",
        action="store_true",
        help=(
            "Replay against stored sportsbook lines instead of model half-points, "
            "restrict legs to priced player-markets, and report flat-stake ROI."
        ),
    )
    parser.add_argument(
        "--min-edge",
        type=float,
        default=0.02,
        help=(
            "Minimum model-minus-implied probability for a parlay to count as a "
            "value bet (default: 0.02)."
        ),
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print JSON instead of the markdown summary.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if any(count < 2 for count in args.legs):
        raise SystemExit("--legs values must be at least 2")
    if args.samples_per_bucket < 1:
        raise SystemExit("--samples-per-bucket must be positive")
    if args.draws < 500:
        raise SystemExit("--draws must be at least 500")
    if not 0.0 <= args.min_edge < 1.0:
        raise SystemExit("--min-edge must be between 0.0 and 1.0")

    config = BacktestConfig(
        start=args.start,
        end=args.end,
        season=args.season,
        leg_counts=tuple(args.legs),
        samples_per_bucket=args.samples_per_bucket,
        draws=args.draws,
        seed=args.seed,
        use_book_lines=args.book_lines,
        min_edge=args.min_edge,
    )
    with SessionLocal() as session:
        report = run_backtest(session, config)

    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8"
        )
    if args.json:
        print(json.dumps(report.to_dict(), indent=2))
    else:
        print(render_markdown(report))
        if args.output is not None:
            print(f"\nJSON report: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
