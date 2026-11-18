from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


def utcnow() -> datetime:
    return datetime.now(UTC)


class PropLine(Base):
    """One sportsbook quote for a player prop, captured at a point in time.

    Rows are immutable snapshots: when a line or price moves, the sync inserts
    a new row instead of updating the old one. That keeps a replay honest (it
    can use the last quote before tip-off) while the live board simply reads the
    newest quote per player, market, and bookmaker.
    """

    __tablename__ = "prop_lines"
    __table_args__ = (
        Index(
            "ix_prop_lines_lookup",
            "game_id",
            "nba_player_id",
            "stat",
            "sportsbook",
            "captured_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), index=True)
    nba_player_id: Mapped[int] = mapped_column(Integer, index=True)
    player_name: Mapped[str] = mapped_column(String(80))

    stat: Mapped[str] = mapped_column(String(20), index=True)
    line: Mapped[float] = mapped_column(Float)
    over_price: Mapped[float | None] = mapped_column(Float)
    under_price: Mapped[float | None] = mapped_column(Float)

    sportsbook: Mapped[str] = mapped_column(String(60), index=True)
    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
