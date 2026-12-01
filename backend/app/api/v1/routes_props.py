from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.auth import User
from app.services.parlay import (
    ParlayRequest,
    ParlayResponse,
    ParlayValidationError,
    price_parlay,
)
from app.services.plans import plan_features
from app.services.player_predictor import (
    PlayerModelNotReadyError,
    PropDates,
    PropsSlate,
    SlateNotFoundError,
    available_dates,
    build_slate,
    get_player_artifact,
)
from app.services.rate_limit import enforce as enforce_rate_limit
from data_pipeline.training.player_model import model_is_ready

router = APIRouter()


def _props_features(user: User) -> dict:
    features = plan_features(user.plan)
    if not features.get("props"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "upgrade_required",
                "feature": "props",
                "message": "Your current plan does not include player props.",
            },
        )
    return features


def _restrict_slate(slate: PropsSlate, features: dict, game_id: str | None) -> PropsSlate:
    """Apply tier limits after the expensive slate has been built."""
    if not features.get("alternate_lines"):
        for game in slate.games:
            for player in game.players:
                for market in player.markets.values():
                    primary = [
                        line for line in market.lines if line.line == market.line
                    ]
                    market.lines = primary[:1] or market.lines[:1]

    limit = features.get("prop_games")
    if limit and not game_id:
        try:
            slate.games = slate.games[: max(0, int(limit))]
        except (TypeError, ValueError):
            slate.games = slate.games[:1]
    return slate



@router.get("/props/health")
def props_health() -> dict:
    """Health probe for the player-prop service."""
    ready = model_is_ready(settings.player_model_dir)
    version = None
    if ready:
        try:
            version = get_player_artifact().version
        except (FileNotFoundError, PlayerModelNotReadyError):
            ready = False
    return {
        "status": "ok",
        "service": "props",
        "model_ready": ready,
        "model_version": version,
    }


@router.get("/props/dates", response_model=PropDates)
def list_prop_dates(db: Session = Depends(get_db)) -> PropDates:
    """Upcoming dates that have a slate, earliest first."""
    return available_dates(db)


@router.get("/props", response_model=PropsSlate)
def list_props(
    request: Request,
    on_date: date | None = Query(
        default=None,
        alias="date",
        description="Slate date (YYYY-MM-DD); defaults to the next scheduled date.",
    ),
    game_id: str | None = Query(
        default=None,
        description="Filter to a single NBA game id (e.g. 0022600123).",
    ),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> PropsSlate:
    """Player projections and over/under prices for an upcoming slate."""
    enforce_rate_limit(
        request,
        "props",
        limit=settings.rate_limit_expensive_per_minute,
        window_seconds=60,
    )
    features = _props_features(user)
    try:
        slate = build_slate(db, on_date)
    except PlayerModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SlateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if game_id:
        slate.games = [game for game in slate.games if game.game_id == game_id]
    return _restrict_slate(slate, features, game_id)


@router.post("/parlay", response_model=ParlayResponse)
def price_parlay_endpoint(
    request: Request,
    payload: ParlayRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> ParlayResponse:
    """Joint probability (and optional EV) for the plan's allowed legs."""
    enforce_rate_limit(
        request,
        "parlay",
        limit=settings.rate_limit_expensive_per_minute,
        window_seconds=60,
    )
    features = plan_features(user.plan)
    if not features.get("parlay"):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "upgrade_required",
                "feature": "parlay",
                "message": "Your current plan does not include the parlay calculator.",
            },
        )
    max_legs = int(features.get("parlay_max_legs") or 0)
    if len(payload.legs) > max_legs:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "plan_limit",
                "limit": "parlay_max_legs",
                "allowed": max_legs,
                "message": f"Your plan allows at most {max_legs} parlay legs.",
            },
        )
    max_draws = int(features.get("parlay_max_draws") or 0)
    if payload.draws > max_draws:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "plan_limit",
                "limit": "parlay_max_draws",
                "allowed": max_draws,
                "message": f"Your plan allows at most {max_draws:,} simulation draws.",
            },
        )
    try:
        return price_parlay(db, payload)
    except ParlayValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PlayerModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SlateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
