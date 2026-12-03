from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import enforce_archive_scope, get_current_user
from app.db.session import get_db
from app.models import Game, PlayerGameStat
from app.models.auth import User

router = APIRouter()


class PlayerRecentGame(BaseModel):
    game_id: str
    date: str
    opponent: str
    is_home: bool
    did_play: bool
    minutes: float | None = None
    points: int | None = None
    rebounds: int | None = None
    assists: int | None = None
    fg3_made: int | None = None
    pra: int | None = None


@router.get(
    "/players/{player_id}/recent",
    response_model=list[PlayerRecentGame],
)
def recent_player_games(
    player_id: int,
    season: int = Query(..., description="Season year, e.g. 2026"),
    before: date | None = Query(
        default=None,
        description="Only include games strictly before this date",
    ),
    limit: int = Query(default=5, ge=1, le=20),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[PlayerRecentGame]:
    """Return a player's most recent box-score lines within a season."""
    enforce_archive_scope(db, user, season=season)

    stmt = (
        select(PlayerGameStat)
        .join(Game, Game.id == PlayerGameStat.game_id)
        .options(
            joinedload(PlayerGameStat.game).joinedload(Game.home_team),
            joinedload(PlayerGameStat.game).joinedload(Game.away_team),
        )
        .where(
            PlayerGameStat.nba_player_id == int(player_id),
            Game.status == "final",
            Game.season == int(season),
        )
        .order_by(Game.game_date.desc(), Game.id.desc())
        .limit(limit)
    )
    if before is not None:
        stmt = stmt.where(Game.game_date < before)

    rows = db.execute(stmt).scalars().all()
    output: list[PlayerRecentGame] = []
    for stat in rows:
        game = stat.game
        is_home = stat.team_id == game.home_team_id
        minutes = float(stat.minutes) if stat.minutes is not None else None
        did_play = (minutes or 0) > 0
        output.append(
            PlayerRecentGame(
                game_id=game.nba_game_id,
                date=game.game_date.isoformat(),
                opponent=game.away_team.abbr if is_home else game.home_team.abbr,
                is_home=is_home,
                did_play=did_play,
                minutes=minutes,
                points=stat.points,
                rebounds=stat.rebounds,
                assists=stat.assists,
                fg3_made=stat.fg3_made,
                pra=(
                    int((stat.points or 0) + (stat.rebounds or 0) + (stat.assists or 0))
                    if did_play
                    else None
                ),
            )
        )
    return output
