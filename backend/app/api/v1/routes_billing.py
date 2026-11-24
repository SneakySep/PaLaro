"""Self-service billing endpoints backed by Stripe Checkout."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_csrf
from app.core.config import settings
from app.db.session import get_db
from app.models.auth import Plan, User
from app.services.billing import (
    BillingError,
    apply_event,
    billing_enabled,
    create_checkout,
    verify_webhook,
)
from app.services.plans import ensure_default_plans, plan_dict

logger = logging.getLogger(__name__)

router = APIRouter()


class CheckoutRequest(BaseModel):
    plan_key: str = Field(min_length=1, max_length=32)


def _billing_error(exc: BillingError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


@router.get("/billing/plans")
def billing_catalog(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    """Plans the signed-in account can renew or upgrade into."""
    plans = ensure_default_plans(db)
    current_rank = user.plan.rank if user.plan else 0
    return {
        "enabled": billing_enabled(),
        "access_days": max(1, int(settings.billing_access_days)),
        "current_plan_key": user.plan.key if user.plan else None,
        "plans": [
            plan_dict(plan)
            for plan in plans
            if plan.active and plan.price_cents > 0 and plan.rank >= current_rank
        ],
    }


@router.post("/billing/checkout", dependencies=[Depends(require_csrf)])
def start_checkout(
    payload: CheckoutRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
) -> dict:
    ensure_default_plans(db)
    plan = db.scalar(
        select(Plan).where(
            Plan.key == payload.plan_key,
            Plan.active.is_(True),
        )
    )
    if plan is None:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "unknown_plan",
                "message": f"Unknown plan '{payload.plan_key}'.",
            },
        )
    if user.plan is not None and plan.rank < user.plan.rank:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "plan_downgrade",
                "message": (
                    "Contact the administrator to move to a lower tier. "
                    "Online checkout can renew or upgrade."
                ),
            },
        )
    try:
        return create_checkout(db, user, plan)
    except BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/billing/webhook")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Apply paid Checkout Sessions. Stripe signs every request."""
    payload = await request.body()
    try:
        event = verify_webhook(payload, request.headers.get("stripe-signature"))
    except BillingError as exc:
        logger.warning("stripe webhook rejected: %s", exc.code)
        raise _billing_error(exc) from exc

    event_type = event.get("type", "unknown")
    try:
        applied = apply_event(db, event)
    except BillingError as exc:
        logger.error("stripe webhook %s failed: %s", event_type, exc.code)
        raise _billing_error(exc) from exc

    if applied:
        logger.info("stripe webhook %s granted access", event_type)
    else:
        logger.info("stripe webhook %s acknowledged", event_type)
    return {"received": True, "applied": applied}
