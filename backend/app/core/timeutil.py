"""Shared clock helpers for NBA slate dates.

The database stores ``game_date`` values as the league's calendar date (US
Eastern). The API containers run in UTC, so ``date.today()`` can already be
tomorrow while the previous night's west-coast games are still finishing.
Every slate-boundary computation should go through :func:`eastern_today`.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

EASTERN = ZoneInfo("America/New_York")


def eastern_today(now: datetime | None = None) -> date:
    """Return the current (or supplied instant's) date in US Eastern time.

    Naive datetimes are treated as UTC, matching how the API stores timestamps.
    """
    if now is None:
        return datetime.now(EASTERN).date()
    if now.tzinfo is None:
        now = now.replace(tzinfo=UTC)
    return now.astimezone(EASTERN).date()
