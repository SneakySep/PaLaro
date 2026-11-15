from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.services.parlay import (
    ParlayRequest,
    ParlayResponse,
    ParlayValidationError,
    price_parlay,
)
from app.services.player_predictor import (
    PlayerModelNotReadyError,
    PropDates,
    PropsSlate,
    SlateNotFoundError,
    available_dates,
    build_slate,
    get_player_artifact,
)
from data_pipeline.training.player_model import model_is_ready

router = APIRouter()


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
) -> PropsSlate:
    """Player projections and over/under prices for an upcoming slate."""
    try:
        slate = build_slate(db, on_date)
    except PlayerModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SlateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    if game_id:
        slate.games = [game for game in slate.games if game.game_id == game_id]
    return slate


@router.post("/parlay", response_model=ParlayResponse)
def price_parlay_endpoint(
    request: ParlayRequest, db: Session = Depends(get_db)
) -> ParlayResponse:
    """Joint probability (and optional EV) for 1–10 player-prop legs."""
    try:
        return price_parlay(db, request)
    except ParlayValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except PlayerModelNotReadyError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except SlateNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
