from __future__ import annotations

import logging
import math
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.api.deps import enforce_archive_scope, get_current_user
from app.db.session import get_db
from app.models import Game, PlayerGameStat, Team
from app.models.auth import User
from app.services.market_predictor import build_game_markets
from app.services.player_directory import resolve_names

logger = logging.getLogger(__name__)

router = APIRouter()


class GameOut(BaseModel):
    game_id: str
    date: str
    home_team: str
    away_team: str
    home_points: int | None
    away_points: int | None
    status: str = "scheduled"
    season: int | None = None


class GameBoxPlayer(BaseModel):
    """One player's line from a completed game's box score."""

    player_id: int
    name: str
    did_play: bool
    minutes: float | None = None
    points: int | None = None
    rebounds: int | None = None
    assists: int | None = None
    steals: int | None = None
    blocks: int | None = None
    turnovers: int | None = None
    personal_fouls: int | None = None
    fg_made: int | None = None
    fg_att: int | None = None
    fg3_made: int | None = None
    fg3_att: int | None = None
    ft_made: int | None = None
    ft_att: int | None = None
    pra: int | None = None


class GameBoxScore(BaseModel):
    home: list[GameBoxPlayer]
    away: list[GameBoxPlayer]


class MarketQuoteOut(BaseModel):
    sportsbook: str
    line: float | None = None
    price: float
    implied_probability: float
    ev: float
    captured_at: str


class MarketSideOut(BaseModel):
    side: str
    label: str
    model_line: float | None = None
    model_probability: float | None = None
    fair_decimal: float | None = None
    quotes: list[MarketQuoteOut]
    best: MarketQuoteOut | None = None


class MarketGroupOut(BaseModel):
    market: str
    label: str
    model_line: float | None = None
    sides: list[MarketSideOut]


class TeamSuggestionOut(BaseModel):
    market: str
    label: str
    side: str
    side_label: str
    line: float | None = None
    model_probability: float
    book_price: float | None = None
    bookmaker: str | None = None
    ev: float | None = None
    reason: str


class GameMarkets(BaseModel):
    model_version: str
    trained_through: str | None = None
    generated_at: str
    margin: float
    total: float
    groups: list[MarketGroupOut]
    team_suggestions: list[TeamSuggestionOut] = Field(default_factory=list)


class GameDetail(GameOut):
    """A game plus its box score and, for scheduled games, market lines."""

    home_name: str
    away_name: str
    box_score: GameBoxScore | None = None
    markets: GameMarkets | None = None


class SeasonOut(BaseModel):
    season: int
    games: int


def _player_line(stat: PlayerGameStat, name: str) -> GameBoxPlayer:
    minutes = (
        float(stat.minutes)
        if stat.minutes is not None and math.isfinite(float(stat.minutes))
        else None
    )
    did_play = (minutes or 0) > 0
    return GameBoxPlayer(
        player_id=stat.nba_player_id,
        name=name,
        did_play=did_play,
        minutes=minutes,
        points=stat.points,
        rebounds=stat.rebounds,
        assists=stat.assists,
        steals=stat.steals,
        blocks=stat.blocks,
        turnovers=stat.turnovers,
        personal_fouls=stat.personal_fouls,
        fg_made=stat.fg_made,
        fg_att=stat.fg_att,
        fg3_made=stat.fg3_made,
        fg3_att=stat.fg3_att,
        ft_made=stat.ft_made,
        ft_att=stat.ft_att,
        pra=(
            int((stat.points or 0) + (stat.rebounds or 0) + (stat.assists or 0))
            if did_play
            else None
        ),
    )


def _sort_player_lines(lines: list[GameBoxPlayer]) -> list[GameBoxPlayer]:
    """Played players first, then by minutes, points, and name."""
    return sorted(
        lines,
        key=lambda line: (
            not line.did_play,
            -(line.minutes or 0.0),
            -(line.points or 0),
            line.name,
        ),
    )


@router.get("/games", response_model=list[GameOut])
def list_games(
    response: Response,
    status: str | None = None,
    team: str | None = Query(
        default=None,
        description="Filter to games involving this team abbreviation (e.g. BOS)",
    ),
    season: int | None = Query(default=None, description="Season start year, e.g. 2026"),
    date_from: date | None = Query(default=None, description="Inclusive lower bound"),
    date_to: date | None = Query(default=None, description="Inclusive upper bound"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[GameOut]:
    """Return games from the database with optional filters.

    Filters compose: pass ``status=scheduled&team=BOS`` for Boston's upcoming
    games, or ``date_from``/``date_to`` to page through a date window. Results
    are ordered newest-first and paginated with ``limit``/``offset``. The total
    number of matching rows is returned in the ``X-Total-Count`` header so the
    client can build pagination without a second request.
    """
    enforce_archive_scope(db, user, season=season)
    conditions = []
    if status:
        conditions.append(Game.status == status)
    if season is not None:
        conditions.append(Game.season == season)
    if date_from is not None:
        conditions.append(Game.game_date >= date_from)
    if date_to is not None:
        conditions.append(Game.game_date <= date_to)
    if team:
        abbr = team.upper()
        team_id = db.scalar(select(Team.id).where(Team.abbr == abbr))
        if team_id is None:
            response.headers["X-Total-Count"] = "0"
            return []
        conditions.append(
            (Game.home_team_id == team_id) | (Game.away_team_id == team_id)
        )

    total = db.scalar(select(func.count(Game.id)).where(*conditions)) or 0
    response.headers["X-Total-Count"] = str(total)

    stmt = (
        select(Game)
        .options(joinedload(Game.home_team), joinedload(Game.away_team))
        .where(*conditions)
        .order_by(Game.game_date.desc(), Game.id.desc())
        .limit(limit)
        .offset(offset)
    )
    games = db.execute(stmt).scalars().all()
    return [
        GameOut(
            game_id=g.nba_game_id,
            date=g.game_date.isoformat(),
            home_team=g.home_team.abbr,
            away_team=g.away_team.abbr,
            home_points=g.home_points,
            away_points=g.away_points,
            status=g.status,
            season=g.season,
        )
        for g in games
    ]


@router.get("/games/{game_id}", response_model=GameDetail)
def get_game_detail(
    game_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> GameDetail:
    """Return one game and, for completed games, its player box score.

    Box scores are only available after the live sync has ingested the final
    player lines; scheduled games return ``box_score: null``. Archive limits
    apply exactly as they do to the games list.
    """
    game = db.execute(
        select(Game)
        .options(
            joinedload(Game.home_team),
            joinedload(Game.away_team),
            selectinload(Game.player_stats),
        )
        .where(Game.nba_game_id == game_id)
    ).scalar_one_or_none()
    if game is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "game_not_found", "message": "Game not found."},
        )
    enforce_archive_scope(db, user, season=game.season)

    stats = game.player_stats
    names = resolve_names(
        [stat.nba_player_id for stat in stats],
        {stat.nba_player_id: stat.player_name for stat in stats},
    )
    home = _sort_player_lines(
        [
            _player_line(stat, names[stat.nba_player_id])
            for stat in stats
            if stat.team_id == game.home_team_id
        ]
    )
    away = _sort_player_lines(
        [
            _player_line(stat, names[stat.nba_player_id])
            for stat in stats
            if stat.team_id == game.away_team_id
        ]
    )
    box_score = GameBoxScore(home=home, away=away) if stats else None

    markets = None
    if game.status != "final":
        try:
            markets = build_game_markets(db, game)
        except Exception:  # pragma: no cover - never break game detail
            logger.exception("market lines failed for game %s", game.nba_game_id)

    return GameDetail(
        game_id=game.nba_game_id,
        date=game.game_date.isoformat(),
        home_team=game.home_team.abbr,
        away_team=game.away_team.abbr,
        home_points=game.home_points,
        away_points=game.away_points,
        status=game.status,
        season=game.season,
        home_name=game.home_team.name,
        away_name=game.away_team.name,
        box_score=box_score,
        markets=markets,
    )


@router.get("/seasons", response_model=list[SeasonOut])
def list_seasons(db: Session = Depends(get_db)) -> list[SeasonOut]:
    """Seasons present in the database, newest first, with game counts."""
    rows = db.execute(
        select(Game.season, func.count(Game.id))
        .where(Game.season.is_not(None))
        .group_by(Game.season)
        .order_by(Game.season.desc())
    ).all()
    return [SeasonOut(season=int(s), games=int(c)) for s, c in rows]
