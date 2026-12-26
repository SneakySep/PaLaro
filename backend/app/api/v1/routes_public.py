"""Public marketing and acquisition endpoints.

These routes are intentionally unauthenticated: the landing page, pricing
table, free preview, and waitlist all work before a visitor has an account.
The preview is rate-limited and cached because scoring a slate is expensive.
"""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.timeutil import eastern_today
from app.db.session import get_db
from app.models.account import Waitlist
from app.services.analytics import track
from app.services.billing import (
    active_provider,
    available_methods,
    billing_enabled,
)
from app.services.captcha import verify_turnstile
from app.services.plans import ensure_default_plans, plan_dict
from app.services.predictor import ModelNotReadyError, get_artifact
from app.services.rate_limit import client_host
from app.services.rate_limit import enforce as enforce_rate_limit
from app.services.upcoming import upcoming_predictions

router = APIRouter()

_PREVIEW_TTL_SECONDS = 300
_preview_cache: dict[str, tuple[float, list[dict]]] = {}


class WaitlistRequest(BaseModel):
    email: str = Field(max_length=255)
    name: str = Field(default="", max_length=120)
    note: str = Field(default="", max_length=500)
    source: str = Field(default="landing", max_length=40)
    captcha_token: str | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or len(value) > 255:
            raise ValueError("enter a valid email address")
        return value


@router.get("/public/config")
def public_config() -> dict:
    """Everything the marketing site needs to render truthfully."""
    return {
        "app_name": settings.public_app_name,
        "support_email": settings.support_email,
        "signup_enabled": settings.signup_enabled,
        "signup_requires_access_code": bool(settings.signup_access_code),
        "turnstile_site_key": settings.turnstile_site_key or None,
        "minimum_age": settings.minimum_age,
        "terms_version": settings.terms_version,
        "privacy_version": settings.privacy_version,
        "legal": {
            "business_name": settings.legal_business_name,
            "address": settings.legal_business_address,
            "registration_number": settings.legal_business_registration,
            "tin": settings.legal_business_tin,
        },
        "billing": {
            "enabled": billing_enabled(),
            "provider": active_provider(),
            "methods": available_methods(),
            "currency": settings.billing_currency,
            "access_days": max(1, int(settings.billing_access_days)),
            "tax_inclusive": settings.billing_tax_inclusive,
        },
    }


@router.get("/public/plans")
def public_plans(db: Session = Depends(get_db)) -> dict:
    plans = ensure_default_plans(db)
    return {
        "currency": settings.billing_currency,
        "access_days": max(1, int(settings.billing_access_days)),
        "plans": [
            plan_dict(plan)
            for plan in plans
            if plan.active and plan.price_cents > 0
        ],
    }


@router.get("/public/model")
def public_model() -> dict:
    try:
        artifact = get_artifact()
    except ModelNotReadyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "model_not_ready",
                "message": "The model is being refreshed. Try again shortly.",
            },
        ) from exc
    metrics = artifact.metrics or {}
    return {
        "version": artifact.version,
        "accuracy": metrics.get("accuracy"),
        "log_loss": metrics.get("log_loss"),
        "roc_auc": metrics.get("roc_auc"),
        "brier": metrics.get("brier"),
        "calibration_error": metrics.get("calibration_error"),
        "trained_through": artifact.trained_through,
        "n_features": len(artifact.feature_columns),
        "note": (
            "Metrics come from an untouched chronological hold-out split at "
            "training time; probabilities are calibrated out of sample. They "
            "describe the model, not any individual game."
        ),
    }


@router.get("/public/preview")
def public_preview(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Three scored games for today, with no props or explanations."""
    enforce_rate_limit(
        request,
        "public_preview",
        limit=settings.rate_limit_public_per_minute,
        window_seconds=60,
    )
    today = eastern_today().isoformat()
    cached = _preview_cache.get(today)
    now = time.monotonic()
    if cached is not None and now - cached[0] < _PREVIEW_TTL_SECONDS:
        return {"date": today, "games": cached[1], "preview": True}

    try:
        predictions = upcoming_predictions(db, days=0)
    except ModelNotReadyError as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "model_not_ready",
                "message": "The model is being refreshed. Try again shortly.",
            },
        ) from exc

    games = [
        {
            "game_id": row.game_id,
            "game_date": row.game_date.isoformat(),
            "home_team": row.home_team,
            "away_team": row.away_team,
            "home_win_prob": round(row.home_win_prob, 4),
            "model_version": row.model_version,
        }
        for row in predictions[:3]
    ]
    _preview_cache[today] = (now, games)
    return {"date": today, "games": games, "preview": True}


@router.post("/public/waitlist", status_code=201)
def join_waitlist(
    payload: WaitlistRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "waitlist",
        limit=settings.rate_limit_signup_per_hour,
        window_seconds=3600,
    )
    verify_turnstile(payload.captcha_token, client_host(request))
    entry = Waitlist(
        email=payload.email,
        name=payload.name.strip()[:120],
        source=payload.source.strip()[:40],
        note=payload.note.strip()[:500],
    )
    db.add(entry)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    track(db, "waitlist_joined", properties={"source": payload.source})
    db.commit()
    return {
        "status": "on_the_list",
        "message": "You're on the list. We'll email you when a slot opens.",
    }
