"""Stripe Checkout integration for one-time access periods.

The API uses Stripe's REST API directly instead of the SDK so the deployment
only needs ``httpx``. Checkout is enabled when both a secret key and a webhook
secret are configured; until then every billing endpoint reports the feature as
disabled and the account page keeps the manual "contact the administrator"
flow.

Access is granted only from signed webhook events. The browser redirect is a
convenience, never proof of payment.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ensure_utc
from app.models.auth import CheckoutSession, Entitlement, Plan, User
from app.services.auth import record_audit

STRIPE_API = "https://api.stripe.com"
SIGNATURE_TOLERANCE_SECONDS = 300


class BillingError(Exception):
    """A billing failure with an API-safe code and message."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def billing_enabled() -> bool:
    return bool(settings.stripe_secret_key and settings.stripe_webhook_secret)


def _checkout_urls() -> tuple[str, str]:
    base = settings.public_app_url.rstrip("/")
    success = settings.stripe_checkout_success_url.strip() or (
        f"{base}/account?checkout=success&session_id={{CHECKOUT_SESSION_ID}}"
    )
    cancel = settings.stripe_checkout_cancel_url.strip() or (
        f"{base}/account?checkout=cancelled"
    )
    return success, cancel


def _stripe_post(path: str, payload: dict) -> dict:
    """POST form data to Stripe and return the parsed response."""
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.post(
                f"{STRIPE_API}{path}",
                data=payload,
                headers={
                    "Authorization": f"Bearer {settings.stripe_secret_key}",
                },
            )
    except httpx.HTTPError as exc:
        raise BillingError(
            "stripe_unreachable",
            "Stripe could not be reached. Try again in a moment.",
            502,
        ) from exc

    if response.status_code >= 400:
        message = "Stripe rejected the checkout request."
        try:
            body = response.json()
            message = body.get("error", {}).get("message") or message
        except ValueError:
            pass
        raise BillingError("stripe_error", message, 502)
    try:
        return response.json()
    except ValueError as exc:
        raise BillingError(
            "stripe_error", "Stripe returned an unreadable response.", 502
        ) from exc


def create_checkout(
    db: Session,
    user: User,
    plan: Plan,
) -> dict:
    """Create a pending order and a Stripe Checkout Session for it."""
    if not billing_enabled():
        raise BillingError(
            "billing_disabled",
            "Online billing is not enabled. Contact the administrator to renew.",
            503,
        )
    if not plan.active or plan.price_cents <= 0:
        raise BillingError(
            "plan_unavailable",
            "That plan is not available for online purchase.",
            400,
        )

    access_days = max(1, int(settings.billing_access_days))
    success_url, cancel_url = _checkout_urls()
    currency = plan.currency.lower()
    order = CheckoutSession(
        user_id=user.id,
        plan_id=plan.id,
        status="pending",
        amount_cents=plan.price_cents,
        currency=currency.upper(),
        access_days=access_days,
    )
    db.add(order)
    db.flush()

    payload = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "customer_email": user.email,
        "client_reference_id": str(order.id),
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": currency,
        "line_items[0][price_data][unit_amount]": str(plan.price_cents),
        "line_items[0][price_data][product_data][name]": (
            f"PaLaro {plan.name} — {access_days}-day access"
        ),
        "line_items[0][price_data][product_data][description]": (
            "One-time access period. Renews manually; no subscription."
        ),
        "metadata[palaro_checkout_id]": str(order.id),
        "metadata[palaro_user_id]": str(user.id),
        "metadata[palaro_plan_key]": plan.key,
    }
    try:
        session = _stripe_post("/v1/checkout/sessions", payload)
    except BillingError:
        order.status = "failed"
        db.commit()
        raise

    session_id = session.get("id")
    checkout_url = session.get("url")
    if not session_id or not checkout_url:
        order.status = "failed"
        db.commit()
        raise BillingError(
            "stripe_error", "Stripe did not return a checkout URL.", 502
        )

    order.stripe_session_id = session_id[:255]
    order.status = "open"
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_checkout_started",
        details={
            "plan": plan.key,
            "amount_cents": order.amount_cents,
            "currency": order.currency,
            "access_days": order.access_days,
        },
    )
    db.commit()
    return {
        "checkout_url": checkout_url,
        "session_id": session_id,
        "plan_key": plan.key,
        "amount_cents": order.amount_cents,
        "currency": order.currency,
        "access_days": order.access_days,
    }


def verify_webhook(payload: bytes, signature_header: str | None) -> dict:
    """Validate a Stripe signature and return the parsed event."""
    if not settings.stripe_webhook_secret:
        raise BillingError(
            "billing_disabled", "Billing webhooks are not configured.", 503
        )
    if not signature_header:
        raise BillingError(
            "invalid_signature", "Missing Stripe signature.", 400
        )

    parts: dict[str, list[str]] = {}
    for chunk in signature_header.split(","):
        key, separator, value = chunk.strip().partition("=")
        if not separator:
            continue
        parts.setdefault(key, []).append(value)

    timestamp = parts.get("t", [None])[0]
    signatures = parts.get("v1", [])
    if not timestamp or not signatures:
        raise BillingError(
            "invalid_signature", "Malformed Stripe signature.", 400
        )
    try:
        signed_at = int(timestamp)
    except ValueError as exc:
        raise BillingError(
            "invalid_signature", "Malformed Stripe timestamp.", 400
        ) from exc
    if abs(time.time() - signed_at) > SIGNATURE_TOLERANCE_SECONDS:
        raise BillingError(
            "invalid_signature", "The Stripe signature has expired.", 400
        )

    signed_payload = f"{timestamp}.".encode() + payload
    expected = hmac.new(
        settings.stripe_webhook_secret.encode(),
        signed_payload,
        hashlib.sha256,
    ).hexdigest()
    if not any(hmac.compare_digest(expected, sig) for sig in signatures):
        raise BillingError(
            "invalid_signature", "The Stripe signature is invalid.", 400
        )

    try:
        event = json.loads(payload)
    except ValueError as exc:
        raise BillingError(
            "invalid_payload", "The webhook payload is not valid JSON.", 400
        ) from exc
    if not isinstance(event, dict):
        raise BillingError(
            "invalid_payload", "The webhook payload must be a JSON object.", 400
        )
    return event


def _mark_status(
    db: Session, order: CheckoutSession, status: str
) -> None:
    if order.status == "paid":
        return
    order.status = status
    db.commit()


def _grant_access(
    db: Session,
    order: CheckoutSession,
    event_type: str,
    session_object: dict,
) -> bool:
    if order.status == "paid":
        return False
    user = db.get(User, order.user_id)
    plan = db.get(Plan, order.plan_id) if order.plan_id else None
    if user is None or plan is None:
        raise BillingError(
            "checkout_target_missing",
            "The account or plan for this checkout no longer exists.",
            400,
        )

    now = datetime.now(UTC)
    current = ensure_utc(user.access_expires_at)
    base = current if current is not None and current > now else now
    ends_at = base + timedelta(days=max(1, order.access_days))

    payment_reference = session_object.get("payment_intent") or order.stripe_session_id
    order.status = "paid"
    order.completed_at = now
    order.payment_reference = (payment_reference or "")[:120] or None
    user.plan_id = plan.id
    if user.access_starts_at is None:
        user.access_starts_at = now
    user.access_expires_at = ends_at
    if user.status == "pending" and user.password_hash:
        user.status = "active"

    db.add(
        Entitlement(
            user_id=user.id,
            plan_id=plan.id,
            starts_at=now,
            ends_at=ends_at,
            source="stripe",
            amount_paid_cents=order.amount_cents,
            payment_reference=order.payment_reference,
            notes=f"Stripe Checkout {order.stripe_session_id or order.id}",
        )
    )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_access_granted",
        details={
            "plan": plan.key,
            "amount_cents": order.amount_cents,
            "currency": order.currency,
            "access_days": order.access_days,
            "event": event_type,
        },
    )
    db.commit()
    return True


def apply_event(db: Session, event: dict) -> bool:
    """Apply one Stripe event; returns True when access was granted."""
    event_type = event.get("type") or ""
    data = event.get("data") or {}
    session_object = data.get("object") or {}
    if not isinstance(session_object, dict):
        return False
    stripe_session_id = session_object.get("id")
    if not stripe_session_id:
        return False

    order = db.scalar(
        select(CheckoutSession)
        .where(CheckoutSession.stripe_session_id == str(stripe_session_id))
        .with_for_update()
    )
    if order is None:
        # A different environment shares this webhook endpoint. Ignore it, but
        # acknowledge so Stripe does not retry forever.
        return False

    reference = session_object.get("client_reference_id")
    if reference and str(reference) != str(order.id):
        return False

    if event_type in {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }:
        payment_status = session_object.get("payment_status")
        if event_type == "checkout.session.completed" and payment_status not in (
            None,
            "paid",
            "no_payment_required",
        ):
            return False
        return _grant_access(db, order, event_type, session_object)

    if event_type == "checkout.session.async_payment_failed":
        _mark_status(db, order, "failed")
        return False
    if event_type == "checkout.session.expired":
        _mark_status(db, order, "expired")
        return False
    return False


__all__ = [
    "BillingError",
    "apply_event",
    "billing_enabled",
    "create_checkout",
    "verify_webhook",
]
