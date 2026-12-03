"""Shared declarative base + model registry for Alembic autogenerate."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Declarative base for all PaLaro ORM models."""


# Import models so they are registered on Base.metadata before autogenerate runs.
# Must come after Base is defined, so E402 is expected here.
from app.models import (  # noqa: E402, F401
    account,
    auth,
    billing,
    game,
    player_game,
    prop_line,
    team,
    team_market_line,
)
