"""Import team moneyline / spread / total lines from a CSV file.

This is the fallback for books that are not covered by The Odds API, including
local operators. Expected header (extra columns are ignored)::

    date,home_team,away_team,market,side,line,price,sportsbook,captured_at

``market`` accepts ``moneyline``/``h2h``, ``spread``/``spreads``, or
``total``/``totals``. ``side`` is ``home``/``away`` for moneyline and spread,
and ``over``/``under`` for totals. ``line`` is optional for moneyline and must
be a half-point for spread/total.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from data_pipeline.ingest.odds import RawTeamQuote, is_half_point


class TeamCsvOddsError(ValueError):
    """The team-market CSV is missing a column or has an unusable value."""


_REQUIRED_COLUMNS = {
    "date",
    "home_team",
    "away_team",
    "market",
    "side",
    "price",
}
_MARKETS = {
    "moneyline": "moneyline",
    "h2h": "moneyline",
    "spread": "spread",
    "spreads": "spread",
    "total": "total",
    "totals": "total",
}


def _lower_header(row: dict[str, str]) -> dict[str, str]:
    return {
        (key or "").strip().lower(): (value or "").strip()
        for key, value in row.items()
    }


def _parse_date(value: str, row_number: int) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise TeamCsvOddsError(
            f"row {row_number}: date must be YYYY-MM-DD, got {value!r}"
        ) from exc


def _parse_float(value: str, field: str, row_number: int) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise TeamCsvOddsError(
            f"row {row_number}: {field} must be numeric, got {value!r}"
        ) from exc


def _parse_captured_at(value: str, row_number: int, default: datetime) -> datetime:
    if not value:
        return default
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise TeamCsvOddsError(
            f"row {row_number}: captured_at must be ISO 8601, got {value!r}"
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


class TeamCsvOddsProvider:
    """Read team-market quotes from a CSV file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def fetch_team_quotes(
        self,
        dates: Sequence[date],
        *,
        markets: str = "h2h,spreads,totals",
    ) -> list[RawTeamQuote]:
        if not self.path.exists():
            raise TeamCsvOddsError(f"CSV file not found: {self.path}")
        wanted_dates = set(dates)
        wanted_markets = {
            _MARKETS.get(item.strip().lower(), item.strip().lower())
            for item in markets.split(",")
            if item.strip()
        }
        quotes: list[RawTeamQuote] = []
        default_captured_at = datetime.now(UTC)
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = {
                (field or "").strip().lower() for field in reader.fieldnames or []
            }
            missing = _REQUIRED_COLUMNS - headers
            if missing:
                raise TeamCsvOddsError(
                    "CSV is missing columns: " + ", ".join(sorted(missing))
                )

            for row_number, raw in enumerate(reader, start=2):
                row = _lower_header(raw)
                if not any(row.values()):
                    continue
                game_date = _parse_date(row["date"], row_number)
                if wanted_dates and game_date not in wanted_dates:
                    continue
                market = _MARKETS.get(row["market"].lower())
                if market is None:
                    raise TeamCsvOddsError(
                        f"row {row_number}: market must be moneyline, spread, or total"
                    )
                if wanted_markets and market not in wanted_markets:
                    continue
                side = row["side"].lower()
                allowed_sides = (
                    {"over", "under"} if market == "total" else {"home", "away"}
                )
                if side not in allowed_sides:
                    raise TeamCsvOddsError(
                        f"row {row_number}: side must be one of {sorted(allowed_sides)}"
                    )
                price = _parse_float(row["price"], "price", row_number)
                if price <= 1.0:
                    raise TeamCsvOddsError(
                        f"row {row_number}: price must be decimal odds above 1.00"
                    )
                line: float | None = None
                if row.get("line"):
                    line = _parse_float(row["line"], "line", row_number)
                    if market in {"spread", "total"} and not is_half_point(line):
                        raise TeamCsvOddsError(
                            f"row {row_number}: {market} line must be a half-point"
                        )
                elif market in {"spread", "total"}:
                    raise TeamCsvOddsError(
                        f"row {row_number}: line is required for {market}"
                    )

                quotes.append(
                    RawTeamQuote(
                        event_id=(
                            f"csv:{game_date.isoformat()}:{row['home_team']}:"
                            f"{row['away_team']}"
                        ),
                        game_date=game_date,
                        home_team=row["home_team"],
                        away_team=row["away_team"],
                        market=market,
                        side=side,
                        line=line,
                        price=price,
                        sportsbook=row.get("sportsbook") or "Manual",
                        captured_at=_parse_captured_at(
                            row.get("captured_at", ""),
                            row_number,
                            default_captured_at,
                        ),
                    )
                )
        return quotes


__all__ = ["TeamCsvOddsError", "TeamCsvOddsProvider"]
