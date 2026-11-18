"""Shared types for sportsbook prop-line ingestion.

Both the live sportsbook API and the CSV importer emit the same
:class:`RawPropQuote`, so the matching/persistence job does not need to know
where a line came from.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date as date_type
from datetime import datetime
from typing import Protocol

from data_pipeline.features.player_schemas import PROP_STATS

#: The Odds API market key -> our stat name.
MARKET_STATS: dict[str, str] = {
    "player_points": "points",
    "player_rebounds": "rebounds",
    "player_assists": "assists",
    "player_threes": "fg3_made",
    "player_points_rebounds_assists": "pra",
}

#: Our stat name -> the market key to request.
STAT_MARKETS: dict[str, str] = {stat: key for key, stat in MARKET_STATS.items()}

NBA_MARKETS: tuple[str, ...] = tuple(MARKET_STATS)

#: Props are priced with strict over/under comparisons, so only half-point
#: lines are accepted. A whole line can push and would need a refund rule the
#: simulation does not model.
def is_priceable_line(line: float) -> bool:
    if not math.isfinite(line) or line <= 0:
        return False
    scaled = line * 2.0
    nearest = round(scaled)
    return math.isclose(scaled, nearest, abs_tol=1e-9) and nearest % 2 != 0


@dataclass(frozen=True)
class RawPropQuote:
    """One book's over/under quote for a player prop before team/player matching."""

    event_id: str
    game_date: date_type
    home_team: str
    away_team: str
    player_name: str
    stat: str
    line: float
    over_price: float
    under_price: float
    sportsbook: str
    captured_at: datetime
    nba_player_id: int | None = None


class PropOddsProvider(Protocol):
    """A source of raw prop quotes."""

    def fetch_quotes(self, dates: Sequence[date_type]) -> list[RawPropQuote]:
        """Return quotes for games on the requested dates (all when empty)."""


__all__ = [
    "MARKET_STATS",
    "NBA_MARKETS",
    "PROP_STATS",
    "STAT_MARKETS",
    "PropOddsProvider",
    "RawPropQuote",
    "is_priceable_line",
]
