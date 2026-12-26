"""CSV exports for paid plans.

Exports are generated on demand and streamed as a download. The ``export``
feature is a string (``slate`` or ``history``) so the same gate covers both
Pro and Elite without a second flag.
"""

from __future__ import annotations

import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require_feature
from app.core.timeutil import eastern_today
from app.db.session import get_db
from app.models import Game
from app.models.auth import User
from app.services.parlay import ParlayValidationError  # noqa: F401
from app.services.plans import plan_features
from app.services.player_predictor import (
    PlayerModelNotReadyError,
    SlateNotFoundError,
    build_slate,
)
from app.services.predictor import ModelNotReadyError
from app.services.rate_limit import enforce as enforce_rate_limit
from app.services.upcoming import upcoming_predictions

router = APIRouter()


def _csv_response(filename: str, header: list[str], rows: list[list]) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/export/slate.csv")
def export_slate(
    request: Request,
    days: int = Query(default=7, ge=0, le=14),
    db: Session = Depends(get_db),
    user: User = Depends(require_feature("export")),
) -> Response:
    enforce_rate_limit(request, "export", limit=10, window_seconds=3600)
    try:
        predictions = upcoming_predictions(db, days=days)
    except ModelNotReadyError:
        return Response(
            content="game_id,game_date,home_team,away_team,home_win_prob,model_version\n",
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="palaro-slate.csv"'
            },
        )
    rows = [
        [
            row.game_id,
            row.game_date.isoformat(),
            row.home_team,
            row.away_team,
            f"{row.home_win_prob:.4f}",
            row.model_version,
        ]
        for row in predictions
    ]
    return _csv_response(
        f"palaro-slate-{eastern_today().isoformat()}.csv",
        [
            "game_id",
            "game_date",
            "home_team",
            "away_team",
            "home_win_prob",
            "model_version",
        ],
        rows,
    )


@router.get("/export/games.csv")
def export_games(
    request: Request,
    season: int | None = None,
    db: Session = Depends(get_db),
    user: User = Depends(require_feature("export")),
) -> Response:
    """Finished games with scores. Full history requires the history export."""
    enforce_rate_limit(request, "export", limit=10, window_seconds=3600)
    features = plan_features(user.plan)
    full_history = features.get("export") == "history"
    conditions = [Game.status == "final"]
    if season is not None:
        conditions.append(Game.season == season)
    if not full_history:
        latest = db.scalar(select(Game.season).order_by(Game.season.desc()))
        if latest is not None:
            conditions.append(Game.season >= int(latest) - 1)
    games = (
        db.execute(
            select(Game)
            .options(joinedload(Game.home_team), joinedload(Game.away_team))
            .where(*conditions)
            .order_by(Game.game_date.desc())
            .limit(5000)
        )
        .scalars()
        .all()
    )
    rows = [
        [
            game.nba_game_id,
            game.game_date.isoformat(),
            game.season,
            game.home_team.abbr,
            game.away_team.abbr,
            game.home_points if game.home_points is not None else "",
            game.away_points if game.away_points is not None else "",
        ]
        for game in games
    ]
    return _csv_response(
        "palaro-games.csv",
        [
            "game_id",
            "game_date",
            "season",
            "home_team",
            "away_team",
            "home_points",
            "away_points",
        ],
        rows,
    )


@router.get("/export/props.csv")
def export_props(
    request: Request,
    on_date: date | None = Query(default=None, alias="date"),
    db: Session = Depends(get_db),
    user: User = Depends(require_feature("export")),
) -> Response:
    enforce_rate_limit(request, "export", limit=10, window_seconds=3600)
    features = plan_features(user.plan)
    try:
        slate = build_slate(db, on_date)
    except (PlayerModelNotReadyError, SlateNotFoundError):
        return _csv_response(
            "palaro-props.csv",
            [
                "game_id",
                "player",
                "team",
                "market",
                "line",
                "projection",
                "over_prob",
                "under_prob",
            ],
            [],
        )
    rows: list[list] = []
    for game in slate.games:
        for player in game.players:
            for market in player.markets.values():
                lines = market.lines if features.get("alternate_lines") else [
                    line for line in market.lines if line.line == market.line
                ][:1]
                for line in lines:
                    rows.append(
                        [
                            game.game_id,
                            player.name,
                            player.team,
                            market.stat,
                            line.line,
                            f"{market.projection:.2f}",
                            f"{line.over_probability:.4f}",
                            f"{line.under_probability:.4f}",
                        ]
                    )
    return _csv_response(
        f"palaro-props-{slate.date}.csv",
        [
            "game_id",
            "player",
            "team",
            "market",
            "line",
            "projection",
            "over_prob",
            "under_prob",
        ],
        rows,
    )


__all__ = ["router"]
