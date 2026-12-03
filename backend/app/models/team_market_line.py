from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.prop_line import utcnow


class TeamMarketLine(Base):
    """One sportsbook quote for a team market, captured at a point in time.

    Rows are immutable snapshots, matching :class:`PropLine`: a moved line or
    price inserts a new row, and the serving layer reads the newest quote per
    game/book/market/side.
    """

    __tablename__ = "team_market_lines"
    __table_args__ = (
        Index(
            "ix_team_market_lines_lookup",
            "game_id",
            "sportsbook",
            "market",
            "side",
            "captured_at",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    game_id: Mapped[int] = mapped_column(ForeignKey("games.id"), index=True)
    sportsbook: Mapped[str] = mapped_column(String(60), index=True)

    #: ``moneyline``, ``spread``, or ``total``.
    market: Mapped[str] = mapped_column(String(20), index=True)
    #: ``home``/``away`` for moneyline and spread, ``over``/``under`` for totals.
    side: Mapped[str] = mapped_column(String(10), index=True)
    #: Handicap/total point. ``None`` for moneyline.
    line: Mapped[float | None] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)

    captured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, index=True
    )
