"""Read the newest team-market quote per sportsbook from the archive."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import TeamMarketLine


@dataclass(frozen=True)
class TeamBookQuote:
    sportsbook: str
    line: float | None
    price: float
    captured_at: datetime


def _timestamp(value: datetime) -> float:
    try:
        return value.timestamp()
    except (OSError, OverflowError, ValueError):
        return 0.0


_BOOK_ALIASES = {
    "onexbet": "1xbet",
}


def _book_order() -> list[str]:
    order: list[str] = []
    for item in settings.odds_team_bookmakers.split(","):
        key = item.strip().casefold()
        if key:
            order.append(_BOOK_ALIASES.get(key, key))
    return order


def load_team_quotes(
    session: Session,
    game_id: int,
    targets: dict[tuple[str, str], float | None],
) -> dict[tuple[str, str], list[TeamBookQuote]]:
    """Return the freshest quote per book for each market/side.

    When a book posts several alternate lines in one update, the line closest
    to the model projection is chosen. Moneyline has no target line, so the
    best price wins.
    """
    rows = session.execute(
        select(TeamMarketLine)
        .where(TeamMarketLine.game_id == int(game_id))
        .order_by(
            TeamMarketLine.captured_at.desc(),
            TeamMarketLine.id.desc(),
        )
    ).scalars().all()
    if not rows:
        return {}

    grouped: dict[
        tuple[str, str, str], list[TeamMarketLine]
    ] = {}
    for row in rows:
        grouped.setdefault(
            (row.sportsbook, row.market, row.side), []
        ).append(row)

    order = _book_order()
    rank = {key: index for index, key in enumerate(order)}
    output: dict[tuple[str, str], list[TeamBookQuote]] = {}
    for (sportsbook, market, side), options in grouped.items():
        newest = max(
            options,
            key=lambda row: (_timestamp(row.captured_at), int(row.id or 0)),
        )
        newest_time = _timestamp(newest.captured_at)
        fresh = [
            row
            for row in options
            if abs(_timestamp(row.captured_at) - newest_time) <= 1.0
        ]
        target = targets.get((market, side))
        if target is None:
            chosen = max(
                fresh,
                key=lambda row: (float(row.price), float(row.line or 0.0)),
            )
        else:
            chosen = min(
                fresh,
                key=lambda row: (
                    abs(float(row.line if row.line is not None else 0.0) - target),
                    -float(row.price),
                ),
            )
        output.setdefault((market, side), []).append(
            TeamBookQuote(
                sportsbook=sportsbook,
                line=float(chosen.line) if chosen.line is not None else None,
                price=float(chosen.price),
                captured_at=chosen.captured_at,
            )
        )

    for quotes in output.values():
        quotes.sort(
            key=lambda quote: (
                rank.get(quote.sportsbook.casefold(), len(rank)),
                quote.sportsbook.casefold(),
            )
        )
    return output


__all__ = ["TeamBookQuote", "load_team_quotes"]
