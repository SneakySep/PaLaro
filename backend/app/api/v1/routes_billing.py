"""Self-service billing endpoints.

Card subscriptions run through Stripe; GCash/Maya/QR Ph passes run through
PayMongo. Both providers grant access from signed webhooks only.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.api.deps import get_authenticated_user, require_csrf
from app.core.config import settings
from app.core.security import ensure_utc
from app.db.session import get_db
from app.models.auth import Plan, User
from app.models.billing import Invoice, Payment, Subscription
from app.services.billing import (
    BillingError,
    active_provider,
    apply_event,
    available_methods,
    billing_enabled,
    billing_portal_url,
    cancel_subscription,
    create_checkout,
    current_subscription,
    plan_price,
    resume_subscription,
    verify_paymongo_webhook,
    verify_webhook,
)
from app.services.plans import ensure_default_plans, plan_dict
from app.services.rate_limit import enforce as enforce_rate_limit

logger = logging.getLogger(__name__)

router = APIRouter()


class CheckoutRequest(BaseModel):
    plan_key: str = Field(min_length=1, max_length=32)
    method: str = Field(default="card", max_length=24)
    interval: str = Field(default="month", max_length=16)


class CancelRequest(BaseModel):
    subscription_id: int | None = None


def _billing_error(exc: BillingError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


def _iso(value):
    value = ensure_utc(value)
    return value.isoformat() if value else None


def _subscription_payload(subscription: Subscription) -> dict:
    return {
        "id": subscription.id,
        "provider": subscription.provider,
        "status": subscription.status,
        "plan_id": subscription.plan_id,
        "current_period_start": _iso(subscription.current_period_start),
        "current_period_end": _iso(subscription.current_period_end),
        "cancel_at_period_end": subscription.cancel_at_period_end,
        "canceled_at": _iso(subscription.canceled_at),
    }


def _invoice_payload(invoice: Invoice) -> dict:
    return {
        "id": invoice.id,
        "number": invoice.number,
        "status": invoice.status,
        "currency": invoice.currency,
        "subtotal_cents": invoice.subtotal_cents,
        "tax_cents": invoice.tax_cents,
        "total_cents": invoice.total_cents,
        "amount_paid_cents": invoice.amount_paid_cents,
        "amount_refunded_cents": invoice.amount_refunded_cents,
        "period_start": _iso(invoice.period_start),
        "period_end": _iso(invoice.period_end),
        "paid_at": _iso(invoice.paid_at),
        "hosted_url": invoice.hosted_url,
        "pdf_url": invoice.pdf_url,
        "created_at": _iso(invoice.created_at),
    }


@router.get("/billing/plans")
def billing_catalog(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    """Plans the signed-in account can renew or upgrade into."""
    plans = ensure_default_plans(db)
    current_rank = user.plan.rank if user.plan else 0
    subscription = current_subscription(db, user)
    return {
        "enabled": billing_enabled(),
        "provider": active_provider(),
        "methods": available_methods(),
        "currency": settings.billing_currency,
        "access_days": max(1, int(settings.billing_access_days)),
        "current_plan_key": user.plan.key if user.plan else None,
        "subscription": (
            _subscription_payload(subscription) if subscription else None
        ),
        "plans": [
            plan_dict(plan)
            for plan in plans
            if plan.active and plan.price_cents > 0 and plan.rank >= current_rank
        ],
    }


@router.get("/billing/subscription")
def get_subscription(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    subscription = current_subscription(db, user)
    return {
        "enabled": billing_enabled(),
        "methods": available_methods(),
        "subscription": (
            _subscription_payload(subscription) if subscription else None
        ),
        "access_expires_at": _iso(user.access_expires_at),
    }


@router.get("/billing/invoices")
def list_invoices(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    invoices = list(
        db.execute(
            select(Invoice)
            .where(Invoice.user_id == user.id)
            .order_by(Invoice.created_at.desc())
            .limit(50)
        ).scalars()
    )
    payments = list(
        db.execute(
            select(Payment)
            .where(Payment.user_id == user.id)
            .order_by(Payment.created_at.desc())
            .limit(50)
        ).scalars()
    )
    return {
        "invoices": [_invoice_payload(row) for row in invoices],
        "payments": [
            {
                "id": row.id,
                "provider": row.provider,
                "method": row.method,
                "status": row.status,
                "currency": row.currency,
                "amount_cents": row.amount_cents,
                "refunded_cents": row.refunded_cents,
                "paid_at": _iso(row.paid_at),
            }
            for row in payments
        ],
    }


@router.post("/billing/checkout", dependencies=[Depends(require_csrf)])
def start_checkout(
    payload: CheckoutRequest,
    request: Request,
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    enforce_rate_limit(request, "billing_checkout", limit=10, window_seconds=600)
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
                    "Contact support to move to a lower tier. Online checkout "
                    "can renew or upgrade."
                ),
            },
        )
    # Materialize the provider price before the request so the catalog and
    # checkout always agree on the amount.
    plan_price(db, plan)
    db.commit()
    try:
        return create_checkout(
            db,
            user,
            plan,
            method=payload.method,
            interval=payload.interval,
        )
    except BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/billing/portal", dependencies=[Depends(require_csrf)])
def open_portal(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    try:
        url = billing_portal_url(db, user)
    except BillingError as exc:
        raise _billing_error(exc) from exc
    return {"url": url}


@router.post("/billing/cancel", dependencies=[Depends(require_csrf)])
def cancel(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    subscription = current_subscription(db, user)
    if subscription is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "no_subscription",
                "message": "There is no active subscription to cancel.",
            },
        )
    try:
        return cancel_subscription(db, user, subscription)
    except BillingError as exc:
        raise _billing_error(exc) from exc


@router.post("/billing/resume", dependencies=[Depends(require_csrf)])
def resume(
    db: Session = Depends(get_db),
    user: User = Depends(get_authenticated_user),
) -> dict:
    subscription = current_subscription(db, user)
    if subscription is None:
        raise HTTPException(
            status_code=404,
            detail={
                "code": "no_subscription",
                "message": "There is no subscription to resume.",
            },
        )
    try:
        return resume_subscription(db, user, subscription)
    except BillingError as exc:
        raise _billing_error(exc) from exc


def _handle_webhook_sync(
    db: Session, provider: str, payload: bytes, signature_header: str | None
) -> dict:
    """Verify and apply one webhook off the event loop.

    The billing service uses synchronous SQLAlchemy and httpx clients, so this
    work runs in FastAPI's worker threadpool instead of blocking the server.
    """
    try:
        if provider == "paymongo":
            event = verify_paymongo_webhook(payload, signature_header)
        else:
            event = verify_webhook(payload, signature_header)
    except BillingError as exc:
        logger.warning("%s webhook rejected: %s", provider, exc.code)
        raise _billing_error(exc) from exc

    try:
        applied = apply_event(db, event, provider=provider)
    except BillingError as exc:
        logger.error("%s webhook failed: %s", provider, exc.code)
        raise _billing_error(exc) from exc

    logger.info("%s webhook applied=%s", provider, applied)
    return {"received": True, "applied": applied}


async def _handle_webhook(
    request: Request, db: Session, provider: str
) -> dict:
    payload = await request.body()
    if provider == "paymongo":
        signature_header = request.headers.get("paymongo-signature")
    else:
        signature_header = request.headers.get("stripe-signature")
    return await run_in_threadpool(
        _handle_webhook_sync, db, provider, payload, signature_header
    )


@router.post("/billing/webhook")
async def stripe_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Apply Stripe events. Stripe signs every request."""
    return await _handle_webhook(request, db, "stripe")


@router.post("/billing/webhook/paymongo")
async def paymongo_webhook(
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Apply PayMongo events. PayMongo signs every request."""
    return await _handle_webhook(request, db, "paymongo")
