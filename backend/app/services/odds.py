"""Load a coherent sportsbook board for a slate.

A parlay must be priced at one bookmaker: combining the best price on each leg
from different books produces odds no single sportsbook would offer. The loader
therefore picks one primary book (the most recently updated one, or a configured
preference) and then chooses, per player and market, the freshest quote at the
line closest to the model projection.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import PropLine

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence


@dataclass(frozen=True)
class BookQuote:
    line: float
    over_price: float
    under_price: float
    sportsbook: str
    captured_at: datetime

    def price(self, direction: str) -> float:
        return self.over_price if direction == "over" else self.under_price


@dataclass(frozen=True)
class BookBoard:
    bookmaker: str | None
    quotes: dict[tuple[int, str], BookQuote]
    captured_at: datetime | None

    def quote(self, player_id: int, stat: str, line: float) -> BookQuote | None:
        quote = self.quotes.get((int(player_id), stat))
        if quote is None:
            return None
        if abs(quote.line - float(line)) > 1e-9:
            return None
        return quote


def _book_key(value: str) -> str:
    return "".join(char for char in value.lower() if char.isalnum())


def _sort_time(value: datetime) -> float:
    # Naive values (SQLite) and aware values (Postgres) both need a comparable
    # recency key; the absolute epoch is irrelevant for tie-breaking.
    try:
        return value.timestamp()
    except (OSError, OverflowError, ValueError):
        return 0.0


def load_book_board(
    session: Session,
    game_ids: Iterable[int],
    projections: dict[tuple[int, str], float] | None = None,
    *,
    preferred_book: str | None = None,
    before: datetime | None = None,
    allowed_books: Sequence[str] | None = None,
) -> BookBoard:
    """Return one book's latest quotes, keyed by ``(player_id, stat)``."""
    ids = list({int(game_id) for game_id in game_ids})
    if not ids:
        return BookBoard(bookmaker=None, quotes={}, captured_at=None)

    stmt = select(PropLine).where(PropLine.game_id.in_(ids))
    if before is not None:
        stmt = stmt.where(PropLine.captured_at < before)
    if allowed_books:
        stmt = stmt.where(PropLine.sportsbook.in_(list(allowed_books)))
    rows = session.execute(
        stmt.order_by(PropLine.captured_at.desc(), PropLine.id.desc())
    ).scalars().all()
    if not rows:
        return BookBoard(bookmaker=None, quotes={}, captured_at=None)

    preferred = preferred_book or settings.odds_preferred_book
    by_book: dict[str, dict[tuple[int, str], list[PropLine]]] = {}
    for row in rows:
        by_book.setdefault(row.sportsbook, {}).setdefault(
            (int(row.nba_player_id), row.stat), []
        ).append(row)

    # Pick a single coherent book. Preference wins when it actually has lines;
    # otherwise use the book updated most recently, then the one covering the
    # most player-markets, so a book that stopped quoting cannot win on volume.
    def book_rank(item: tuple[str, dict[tuple[int, str], list[PropLine]]]) -> tuple:
        book, markets = item
        latest = max(
            (_sort_time(quote.captured_at) for quotes in markets.values() for quote in quotes),
            default=0.0,
        )
        return (latest, len(markets), book)

    selected: tuple[str, dict[tuple[int, str], list[PropLine]]] | None = None
    if preferred:
        wanted = _book_key(preferred)
        selected = next(
            (
                item
                for item in by_book.items()
                if _book_key(item[0]) == wanted
            ),
            None,
        )
    if selected is None:
        selected = max(by_book.items(), key=book_rank)

    bookmaker, markets = selected
    quotes: dict[tuple[int, str], BookQuote] = {}
    captured_at: datetime | None = None
    for key, options in markets.items():
        # Only consider the freshest snapshot for this player-market. A line
        # that moved from 24.5 to 25.5 must not fall back to the stale 24.5 just
        # because it sits closer to the projection. Alternate lines posted in
        # the same update share a timestamp, so they still compete on distance.
        newest = max(
            options,
            key=lambda quote: (_sort_time(quote.captured_at), int(quote.id or 0)),
        )
        newest_time = _sort_time(newest.captured_at)
        fresh = [
            quote
            for quote in options
            if abs(_sort_time(quote.captured_at) - newest_time) <= 1.0
        ]
        projection = (projections or {}).get(key)
        if projection is not None:
            chosen = min(
                fresh,
                key=lambda quote: (
                    abs(float(quote.line) - projection),
                    -float(quote.over_price or 0.0),
                ),
            )
        else:
            chosen = max(
                fresh,
                key=lambda quote: (
                    float(quote.over_price or 0.0),
                    float(quote.line),
                ),
            )
        if chosen.over_price is None or chosen.under_price is None:
            continue
        quote = BookQuote(
            line=float(chosen.line),
            over_price=float(chosen.over_price),
            under_price=float(chosen.under_price),
            sportsbook=bookmaker,
            captured_at=chosen.captured_at,
        )
        quotes[key] = quote
        if captured_at is None or _sort_time(quote.captured_at) > _sort_time(captured_at):
            captured_at = quote.captured_at

    return BookBoard(bookmaker=bookmaker, quotes=quotes, captured_at=captured_at)


__all__ = ["BookBoard", "BookQuote", "load_book_board"]
