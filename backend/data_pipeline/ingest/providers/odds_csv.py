"""Import sportsbook prop lines from a CSV file.

This is the offline path and the easiest way to seed a few lines without a
sportsbook API key. Expected header (extra columns are ignored)::

    date,home_team,away_team,player,stat,line,over_price,under_price,sportsbook

``home_team``/``away_team`` accept a full name or abbreviation matching our
teams table. ``stat`` accepts our names (``points``, ``rebounds``, ``assists``,
``fg3_made``, ``pra``) or The Odds API market keys. ``player_id`` is optional;
the sync validates it against the event's teams and falls back to name matching
when it does not agree.
"""

from __future__ import annotations

import csv
from collections.abc import Sequence
from datetime import UTC, date, datetime
from pathlib import Path

from data_pipeline.ingest.odds import (
    MARKET_STATS,
    RawPropQuote,
    is_priceable_line,
)


class CsvOddsError(ValueError):
    """The CSV is missing a required column or has an unusable value."""


_REQUIRED_COLUMNS = {
    "date",
    "home_team",
    "away_team",
    "player",
    "stat",
    "line",
    "over_price",
    "under_price",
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
        raise CsvOddsError(
            f"row {row_number}: date must be YYYY-MM-DD, got {value!r}"
        ) from exc


def _parse_float(value: str, field: str, row_number: int) -> float:
    try:
        return float(value)
    except ValueError as exc:
        raise CsvOddsError(
            f"row {row_number}: {field} must be numeric, got {value!r}"
        ) from exc


def _parse_captured_at(value: str, row_number: int, default: datetime) -> datetime:
    if not value:
        return default
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CsvOddsError(
            f"row {row_number}: captured_at must be ISO 8601, got {value!r}"
        ) from exc
    return parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)


def _normalize_stat(value: str, row_number: int) -> str:
    stat = MARKET_STATS.get(value, value)
    if stat not in MARKET_STATS.values():
        allowed = sorted(set(MARKET_STATS.values()) | set(MARKET_STATS))
        raise CsvOddsError(
            f"row {row_number}: stat must be one of {allowed}, got {value!r}"
        )
    return stat


class CsvOddsProvider:
    """Read prop quotes from a CSV file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def fetch_quotes(self, dates: Sequence[date]) -> list[RawPropQuote]:
        if not self.path.exists():
            raise CsvOddsError(f"CSV file not found: {self.path}")
        wanted = set(dates)
        quotes: list[RawPropQuote] = []
        # One timestamp per import keeps rows from the same file in a single
        # snapshot; otherwise each row would look like a separate line move.
        default_captured_at = datetime.now(UTC)
        with self.path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            headers = {(field or "").strip().lower() for field in reader.fieldnames or []}
            missing = _REQUIRED_COLUMNS - headers
            if missing:
                raise CsvOddsError(
                    "CSV is missing columns: " + ", ".join(sorted(missing))
                )

            for row_number, raw in enumerate(reader, start=2):
                row = _lower_header(raw)
                if not any(row.values()):
                    continue
                game_date = _parse_date(row["date"], row_number)
                if wanted and game_date not in wanted:
                    continue
                stat = _normalize_stat(row["stat"], row_number)
                line = _parse_float(row["line"], "line", row_number)
                over = _parse_float(row["over_price"], "over_price", row_number)
                under = _parse_float(row["under_price"], "under_price", row_number)
                if not is_priceable_line(line):
                    raise CsvOddsError(
                        f"row {row_number}: line must be a positive half-point "
                        f"(e.g. 24.5), got {line!r}"
                    )
                if over <= 1.0 or under <= 1.0:
                    raise CsvOddsError(
                        f"row {row_number}: prices must be decimal odds above 1.00"
                    )
                player = row["player"]
                if not player:
                    raise CsvOddsError(f"row {row_number}: player is required")
                player_id: int | None = None
                if row.get("player_id"):
                    try:
                        player_id = int(row["player_id"])
                    except ValueError as exc:
                        raise CsvOddsError(
                            f"row {row_number}: player_id must be an integer"
                        ) from exc
                quotes.append(
                    RawPropQuote(
                        event_id=(
                            f"csv:{game_date.isoformat()}:{row['home_team']}:"
                            f"{row['away_team']}"
                        ),
                        game_date=game_date,
                        home_team=row["home_team"],
                        away_team=row["away_team"],
                        player_name=player,
                        stat=stat,
                        line=line,
                        over_price=over,
                        under_price=under,
                        sportsbook=row.get("sportsbook") or "Manual",
                        captured_at=_parse_captured_at(
                            row.get("captured_at", ""),
                            row_number,
                            default_captured_at,
                        ),
                        nba_player_id=player_id,
                    )
                )
        return quotes


__all__ = ["CsvOddsError", "CsvOddsProvider"]
