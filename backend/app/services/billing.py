"""Provider-agnostic billing.

Two purchase shapes share one entitlement path:

* **Card subscription** (Stripe): recurring monthly, cancel/resume in-app,
  access follows the paid period, dunning keeps a short grace window.
* **30-day pass** (Stripe or PayMongo): one-time payment for GCash, Maya,
  GrabPay, QR Ph, or a card, extending access by ``billing_access_days``.

Access is granted from signed webhooks only. The browser redirect is a
convenience, never proof of payment. Every inbound event is stored in
``webhook_events`` first, so retries are idempotent and an admin can replay a
failed delivery.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import time
from datetime import UTC, datetime, timedelta
from enum import StrEnum

import httpx
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import ensure_utc
from app.models.auth import CheckoutSession, Entitlement, Plan, User
from app.models.billing import (
    BillingCustomer,
    Invoice,
    Payment,
    PlanPrice,
    Refund,
    Subscription,
    WebhookEvent,
)
from app.services.auth import record_audit

logger = logging.getLogger(__name__)

STRIPE_API = "https://api.stripe.com"
PAYMONGO_API = "https://api.paymongo.com"
SIGNATURE_TOLERANCE_SECONDS = 300

PROVIDER_STRIPE = "stripe"
PROVIDER_PAYMONGO = "paymongo"
PROVIDER_MANUAL = "manual"

CARD_METHODS = {"card"}
EWALLET_METHODS = {"gcash", "maya", "grab_pay", "qrph", "qr_ph"}

ACTIVE_STATUSES = {"active", "trialing"}
PAST_DUE_STATUSES = {"past_due", "unpaid"}


class BillingError(Exception):
    """A billing failure with an API-safe code and message."""

    def __init__(self, code: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


class WebhookOutcome(StrEnum):
    """What a webhook handler did with a signed event.

    ``APPLIED`` events mutated billing state, ``IGNORED`` events were valid but
    intentionally had no effect (duplicates, pending async payments, or
    unhandled event types), and retryable failures are raised as ``BillingError``
    with a 5xx status so the provider redelivers them later.
    """

    APPLIED = "applied"
    IGNORED = "ignored"


def _retryable(code: str, message: str) -> BillingError:
    """A webhook failure worth redelivering (unknown reference, transient)."""
    return BillingError(code, message, 500)


# ---------------------------------------------------------------------------
# Provider configuration
# ---------------------------------------------------------------------------


def stripe_configured() -> bool:
    return bool(settings.stripe_secret_key and settings.stripe_webhook_secret)


def paymongo_configured() -> bool:
    return bool(
        settings.paymongo_secret_key and settings.paymongo_webhook_secret
    )


def billing_enabled() -> bool:
    """True when at least one provider can take a payment."""
    return stripe_configured() or paymongo_configured()


def active_provider() -> str:
    configured = settings.billing_provider.strip().lower()
    if configured == PROVIDER_PAYMONGO:
        return PROVIDER_PAYMONGO
    if configured == PROVIDER_STRIPE:
        return PROVIDER_STRIPE
    # ``manual`` or an unknown value: pick whichever is actually configured.
    if stripe_configured():
        return PROVIDER_STRIPE
    if paymongo_configured():
        return PROVIDER_PAYMONGO
    return PROVIDER_MANUAL


def available_methods() -> list[str]:
    methods: list[str] = []
    if stripe_configured():
        methods.append("card")
    if paymongo_configured():
        methods.extend(["gcash", "maya", "qrph"])
    return methods


def _checkout_urls() -> tuple[str, str]:
    base = settings.public_app_url.rstrip("/")
    success = settings.stripe_checkout_success_url.strip() or (
        f"{base}/account?tab=billing&checkout=success&session_id={{CHECKOUT_SESSION_ID}}"
    )
    cancel = settings.stripe_checkout_cancel_url.strip() or (
        f"{base}/account?tab=billing&checkout=cancelled"
    )
    return success, cancel


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------


def _provider_error(provider: str, response: httpx.Response) -> BillingError:
    message = f"{provider.title()} rejected the request."
    try:
        body = response.json()
    except ValueError:
        body = {}
    if provider == PROVIDER_STRIPE:
        message = body.get("error", {}).get("message") or message
    else:
        errors = (body.get("errors") or [{}])[0]
        message = errors.get("detail") or errors.get("code") or message
    return BillingError(f"{provider}_error", str(message)[:300], 502)


def _post_json(
    provider: str,
    url: str,
    *,
    headers: dict[str, str],
    data: dict | None = None,
    json_body: dict | None = None,
) -> dict:
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.post(
                url, data=data, json=json_body, headers=headers
            )
    except httpx.HTTPError as exc:
        raise BillingError(
            f"{provider}_unreachable",
            f"{provider.title()} could not be reached. Try again in a moment.",
            502,
        ) from exc
    if response.status_code >= 400:
        raise _provider_error(provider, response)
    try:
        return response.json()
    except ValueError as exc:
        raise BillingError(
            f"{provider}_error",
            f"{provider.title()} returned an unreadable response.",
            502,
        ) from exc


def _get_json(
    provider: str, url: str, *, headers: dict[str, str]
) -> dict:
    try:
        with httpx.Client(timeout=20.0) as client:
            response = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise BillingError(
            f"{provider}_unreachable",
            f"{provider.title()} could not be reached. Try again in a moment.",
            502,
        ) from exc
    if response.status_code >= 400:
        raise _provider_error(provider, response)
    try:
        return response.json()
    except ValueError as exc:
        raise BillingError(
            f"{provider}_error",
            f"{provider.title()} returned an unreadable response.",
            502,
        ) from exc


def _stripe_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.stripe_secret_key}"}


def _stripe_post(
    path: str, payload: dict, *, idempotency_key: str | None = None
) -> dict:
    """POST form data to Stripe and return the parsed response."""
    headers = _stripe_headers()
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key[:255]
    return _post_json(
        PROVIDER_STRIPE,
        f"{STRIPE_API}{path}",
        headers=headers,
        data=payload,
    )


def _stripe_get(path: str) -> dict:
    return _get_json(
        PROVIDER_STRIPE, f"{STRIPE_API}{path}", headers=_stripe_headers()
    )


def _paymongo_headers() -> dict[str, str]:
    token = base64.b64encode(
        f"{settings.paymongo_secret_key}:".encode()
    ).decode()
    return {
        "Authorization": f"Basic {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


def _paymongo_post(
    path: str, body: dict, *, idempotency_key: str | None = None
) -> dict:
    headers = _paymongo_headers()
    if idempotency_key:
        headers["Idempotency-Key"] = idempotency_key[:255]
    return _post_json(
        PROVIDER_PAYMONGO,
        f"{PAYMONGO_API}{path}",
        headers=headers,
        json_body=body,
    )


# ---------------------------------------------------------------------------
# Small normalization helpers
# ---------------------------------------------------------------------------


def _as_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _currency_code(value) -> str:
    return str(value or "").strip().upper()


def _check_payment_matches_order(
    order: CheckoutSession,
    *,
    amount_cents: int | None,
    currency: str | None,
) -> None:
    """Refuse to grant access when a signed event reports a different total."""
    if amount_cents is not None and int(amount_cents) != int(order.amount_cents):
        logger.error(
            "billing amount mismatch order=%s expected=%s paid=%s",
            order.id,
            order.amount_cents,
            amount_cents,
        )
        raise BillingError(
            "payment_amount_mismatch",
            "The paid amount does not match the checkout total.",
            400,
        )
    if (
        currency
        and order.currency
        and _currency_code(currency) != _currency_code(order.currency)
    ):
        logger.error(
            "billing currency mismatch order=%s expected=%s paid=%s",
            order.id,
            order.currency,
            currency,
        )
        raise BillingError(
            "payment_currency_mismatch",
            "The paid currency does not match the checkout currency.",
            400,
        )


def _paymongo_paid_totals(
    resource_attributes: dict,
) -> tuple[int | None, str | None]:
    """Read the paid amount and currency from a PayMongo event resource.

    Checkout Session events carry a ``payments`` list (each entry is a Payment
    resource), while Payment events put ``amount``/``currency`` directly on the
    resource. Checkout sessions without payments can fall back to line items.
    """
    amounts: list[int] = []
    currency: str | None = None
    payments = resource_attributes.get("payments") or []
    if isinstance(payments, list):
        for item in payments:
            if not isinstance(item, dict):
                continue
            attrs = item.get("attributes")
            payment_attrs = attrs if isinstance(attrs, dict) else item
            status = str(payment_attrs.get("status") or "").lower()
            if status in {"failed", "canceled", "cancelled"}:
                continue
            amount = _as_int(payment_attrs.get("amount"))
            if amount is not None:
                amounts.append(amount)
            if currency is None:
                currency = payment_attrs.get("currency")

    if amounts:
        return sum(amounts), _currency_code(currency) or None

    direct_amount = _as_int(resource_attributes.get("amount"))
    if currency is None:
        currency = resource_attributes.get("currency")
    if direct_amount is not None:
        return direct_amount, _currency_code(currency) or None

    line_total = 0
    line_seen = False
    for item in resource_attributes.get("line_items") or []:
        if not isinstance(item, dict):
            continue
        attrs = item.get("attributes")
        line_attrs = attrs if isinstance(attrs, dict) else item
        amount = _as_int(line_attrs.get("amount"))
        if amount is None:
            continue
        quantity = _as_int(line_attrs.get("quantity")) or 1
        line_total += amount * max(1, quantity)
        line_seen = True
        if currency is None:
            currency = line_attrs.get("currency")
    if line_seen:
        return line_total, _currency_code(currency) or None
    return None, _currency_code(currency) or None


# ---------------------------------------------------------------------------
# Prices and customers
# ---------------------------------------------------------------------------


def plan_price(
    db: Session,
    plan: Plan,
    *,
    provider: str | None = None,
    interval: str = "month",
    currency: str | None = None,
) -> PlanPrice:
    """Return (creating when needed) the provider price for a plan."""
    provider = provider or active_provider()
    currency = (currency or settings.billing_currency).upper()
    row = db.scalar(
        select(PlanPrice).where(
            PlanPrice.plan_id == plan.id,
            PlanPrice.provider == provider,
            PlanPrice.interval == interval,
            PlanPrice.currency == currency,
        )
    )
    if row is None:
        row = PlanPrice(
            plan_id=plan.id,
            provider=provider,
            interval=interval,
            currency=currency,
            amount_cents=plan.price_cents,
            active=True,
        )
        db.add(row)
        db.flush()
    return row


def _billing_customer(
    db: Session, user: User, provider: str, provider_customer_id: str
) -> BillingCustomer:
    row = db.scalar(
        select(BillingCustomer).where(
            BillingCustomer.user_id == user.id,
            BillingCustomer.provider == provider,
        )
    )
    if row is None:
        row = BillingCustomer(
            user_id=user.id,
            provider=provider,
            provider_customer_id=provider_customer_id[:255],
        )
        db.add(row)
    else:
        row.provider_customer_id = provider_customer_id[:255]
    db.flush()
    return row


def _billing_customer_id(
    db: Session, user: User, provider: str
) -> str | None:
    row = db.scalar(
        select(BillingCustomer).where(
            BillingCustomer.user_id == user.id,
            BillingCustomer.provider == provider,
        )
    )
    return row.provider_customer_id if row else None


# ---------------------------------------------------------------------------
# Checkout
# ---------------------------------------------------------------------------


def _stripe_checkout(
    db: Session,
    user: User,
    plan: Plan,
    *,
    method: str,
    interval: str,
) -> dict:
    if not stripe_configured():
        raise BillingError(
            "billing_disabled",
            "Card payments are not enabled yet. Choose an e-wallet pass instead.",
            503,
        )
    if not plan.active or plan.price_cents <= 0:
        raise BillingError(
            "plan_unavailable",
            "That plan is not available for online purchase.",
            400,
        )

    price = plan_price(
        db, plan, provider=PROVIDER_STRIPE, interval=interval
    )
    access_days = max(1, int(settings.billing_access_days))
    subscription_mode = method in CARD_METHODS
    success_url, cancel_url = _checkout_urls()

    subscription: Subscription | None = None
    if subscription_mode:
        subscription = Subscription(
            user_id=user.id,
            plan_id=plan.id,
            provider=PROVIDER_STRIPE,
            status="incomplete",
        )
        db.add(subscription)
        db.flush()

    order = CheckoutSession(
        user_id=user.id,
        plan_id=plan.id,
        provider=PROVIDER_STRIPE,
        mode="subscription" if subscription_mode else "payment",
        plan_price_id=price.id,
        subscription_id=subscription.id if subscription else None,
        payment_method=method,
        status="pending",
        amount_cents=price.amount_cents,
        currency=price.currency,
        access_days=access_days,
    )
    db.add(order)
    db.flush()

    payload = {
        "success_url": success_url,
        "cancel_url": cancel_url,
        "customer_email": user.email,
        "client_reference_id": str(order.id),
        "line_items[0][quantity]": "1",
        "line_items[0][price_data][currency]": price.currency.lower(),
        "line_items[0][price_data][unit_amount]": str(price.amount_cents),
        "line_items[0][price_data][product_data][name]": (
            f"PaLaro {plan.name}"
        ),
        "metadata[palaro_checkout_id]": str(order.id),
        "metadata[palaro_user_id]": str(user.id),
        "metadata[palaro_plan_key]": plan.key,
    }
    if subscription_mode:
        payload["mode"] = "subscription"
        payload["line_items[0][price_data][recurring][interval]"] = interval
        payload["line_items[0][price_data][product_data][description]"] = (
            "Monthly subscription. Cancel anytime; access continues to the "
            "end of the paid period."
        )
        payload["subscription_data[metadata][palaro_user_id]"] = str(user.id)
        payload["subscription_data[metadata][palaro_plan_key]"] = plan.key
        payload["subscription_data[metadata][palaro_checkout_id]"] = str(
            order.id
        )
    else:
        payload["mode"] = "payment"
        payload["line_items[0][price_data][product_data][description]"] = (
            f"One-time {access_days}-day access pass. Does not auto-renew."
        )

    try:
        session = _stripe_post("/v1/checkout/sessions", payload)
    except BillingError:
        order.status = "failed"
        if subscription is not None:
            subscription.status = "canceled"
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
    if subscription is not None and session.get("subscription"):
        subscription.provider_subscription_id = str(
            session["subscription"]
        )[:255]
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_checkout_started",
        details={
            "plan": plan.key,
            "provider": PROVIDER_STRIPE,
            "mode": order.mode,
            "amount_cents": order.amount_cents,
            "currency": order.currency,
        },
    )
    db.commit()
    return {
        "checkout_url": checkout_url,
        "session_id": session_id,
        "provider": PROVIDER_STRIPE,
        "mode": order.mode,
        "plan_key": plan.key,
        "amount_cents": order.amount_cents,
        "currency": order.currency,
        "access_days": access_days,
    }


def _paymongo_checkout(
    db: Session,
    user: User,
    plan: Plan,
    *,
    method: str,
    interval: str,
) -> dict:
    if not paymongo_configured():
        raise BillingError(
            "billing_disabled",
            "E-wallet payments are not enabled yet. Pay by card instead.",
            503,
        )
    if not plan.active or plan.price_cents <= 0:
        raise BillingError(
            "plan_unavailable",
            "That plan is not available for online purchase.",
            400,
        )
    if method not in EWALLET_METHODS:
        raise BillingError(
            "unsupported_method",
            "That payment method is not available.",
            400,
        )
    payment_type = "qrph" if method in {"qrph", "qr_ph"} else method
    price = plan_price(
        db, plan, provider=PROVIDER_PAYMONGO, interval=interval
    )
    access_days = max(1, int(settings.billing_access_days))
    success_url, cancel_url = _checkout_urls()

    order = CheckoutSession(
        user_id=user.id,
        plan_id=plan.id,
        provider=PROVIDER_PAYMONGO,
        mode="payment",
        plan_price_id=price.id,
        payment_method=payment_type,
        status="pending",
        amount_cents=price.amount_cents,
        currency=price.currency,
        access_days=access_days,
    )
    db.add(order)
    db.flush()

    body = {
        "data": {
            "attributes": {
                "send_email_receipt": True,
                "show_description": True,
                "show_line_items": True,
                "description": (
                    f"PaLaro {plan.name} — {access_days}-day access pass"
                ),
                "reference_number": f"palaro-{order.id}",
                "line_items": [
                    {
                        "currency": price.currency,
                        "amount": price.amount_cents,
                        "name": f"PaLaro {plan.name}",
                        "quantity": 1,
                        "description": (
                            f"One-time {access_days}-day access. "
                            "Does not auto-renew."
                        ),
                    }
                ],
                "payment_method_types": [payment_type],
                "success_url": success_url,
                "cancel_url": cancel_url,
                "metadata": {
                    "palaro_checkout_id": str(order.id),
                    "palaro_user_id": str(user.id),
                    "palaro_plan_key": plan.key,
                },
            }
        }
    }
    try:
        response = _paymongo_post("/v1/checkout_sessions", body)
    except BillingError:
        order.status = "failed"
        db.commit()
        raise

    data = response.get("data") or {}
    attributes = data.get("attributes") or {}
    session_id = data.get("id")
    checkout_url = attributes.get("checkout_url")
    if not session_id or not checkout_url:
        order.status = "failed"
        db.commit()
        raise BillingError(
            "paymongo_error",
            "PayMongo did not return a checkout URL.",
            502,
        )
    order.stripe_session_id = str(session_id)[:255]
    order.status = "open"
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_checkout_started",
        details={
            "plan": plan.key,
            "provider": PROVIDER_PAYMONGO,
            "method": payment_type,
            "amount_cents": order.amount_cents,
            "currency": order.currency,
        },
    )
    db.commit()
    return {
        "checkout_url": checkout_url,
        "session_id": session_id,
        "provider": PROVIDER_PAYMONGO,
        "mode": "payment",
        "plan_key": plan.key,
        "amount_cents": order.amount_cents,
        "currency": order.currency,
        "access_days": access_days,
    }


def create_checkout(
    db: Session,
    user: User,
    plan: Plan,
    *,
    method: str = "card",
    interval: str = "month",
) -> dict:
    """Create a checkout with the right provider for the chosen method."""
    method = (method or "card").strip().lower()
    if interval != "month":
        # Only monthly plans are priced and tracked consistently in
        # entitlements/MRR today. Reject annual rather than charging a yearly
        # recurring price at the monthly amount.
        raise BillingError(
            "invalid_interval",
            "Only monthly billing is available.",
            400,
        )
    if method in CARD_METHODS and stripe_configured():
        return _stripe_checkout(
            db, user, plan, method=method, interval=interval
        )
    if method in EWALLET_METHODS and paymongo_configured():
        return _paymongo_checkout(
            db, user, plan, method=method, interval=interval
        )
    if method in CARD_METHODS and paymongo_configured():
        # PayMongo also accepts cards; use it as a one-time pass fallback.
        return _paymongo_checkout(
            db, user, plan, method="card", interval=interval
        )
    if stripe_configured():
        return _stripe_checkout(
            db, user, plan, method=method, interval=interval
        )
    raise BillingError(
        "billing_disabled",
        "Online billing is not enabled. Contact support to renew.",
        503,
    )


# ---------------------------------------------------------------------------
# Webhook verification
# ---------------------------------------------------------------------------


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


def verify_paymongo_webhook(
    payload: bytes, signature_header: str | None
) -> dict:
    """Validate a PayMongo signature (``t=..,te=..,li=..``)."""
    if not settings.paymongo_webhook_secret:
        raise BillingError(
            "billing_disabled", "PayMongo webhooks are not configured.", 503
        )
    if not signature_header:
        raise BillingError(
            "invalid_signature", "Missing PayMongo signature.", 400
        )
    parts: dict[str, str] = {}
    for chunk in signature_header.split(","):
        key, separator, value = chunk.strip().partition("=")
        if separator:
            parts[key] = value
    timestamp = parts.get("t")
    signature = parts.get("li") or parts.get("te")
    if not timestamp or not signature:
        raise BillingError(
            "invalid_signature", "Malformed PayMongo signature.", 400
        )
    try:
        signed_at = int(timestamp)
    except ValueError as exc:
        raise BillingError(
            "invalid_signature", "Malformed PayMongo timestamp.", 400
        ) from exc
    if abs(time.time() - signed_at) > SIGNATURE_TOLERANCE_SECONDS:
        raise BillingError(
            "invalid_signature", "The PayMongo signature has expired.", 400
        )
    expected = hmac.new(
        settings.paymongo_webhook_secret.encode(),
        f"{timestamp}.".encode() + payload,
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise BillingError(
            "invalid_signature", "The PayMongo signature is invalid.", 400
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


# ---------------------------------------------------------------------------
# Entitlements
# ---------------------------------------------------------------------------


def _grant_period(
    db: Session,
    user: User,
    plan: Plan,
    *,
    starts_at: datetime,
    ends_at: datetime,
    source: str,
    amount_cents: int,
    currency: str,
    payment_reference: str | None = None,
    subscription_id: int | None = None,
    invoice_id: int | None = None,
    notes: str = "",
) -> Entitlement:
    entitlement = Entitlement(
        user_id=user.id,
        plan_id=plan.id,
        starts_at=starts_at,
        ends_at=ends_at,
        source=source,
        subscription_id=subscription_id,
        invoice_id=invoice_id,
        amount_paid_cents=amount_cents,
        payment_reference=(payment_reference or "")[:120] or None,
        notes=notes[:500],
    )
    db.add(entitlement)
    return entitlement


def _extend_pass(
    db: Session,
    order: CheckoutSession,
    *,
    provider_payment_id: str | None,
    method: str | None,
    event_type: str,
) -> bool:
    """Grant a one-time pass exactly once for a checkout."""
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

    order_id = order.id
    now = datetime.now(UTC)
    current = ensure_utc(user.access_expires_at)
    base = current if current is not None and current > now else now
    ends_at = base + timedelta(days=max(1, order.access_days))

    try:
        order.status = "paid"
        order.completed_at = now
        order.payment_reference = (
            provider_payment_id or order.stripe_session_id or ""
        )[:120] or None
        user.plan_id = plan.id
        if (
            user.access_starts_at is None
            or ensure_utc(user.access_starts_at) > now
        ):
            user.access_starts_at = now
        user.access_expires_at = ends_at
        if user.status == "pending" and user.password_hash:
            user.status = "active"

        invoice = Invoice(
            user_id=user.id,
            provider=order.provider,
            provider_invoice_id=(
                f"{order.provider}:{order.stripe_session_id or order_id}"
            )[:255],
            status="paid",
            currency=order.currency,
            subtotal_cents=order.amount_cents,
            total_cents=order.amount_cents,
            amount_paid_cents=order.amount_cents,
            period_start=now,
            period_end=ends_at,
            paid_at=now,
        )
        db.add(invoice)
        db.flush()
        payment = Payment(
            user_id=user.id,
            invoice_id=invoice.id,
            provider=order.provider,
            provider_payment_id=(
                provider_payment_id or order.stripe_session_id
            ),
            method=method or order.payment_method,
            amount_cents=order.amount_cents,
            currency=order.currency,
            status="paid",
            paid_at=now,
        )
        db.add(payment)
        db.flush()
        invoice.number = f"PLR-{invoice.id:06d}"
        _grant_period(
            db,
            user,
            plan,
            starts_at=now,
            ends_at=ends_at,
            source=order.provider,
            amount_cents=order.amount_cents,
            currency=order.currency,
            payment_reference=order.payment_reference,
            invoice_id=invoice.id,
            notes=f"{order.provider} checkout {order.stripe_session_id or order.id}",
        )
        record_audit(
            db,
            actor_user_id=user.id,
            target_user_id=user.id,
            action="billing_access_granted",
            details={
                "plan": plan.key,
                "provider": order.provider,
                "method": method or order.payment_method,
                "amount_cents": order.amount_cents,
                "currency": order.currency,
                "access_days": order.access_days,
                "event": event_type,
            },
        )
        db.commit()
    except IntegrityError:
        # A concurrent delivery won the race and already created the invoice
        # or payment row for this checkout. Roll back and treat it as a no-op.
        db.rollback()
        logger.info(
            "duplicate pass grant ignored order=%s payment=%s",
            order_id,
            provider_payment_id,
        )
        return False
    return True


def _subscription_period_end(subscription_object: dict) -> datetime | None:
    """Read the current period end across Stripe API versions."""
    raw = subscription_object.get("current_period_end")
    if raw is None:
        items = (subscription_object.get("items") or {}).get("data") or []
        if items:
            raw = items[0].get("current_period_end")
    if raw is None:
        return None
    try:
        return datetime.fromtimestamp(int(raw), tz=UTC)
    except (TypeError, ValueError):
        return None


def _sync_subscription(
    db: Session,
    subscription: Subscription,
    subscription_object: dict,
    *,
    event_type: str,
) -> None:
    """Apply a Stripe subscription object to the local record and access."""
    status = str(subscription_object.get("status") or "").lower()
    if status:
        subscription.status = status
    if subscription_object.get("customer"):
        subscription.provider_customer_id = str(
            subscription_object["customer"]
        )[:255]
    period_end = _subscription_period_end(subscription_object)
    if period_end is not None:
        subscription.current_period_end = period_end
    start_raw = subscription_object.get("start_date") or subscription_object.get(
        "start"
    )
    if start_raw:
        try:
            subscription.current_period_start = datetime.fromtimestamp(
                int(start_raw), tz=UTC
            )
        except (TypeError, ValueError):
            pass
    subscription.cancel_at_period_end = bool(
        subscription_object.get("cancel_at_period_end")
    )
    if subscription_object.get("canceled_at"):
        try:
            subscription.canceled_at = datetime.fromtimestamp(
                int(subscription_object["canceled_at"]), tz=UTC
            )
        except (TypeError, ValueError):
            pass
    if status in {"canceled", "incomplete_expired"}:
        subscription.ended_at = subscription.ended_at or datetime.now(UTC)

    user = db.get(User, subscription.user_id)
    plan = (
        db.get(Plan, subscription.plan_id)
        if subscription.plan_id
        else (user.plan if user else None)
    )
    if user is None or plan is None:
        db.commit()
        return

    if subscription.status in ACTIVE_STATUSES | PAST_DUE_STATUSES:
        user.plan_id = plan.id
        if user.status in {"pending", "pending_verification"} and user.password_hash:
            user.status = "active"
        ends_at = subscription.current_period_end
        current = ensure_utc(user.access_expires_at)
        if ends_at is not None:
            # Never shorten access that a separate pass already paid for.
            if current is None or ends_at > current:
                user.access_expires_at = ends_at
            if user.access_starts_at is None:
                user.access_starts_at = subscription.current_period_start or (
                    datetime.now(UTC)
                )
        if subscription.status == "active":
            _ensure_subscription_entitlement(
                db, user, plan, subscription, event_type
            )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_subscription_synced",
        details={
            "status": subscription.status,
            "plan": plan.key,
            "cancel_at_period_end": subscription.cancel_at_period_end,
            "event": event_type,
        },
    )
    db.commit()


def _ensure_subscription_entitlement(
    db: Session,
    user: User,
    plan: Plan,
    subscription: Subscription,
    event_type: str,
) -> None:
    """Record one entitlement row per paid subscription period."""
    period_end = subscription.current_period_end
    if period_end is None:
        return
    existing = db.scalar(
        select(Entitlement).where(
            Entitlement.subscription_id == subscription.id,
            Entitlement.ends_at == period_end,
        )
    )
    if existing is not None:
        return
    price = db.scalar(
        select(PlanPrice).where(
            PlanPrice.plan_id == plan.id,
            PlanPrice.provider == subscription.provider,
            PlanPrice.interval == "month",
        )
    )
    amount = price.amount_cents if price else plan.price_cents
    _grant_period(
        db,
        user,
        plan,
        starts_at=subscription.current_period_start or datetime.now(UTC),
        ends_at=period_end,
        source=subscription.provider,
        amount_cents=amount,
        currency=price.currency if price else settings.billing_currency,
        payment_reference=subscription.provider_subscription_id,
        subscription_id=subscription.id,
        notes=(
            f"Subscription "
            f"{subscription.provider_subscription_id or subscription.id} "
            f"({event_type})"
        ),
    )


def _lock_checkout_by_session(
    db: Session,
    *,
    provider: str,
    session_id: str,
) -> CheckoutSession | None:
    return db.scalar(
        select(CheckoutSession)
        .where(
            CheckoutSession.provider == provider,
            CheckoutSession.stripe_session_id == session_id,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _apply_stripe_refund_object(
    db: Session,
    obj: dict,
    *,
    fallback_status: str = "",
) -> bool:
    """Apply a Stripe refund object (from refund.* or charge.refunded)."""
    remote_id = obj.get("id")
    if not remote_id:
        return False
    refund = db.scalar(
        select(Refund)
        .where(
            Refund.provider == PROVIDER_STRIPE,
            Refund.provider_refund_id == str(remote_id),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund is None:
        # A fast refund.* event can arrive while the provider HTTP response
        # creating the refund is still in flight. We tagged the refund with
        # palaro_refund_id metadata, so fall back to that local row id.
        metadata = obj.get("metadata") or {}
        local_id = metadata.get("palaro_refund_id")
        if isinstance(local_id, str) and local_id.isdigit():
            refund = db.scalar(
                select(Refund)
                .where(
                    Refund.id == int(local_id),
                    Refund.provider == PROVIDER_STRIPE,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
    if refund is None:
        return False
    raw_status = str(obj.get("status") or fallback_status or "pending")
    amount = _as_int(obj.get("amount"))
    if amount is not None and amount != refund.amount_cents:
        logger.warning(
            "refund amount webhook mismatch refund=%s expected=%s got=%s",
            refund.id,
            refund.amount_cents,
            amount,
        )
    return _settle_refund(
        db, refund, raw_status, provider_refund_id=str(remote_id)
    )


def _apply_stripe_event(db: Session, event: dict) -> WebhookOutcome:
    event_type = str(event.get("type") or "")
    data = event.get("data") or {}
    obj = data.get("object") or {}
    if not isinstance(obj, dict):
        return WebhookOutcome.IGNORED

    if event_type in {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }:
        session_id = obj.get("id")
        if not session_id:
            return WebhookOutcome.IGNORED
        order = _lock_checkout_by_session(
            db, provider=PROVIDER_STRIPE, session_id=str(session_id)
        )
        if order is None:
            raise _retryable(
                "checkout_not_found",
                "The Stripe checkout session is not known yet.",
            )
        reference = obj.get("client_reference_id")
        if reference and str(reference) != str(order.id):
            raise BillingError(
                "checkout_reference_mismatch",
                "The checkout reference does not match the local order.",
                400,
            )
        payment_status = obj.get("payment_status")
        if event_type == "checkout.session.completed" and payment_status not in (
            None,
            "paid",
            "no_payment_required",
        ):
            return WebhookOutcome.IGNORED
        amount = _as_int(obj.get("amount_total"))
        if amount is None:
            amount = _as_int(obj.get("amount_subtotal"))
        _check_payment_matches_order(
            order, amount_cents=amount, currency=obj.get("currency")
        )
        if order.mode == "subscription":
            if order.status == "paid":
                return WebhookOutcome.IGNORED
            subscription = (
                db.get(Subscription, order.subscription_id)
                if order.subscription_id
                else None
            )
            if subscription is None:
                raise _retryable(
                    "subscription_not_found",
                    "The local subscription for this checkout is missing.",
                )
            if obj.get("subscription"):
                subscription.provider_subscription_id = str(
                    obj["subscription"]
                )[:255]
            if obj.get("customer"):
                subscription.provider_customer_id = str(
                    obj["customer"]
                )[:255]
                user = db.get(User, order.user_id)
                if user is not None:
                    _billing_customer(
                        db, user, PROVIDER_STRIPE, str(obj["customer"])
                    )
            order.status = "paid"
            order.completed_at = datetime.now(UTC)
            # The subscription.* events carry the period; mark the order paid
            # and let them extend access. Keep the order update in the same
            # transaction as any subscription sync so a failure is retryable.
            if subscription.provider_subscription_id:
                try:
                    remote = _stripe_get(
                        f"/v1/subscriptions/{subscription.provider_subscription_id}"
                    )
                except BillingError:
                    logger.exception(
                        "could not fetch subscription %s during checkout sync",
                        subscription.provider_subscription_id,
                    )
                    remote = None
                if remote:
                    _sync_subscription(
                        db, subscription, remote, event_type=event_type
                    )
                    return WebhookOutcome.APPLIED
            db.commit()
            return WebhookOutcome.APPLIED
        return (
            WebhookOutcome.APPLIED
            if _extend_pass(
                db,
                order,
                provider_payment_id=obj.get("payment_intent"),
                method=(obj.get("payment_method_types") or [None])[0],
                event_type=event_type,
            )
            else WebhookOutcome.IGNORED
        )

    if event_type in {
        "checkout.session.async_payment_failed",
        "checkout.session.expired",
    }:
        session_id = obj.get("id")
        if not session_id:
            return WebhookOutcome.IGNORED
        order = _lock_checkout_by_session(
            db, provider=PROVIDER_STRIPE, session_id=str(session_id)
        )
        if order is None:
            raise _retryable(
                "checkout_not_found",
                "The Stripe checkout session is not known yet.",
            )
        if order.status == "paid":
            return WebhookOutcome.IGNORED
        order.status = (
            "expired"
            if event_type == "checkout.session.expired"
            else "failed"
        )
        db.commit()
        return WebhookOutcome.APPLIED

    if event_type in {
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
        "customer.subscription.paused",
        "customer.subscription.resumed",
    }:
        remote_id = obj.get("id")
        if not remote_id:
            return WebhookOutcome.IGNORED
        subscription = db.scalar(
            select(Subscription)
            .where(
                Subscription.provider == PROVIDER_STRIPE,
                Subscription.provider_subscription_id == str(remote_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if subscription is None:
            metadata = obj.get("metadata") or {}
            checkout_id = metadata.get("palaro_checkout_id")
            order = (
                db.get(CheckoutSession, int(checkout_id))
                if checkout_id and str(checkout_id).isdigit()
                else None
            )
            subscription = (
                db.get(Subscription, order.subscription_id)
                if order is not None and order.subscription_id
                else None
            )
            if subscription is None:
                raise _retryable(
                    "subscription_not_found",
                    "The Stripe subscription is not known yet.",
                )
            subscription.provider_subscription_id = str(remote_id)[:255]
        _sync_subscription(db, subscription, obj, event_type=event_type)
        return WebhookOutcome.APPLIED

    if event_type in {"invoice.paid", "invoice.payment_succeeded"}:
        remote_id = obj.get("subscription")
        if not remote_id:
            return WebhookOutcome.IGNORED
        subscription = db.scalar(
            select(Subscription)
            .where(
                Subscription.provider == PROVIDER_STRIPE,
                Subscription.provider_subscription_id == str(remote_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if subscription is None:
            raise _retryable(
                "subscription_not_found",
                "The Stripe subscription for this invoice is not known yet.",
            )
        _upsert_invoice(db, subscription, obj, status="paid")
        return WebhookOutcome.APPLIED

    if event_type == "invoice.payment_failed":
        remote_id = obj.get("subscription")
        if not remote_id:
            return WebhookOutcome.IGNORED
        subscription = db.scalar(
            select(Subscription)
            .where(
                Subscription.provider == PROVIDER_STRIPE,
                Subscription.provider_subscription_id == str(remote_id),
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if subscription is None:
            raise _retryable(
                "subscription_not_found",
                "The Stripe subscription for this invoice is not known yet.",
            )
        subscription.status = "past_due"
        _upsert_invoice(db, subscription, obj, status="open")
        db.commit()
        return WebhookOutcome.APPLIED

    if event_type in {"refund.created", "refund.updated", "refund.failed"}:
        fallback = "failed" if event_type == "refund.failed" else "pending"
        changed = _apply_stripe_refund_object(
            db, obj, fallback_status=fallback
        )
        return WebhookOutcome.APPLIED if changed else WebhookOutcome.IGNORED

    if event_type == "charge.refunded":
        entries = (obj.get("refunds") or {}).get("data") or []
        changed_any = False
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            if _apply_stripe_refund_object(
                db, entry, fallback_status="succeeded"
            ):
                changed_any = True
        return (
            WebhookOutcome.APPLIED if changed_any else WebhookOutcome.IGNORED
        )

    return WebhookOutcome.IGNORED


def _upsert_invoice(
    db: Session,
    subscription: Subscription,
    obj: dict,
    *,
    status: str,
) -> Invoice:
    provider_invoice_id = str(obj.get("id") or "")[:255] or None
    invoice = None
    if provider_invoice_id:
        invoice = db.scalar(
            select(Invoice).where(
                Invoice.provider == PROVIDER_STRIPE,
                Invoice.provider_invoice_id == provider_invoice_id,
            )
        )
    if invoice is None:
        invoice = Invoice(
            user_id=subscription.user_id,
            subscription_id=subscription.id,
            provider=PROVIDER_STRIPE,
            provider_invoice_id=provider_invoice_id,
            currency=str(obj.get("currency") or "php").upper(),
        )
        db.add(invoice)
        db.flush()
        invoice.number = f"PLR-{invoice.id:06d}"
    invoice.status = status
    invoice.subtotal_cents = int(obj.get("subtotal") or 0)
    invoice.tax_cents = int(obj.get("tax") or 0)
    invoice.total_cents = int(obj.get("total") or 0)
    invoice.amount_paid_cents = int(obj.get("amount_paid") or 0)
    invoice.hosted_url = obj.get("hosted_invoice_url")
    invoice.pdf_url = obj.get("invoice_pdf")
    if status == "paid":
        invoice.paid_at = datetime.now(UTC)
        period = ((obj.get("lines") or {}).get("data") or [{}])[0].get(
            "period"
        ) or {}
        raw_end = period.get("end")
        if raw_end:
            try:
                invoice.period_end = datetime.fromtimestamp(
                    int(raw_end), tz=UTC
                )
            except (TypeError, ValueError):
                pass
        if invoice.period_end and subscription.current_period_end != invoice.period_end:
            subscription.current_period_end = invoice.period_end
        _ensure_subscription_entitlement(
            db,
            db.get(User, subscription.user_id),
            db.get(Plan, subscription.plan_id),
            subscription,
            "invoice.paid",
        )
        _record_subscription_payment(db, subscription, invoice, obj)
    db.commit()
    return invoice


def _record_subscription_payment(
    db: Session,
    subscription: Subscription,
    invoice: Invoice,
    obj: dict,
) -> Payment | None:
    """Mirror a paid subscription invoice into the payments ledger.

    Cards only create Payment rows for one-time passes in ``_extend_pass``.
    Subscription revenue, refunds, and the admin revenue view all read the
    payments table, so recurring invoices need a row too. The invoice's
    payment intent is already the provider's stable identifier.
    """
    amount = int(obj.get("amount_paid") or obj.get("total") or 0)
    if amount <= 0:
        return None
    raw_reference = (
        obj.get("payment_intent") or obj.get("charge") or obj.get("id") or ""
    )
    if isinstance(raw_reference, dict):
        raw_reference = raw_reference.get("id") or ""
    reference = str(raw_reference)[:255]
    if not reference:
        return None

    payment = db.scalar(
        select(Payment).where(
            Payment.provider == PROVIDER_STRIPE,
            Payment.provider_payment_id == reference,
        )
    )
    if payment is None:
        payment = Payment(
            user_id=subscription.user_id,
            provider=PROVIDER_STRIPE,
            provider_payment_id=reference,
        )
        db.add(payment)

    paid_at = None
    transitions = obj.get("status_transitions") or {}
    raw_paid_at = transitions.get("paid_at")
    if raw_paid_at:
        try:
            paid_at = datetime.fromtimestamp(int(raw_paid_at), tz=UTC)
        except (TypeError, ValueError):
            paid_at = None

    payment.invoice_id = invoice.id
    payment.method = "card"
    payment.amount_cents = amount
    payment.currency = str(obj.get("currency") or invoice.currency or "PHP").upper()
    payment.status = "paid"
    payment.paid_at = paid_at or datetime.now(UTC)
    db.flush()
    return payment


def _find_paymongo_order(
    db: Session,
    resource_attributes: dict,
    resource_id: str,
) -> CheckoutSession | None:
    metadata = resource_attributes.get("metadata") or {}
    checkout_id = metadata.get("palaro_checkout_id")
    if checkout_id and str(checkout_id).isdigit():
        order = db.scalar(
            select(CheckoutSession)
            .where(
                CheckoutSession.id == int(checkout_id),
                CheckoutSession.provider == PROVIDER_PAYMONGO,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if order is not None:
            return order
    return db.scalar(
        select(CheckoutSession)
        .where(
            CheckoutSession.provider == PROVIDER_PAYMONGO,
            CheckoutSession.stripe_session_id == str(resource_id),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def _paymongo_payment_known(db: Session, resource_id: str) -> bool:
    if not resource_id:
        return False
    return (
        db.scalar(
            select(Payment.id).where(
                Payment.provider == PROVIDER_PAYMONGO,
                Payment.provider_payment_id == str(resource_id),
            )
        )
        is not None
    )


def _apply_paymongo_event(db: Session, event: dict) -> WebhookOutcome:
    data = event.get("data") or {}
    attributes = data.get("attributes") or {}
    event_type = str(attributes.get("type") or event.get("type") or "")
    resource = (attributes.get("data") or {}) if attributes else {}
    if not isinstance(resource, dict):
        resource = {}
    resource_id = resource.get("id")
    resource_attributes = resource.get("attributes") or {}
    if not isinstance(resource_attributes, dict):
        resource_attributes = {}
    if not event_type:
        return WebhookOutcome.IGNORED

    if event_type in {
        "checkout_session.payment.paid",
        "payment.paid",
    }:
        if not resource_id:
            raise BillingError(
                "invalid_payload",
                "The PayMongo event has no resource id.",
                400,
            )
        order = _find_paymongo_order(
            db, resource_attributes, str(resource_id)
        )
        if order is None:
            # PayMongo can send both a checkout_session.payment.paid and a
            # payment.paid notification for the same payment. The second one
            # carries the payment id, not the checkout id; if we already
            # recorded that payment, this is a safe no-op rather than a
            # retryable unknown reference.
            if _paymongo_payment_known(db, str(resource_id)):
                return WebhookOutcome.IGNORED
            raise _retryable(
                "checkout_not_found",
                "The PayMongo checkout session is not known yet.",
            )
        paid_amount, currency = _paymongo_paid_totals(resource_attributes)
        _check_payment_matches_order(
            order, amount_cents=paid_amount, currency=currency
        )
        payments = resource_attributes.get("payments") or []
        payment_id = None
        method = order.payment_method
        if payments and isinstance(payments[0], dict):
            first = payments[0]
            payment_id = first.get("id")
            source = ((first.get("attributes") or {}).get("source") or {})
            if isinstance(source, dict):
                method = source.get("type") or method
        elif event_type == "payment.paid":
            payment_id = str(resource_id)
            source = resource_attributes.get("source") or {}
            if isinstance(source, dict):
                method = source.get("type") or method
        return (
            WebhookOutcome.APPLIED
            if _extend_pass(
                db,
                order,
                provider_payment_id=payment_id or str(resource_id),
                method=method,
                event_type=event_type,
            )
            else WebhookOutcome.IGNORED
        )

    if event_type in {
        "checkout_session.payment.failed",
        "payment.failed",
    }:
        if not resource_id:
            raise BillingError(
                "invalid_payload",
                "The PayMongo event has no resource id.",
                400,
            )
        order = _find_paymongo_order(
            db, resource_attributes, str(resource_id)
        )
        if order is None:
            if _paymongo_payment_known(db, str(resource_id)):
                return WebhookOutcome.IGNORED
            raise _retryable(
                "checkout_not_found",
                "The PayMongo checkout session is not known yet.",
            )
        if order.status == "paid":
            return WebhookOutcome.IGNORED
        order.status = "failed"
        order.failure_reason = str(
            resource_attributes.get("failure_reason") or ""
        )[:500]
        db.commit()
        return WebhookOutcome.APPLIED

    if event_type.startswith("refund.") or event_type == "payment.refunded":
        if not resource_id:
            return WebhookOutcome.IGNORED
        refund = _find_paymongo_refund(
            db, event_type, str(resource_id), resource_attributes
        )
        if refund is None:
            return WebhookOutcome.IGNORED
        raw_status = str(resource_attributes.get("status") or "").lower()
        if not raw_status:
            suffix = event_type.rsplit(".", 1)[-1]
            if suffix in {"pending", "succeeded", "failed"}:
                raw_status = suffix
            elif suffix in {"refunded", "created", "updated"}:
                raw_status = (
                    "succeeded" if suffix == "refunded" else "pending"
                )
            else:
                raw_status = "pending"
        amount = _as_int(resource_attributes.get("amount"))
        if amount is not None and amount != refund.amount_cents:
            logger.warning(
                "paymongo refund amount mismatch refund=%s expected=%s got=%s",
                refund.id,
                refund.amount_cents,
                amount,
            )
        # For payment.refunded the resource id is the payment id, not the
        # refund id; only overwrite provider_refund_id with a refund resource.
        provider_refund_id = (
            str(resource_id) if event_type != "payment.refunded" else None
        )
        changed = _settle_refund(
            db,
            refund,
            raw_status,
            provider_refund_id=provider_refund_id,
        )
        return WebhookOutcome.APPLIED if changed else WebhookOutcome.IGNORED

    return WebhookOutcome.IGNORED


def _find_paymongo_refund(
    db: Session,
    event_type: str,
    resource_id: str,
    resource_attributes: dict,
) -> Refund | None:
    """Locate the local refund row referenced by a PayMongo refund event."""
    if event_type != "payment.refunded":
        refund = db.scalar(
            select(Refund)
            .where(
                Refund.provider == PROVIDER_PAYMONGO,
                Refund.provider_refund_id == resource_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if refund is not None:
            return refund

    metadata = resource_attributes.get("metadata") or {}
    local_id = metadata.get("palaro_refund_id")
    if isinstance(local_id, str) and local_id.isdigit():
        refund = db.scalar(
            select(Refund)
            .where(
                Refund.id == int(local_id),
                Refund.provider == PROVIDER_PAYMONGO,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if refund is not None:
            return refund

    # A webhook can race the provider HTTP response creating the refund, so
    # provider_refund_id may not be persisted yet. Fall back to the payment id
    # and amount carried by the event while the local refund is still pending.
    payment_remote_id = resource_attributes.get("payment_id")
    if not payment_remote_id and event_type == "payment.refunded":
        payment_remote_id = resource_id
    if not payment_remote_id:
        return None
    payment = db.scalar(
        select(Payment).where(
            Payment.provider == PROVIDER_PAYMONGO,
            Payment.provider_payment_id == str(payment_remote_id),
        )
    )
    if payment is None:
        return None
    conditions = [
        Refund.provider == PROVIDER_PAYMONGO,
        Refund.payment_id == payment.id,
        Refund.status == "pending",
        Refund.provider_refund_id.is_(None),
    ]
    amount = _as_int(resource_attributes.get("amount"))
    if amount is not None:
        conditions.append(Refund.amount_cents == amount)
    candidates = list(
        db.execute(
            select(Refund)
            .where(*conditions)
            .order_by(Refund.created_at.desc())
            .limit(2)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalars()
    )
    if len(candidates) == 1:
        return candidates[0]
    return None


# ---------------------------------------------------------------------------
# Webhook event log + dispatch
# ---------------------------------------------------------------------------


def _event_identity(provider: str, event: dict) -> tuple[str, str, dict]:
    if provider == PROVIDER_PAYMONGO:
        data = event.get("data") or {}
        event_id = str(data.get("id") or "")
        attributes = data.get("attributes") or {}
        event_type = str(attributes.get("type") or "")
        return event_id, event_type, event
    event_id = str(event.get("id") or "")
    return event_id, str(event.get("type") or ""), event


def apply_event(
    db: Session, event: dict, provider: str = PROVIDER_STRIPE
) -> bool:
    """Store and apply one webhook event, idempotently.

    Returns ``True`` only when the event actually changed billing state.
    Intentionally ignored events are recorded as ``ignored`` (terminal).
    Retryable failures (such as an unknown checkout/subscription reference)
    raise a 5xx ``BillingError`` and leave the record in ``failed`` so the
    provider redelivers it later.
    """
    event_id, event_type, payload = _event_identity(provider, event)
    if not event_id:
        raise BillingError(
            "invalid_payload", "The webhook event has no id.", 400
        )
    event_key = event_id[:255]
    existing = db.scalar(
        select(WebhookEvent)
        .where(
            WebhookEvent.provider == provider,
            WebhookEvent.event_id == event_key,
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if existing is not None and existing.status in {"processed", "ignored"}:
        return False
    if existing is not None and existing.status == "received":
        # Another delivery owns this row right now (or a worker crashed after
        # inserting it). Ask the provider to retry; an admin can replay a stale
        # row from the webhook log.
        raise BillingError(
            "webhook_in_progress",
            "A duplicate webhook delivery is still being processed. Retry shortly.",
            503,
        )
    if existing is None:
        record = WebhookEvent(
            provider=provider,
            event_id=event_key,
            event_type=event_type[:80],
            payload=payload,
            status="received",
            attempts=1,
        )
        db.add(record)
        try:
            db.commit()
        except IntegrityError as exc:
            # Another delivery of the same event was inserted concurrently.
            db.rollback()
            existing = db.scalar(
                select(WebhookEvent)
                .where(
                    WebhookEvent.provider == provider,
                    WebhookEvent.event_id == event_key,
                )
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if existing is not None and existing.status in {
                "processed",
                "ignored",
            }:
                return False
            if existing is not None and existing.status == "failed":
                # A previous attempt failed; allow this delivery to retry.
                record = existing
                record.attempts = (record.attempts or 0) + 1
                record.status = "received"
                record.last_error = ""
                record.processed_at = None
                db.commit()
            else:
                raise BillingError(
                    "webhook_in_progress",
                    "A duplicate webhook delivery is still being processed. Retry shortly.",
                    503,
                ) from exc
    else:
        record = existing
        record.attempts = (record.attempts or 0) + 1
        record.status = "received"
        record.last_error = ""
        record.processed_at = None
        db.commit()

    record_id = record.id
    try:
        if provider == PROVIDER_PAYMONGO:
            outcome = _apply_paymongo_event(db, event)
        else:
            outcome = _apply_stripe_event(db, event)
    except BillingError as exc:
        db.rollback()
        record = db.get(WebhookEvent, record_id)
        if record is not None:
            record.status = "failed"
            record.last_error = f"{exc.code}: {exc.message}"[:500]
            db.commit()
        logger.warning(
            "webhook %s %s rejected: %s", provider, event_type, exc.code
        )
        raise
    except Exception as exc:
        db.rollback()
        record = db.get(WebhookEvent, record_id)
        if record is not None:
            record.status = "failed"
            record.last_error = str(exc)[:500]
            db.commit()
        logger.exception("webhook %s %s failed", provider, event_type)
        raise BillingError(
            "webhook_failed", "The webhook could not be applied.", 500
        ) from exc

    record = db.get(WebhookEvent, record_id)
    if record is not None:
        record.status = (
            "processed" if outcome == WebhookOutcome.APPLIED else "ignored"
        )
        record.processed_at = datetime.now(UTC)
        record.last_error = ""
        db.commit()
    return outcome == WebhookOutcome.APPLIED


# ---------------------------------------------------------------------------
# Subscription management
# ---------------------------------------------------------------------------


def current_subscription(db: Session, user: User) -> Subscription | None:
    return db.scalar(
        select(Subscription)
        .where(
            Subscription.user_id == user.id,
            Subscription.status.in_(
                ("active", "trialing", "past_due", "incomplete", "paused")
            ),
        )
        .order_by(Subscription.created_at.desc())
    )


def cancel_subscription(
    db: Session, user: User, subscription: Subscription
) -> dict:
    if subscription.provider == PROVIDER_STRIPE and subscription.provider_subscription_id:
        _stripe_post(
            f"/v1/subscriptions/{subscription.provider_subscription_id}",
            {"cancel_at_period_end": "true"},
        )
    subscription.cancel_at_period_end = True
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_subscription_canceled",
        details={"provider": subscription.provider},
    )
    db.commit()
    return {
        "status": "cancel_scheduled",
        "cancel_at_period_end": True,
        "access_expires_at": ensure_utc(user.access_expires_at),
    }


def resume_subscription(
    db: Session, user: User, subscription: Subscription
) -> dict:
    if subscription.status in {"canceled", "incomplete_expired"}:
        raise BillingError(
            "subscription_ended",
            "This subscription has ended. Start a new one from the plans list.",
            400,
        )
    if subscription.provider == PROVIDER_STRIPE and subscription.provider_subscription_id:
        _stripe_post(
            f"/v1/subscriptions/{subscription.provider_subscription_id}",
            {"cancel_at_period_end": "false"},
        )
    subscription.cancel_at_period_end = False
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="billing_subscription_resumed",
        details={"provider": subscription.provider},
    )
    db.commit()
    return {"status": "active", "cancel_at_period_end": False}


def billing_portal_url(db: Session, user: User) -> str:
    """Return a hosted management URL, or the in-app billing page."""
    subscription = current_subscription(db, user)
    fallback = f"{settings.public_app_url.rstrip('/')}/account?tab=billing"
    if (
        subscription is None
        or subscription.provider != PROVIDER_STRIPE
        or not stripe_configured()
    ):
        return fallback
    customer_id = subscription.provider_customer_id or _billing_customer_id(
        db, user, PROVIDER_STRIPE
    )
    if not customer_id:
        return fallback
    return_url = (
        settings.stripe_portal_return_url.strip()
        or f"{settings.public_app_url.rstrip('/')}/account?tab=billing"
    )
    session = _stripe_post(
        "/v1/billing_portal/sessions",
        {"customer": customer_id, "return_url": return_url},
    )
    return str(session.get("url") or fallback)


def _normalize_refund_status(raw_status: str | None) -> str:
    value = str(raw_status or "").strip().lower()
    if value in {
        "succeeded",
        "success",
        "processed",
        "recorded",
        "paid",
        "refunded",
    }:
        return "processed"
    if value in {"failed", "canceled", "cancelled"}:
        return "failed"
    return "pending"


def _maybe_revoke_access_for_refund(
    db: Session,
    payment: Payment,
    invoice: Invoice | None,
    refund: Refund,
) -> None:
    """Apply the refund access policy.

    Partial refunds are billing adjustments and leave access untouched. When
    the payment is fully refunded, the entitlement(s) it funded are ended
    immediately (kept as history with ``ends_at = now``) and the user's access
    window is recomputed from any remaining entitlements. Refunding a
    subscription invoice also stops future renewals locally.
    """
    if (payment.refunded_cents or 0) < payment.amount_cents:
        return
    now = datetime.now(UTC)
    entitlements: list[Entitlement] = []
    if invoice is not None:
        entitlements = list(
            db.execute(
                select(Entitlement).where(
                    Entitlement.invoice_id == invoice.id
                )
            ).scalars()
        )
        if not entitlements and invoice.subscription_id:
            subscription_entitlements = list(
                db.execute(
                    select(Entitlement).where(
                        Entitlement.subscription_id == invoice.subscription_id
                    )
                ).scalars()
            )
            period_end = ensure_utc(invoice.period_end)
            if period_end is not None:
                entitlements = [
                    entitlement
                    for entitlement in subscription_entitlements
                    if ensure_utc(entitlement.ends_at) == period_end
                ]
            else:
                entitlements = subscription_entitlements
    revoked_ids: set[int] = set()
    for entitlement in entitlements:
        ends_at = ensure_utc(entitlement.ends_at)
        if ends_at is None or ends_at > now:
            entitlement.ends_at = now
            revoked_ids.add(entitlement.id)
            note = f"Revoked after full refund #{refund.id}"
            entitlement.notes = (
                f"{entitlement.notes} | {note}".strip(" |")
                if entitlement.notes
                else note
            )
    if not revoked_ids:
        return
    user = db.get(User, payment.user_id)
    if user is not None:
        remaining = [
            ends
            for entitlement in db.execute(
                select(Entitlement).where(Entitlement.user_id == user.id)
            ).scalars()
            if entitlement.id not in revoked_ids
            for ends in [ensure_utc(entitlement.ends_at)]
            if ends is not None and ends > now
        ]
        new_expiry = max(remaining) if remaining else now
        current = ensure_utc(user.access_expires_at)
        if current is None or current > new_expiry:
            user.access_expires_at = new_expiry
    if invoice is not None and invoice.subscription_id:
        subscription = db.get(Subscription, invoice.subscription_id)
        if subscription is not None and subscription.status in (
            ACTIVE_STATUSES | PAST_DUE_STATUSES
        ):
            subscription.cancel_at_period_end = True


def _settle_refund(
    db: Session,
    refund: Refund,
    raw_status: str | None,
    *,
    provider_refund_id: str | None = None,
) -> bool:
    """Finalize a pending refund from a provider response or webhook.

    Returns ``True`` when the refund's status/accounting changed. Provider
    webhooks can arrive out of order, so terminal successes are never
    downgraded back to pending/failed by a stale event.
    """
    target = _normalize_refund_status(raw_status)
    previous = refund.status
    dirty = False
    if provider_refund_id and refund.provider_refund_id != provider_refund_id:
        refund.provider_refund_id = provider_refund_id[:255] or None
        dirty = True
    if previous == target:
        if dirty:
            db.commit()
        return False
    if previous == "recorded":
        # Manual/no-provider refunds are already terminal.
        if dirty:
            db.commit()
        return False
    if previous == "processed" and target != "processed":
        logger.warning(
            "ignoring stale refund status %s for processed refund %s",
            target,
            refund.id,
        )
        if dirty:
            db.commit()
        return False
    if previous == "failed" and target == "failed":
        if dirty:
            db.commit()
        return False

    payment = (
        db.scalar(
            select(Payment)
            .where(Payment.id == refund.payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if refund.payment_id
        else None
    )
    invoice = db.get(Invoice, refund.invoice_id) if refund.invoice_id else None
    amount = int(refund.amount_cents or 0)

    if previous == "pending" and target == "processed":
        if invoice is not None:
            invoice.amount_refunded_cents = (
                invoice.amount_refunded_cents or 0
            ) + amount
        refund.status = "processed"
        if payment is not None:
            _maybe_revoke_access_for_refund(db, payment, invoice, refund)
        dirty = True
    elif previous == "pending" and target == "failed":
        if payment is not None:
            payment.refunded_cents = max(
                0, (payment.refunded_cents or 0) - amount
            )
        refund.status = "failed"
        dirty = True
    elif previous == "failed" and target == "processed":
        if payment is not None:
            payment.refunded_cents = (
                payment.refunded_cents or 0
            ) + amount
        if invoice is not None:
            invoice.amount_refunded_cents = (
                invoice.amount_refunded_cents or 0
            ) + amount
        refund.status = "processed"
        if payment is not None:
            _maybe_revoke_access_for_refund(db, payment, invoice, refund)
        dirty = True
    elif previous == "failed" and target == "pending":
        if payment is not None:
            remaining = payment.amount_cents - (payment.refunded_cents or 0)
            if amount > remaining:
                logger.warning(
                    "refund %s cannot be re-reserved: exceeds remaining balance",
                    refund.id,
                )
                return False
            payment.refunded_cents = (
                payment.refunded_cents or 0
            ) + amount
        refund.status = "pending"
        dirty = True
    elif target == "pending":
        # Keep pending rows as-is; just persist any provider id learned.
        if dirty:
            db.commit()
        return False
    if dirty:
        db.commit()
    return dirty


def _parse_refund_provider_response(
    provider: str, response: dict
) -> tuple[str | None, str | None]:
    """Return ``(provider_refund_id, raw_status)`` from a refund response."""
    if provider == PROVIDER_PAYMONGO:
        data = response.get("data") or {}
        attributes = data.get("attributes") or {}
        refund_id = str(data.get("id") or "")[:255] or None
        status = str(
            attributes.get("status") or response.get("status") or ""
        ).lower() or None
        return refund_id, status
    refund_id = str(response.get("id") or "")[:255] or None
    status = str(response.get("status") or "").lower() or None
    return refund_id, status


def refund_payment(
    db: Session,
    payment: Payment,
    *,
    amount_cents: int,
    reason: str,
    admin_user_id: int | None = None,
) -> Refund:
    """Issue (or record) a refund atomically and idempotently.

    The payment row is locked, the unrefunded balance is reserved by a pending
    refund row committed *before* calling the provider, and the provider call
    carries a deterministic idempotency key derived from that row. A provider
    error marks the refund failed and releases the reservation. PayMongo (and
    Stripe) asynchronous status webhooks settle the pending row later.
    """
    amount_cents = int(amount_cents)
    if amount_cents <= 0:
        raise BillingError(
            "invalid_refund",
            "The refund amount must be positive and no more than the unrefunded balance.",
            400,
        )
    payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if payment is None:
        raise BillingError("payment_not_found", "Payment not found.", 404)
    if payment.status != "paid":
        raise BillingError(
            "invalid_refund",
            "Only a paid payment can be refunded.",
            400,
        )
    remaining = payment.amount_cents - (payment.refunded_cents or 0)
    if amount_cents > remaining:
        raise BillingError(
            "invalid_refund",
            "The refund amount must be positive and no more than the unrefunded balance.",
            400,
        )

    provider_callable = (
        payment.provider in {PROVIDER_STRIPE, PROVIDER_PAYMONGO}
        and bool(payment.provider_payment_id)
    )
    if not provider_callable:
        invoice = (
            db.get(Invoice, payment.invoice_id)
            if payment.invoice_id
            else None
        )
        payment.refunded_cents = (payment.refunded_cents or 0) + amount_cents
        if invoice is not None:
            invoice.amount_refunded_cents = (
                invoice.amount_refunded_cents or 0
            ) + amount_cents
        refund = Refund(
            user_id=payment.user_id,
            payment_id=payment.id,
            invoice_id=payment.invoice_id,
            provider=payment.provider,
            provider_refund_id=None,
            amount_cents=amount_cents,
            currency=payment.currency,
            reason=reason[:500],
            status="recorded",
            created_by_id=admin_user_id,
        )
        db.add(refund)
        db.flush()
        _maybe_revoke_access_for_refund(db, payment, invoice, refund)
        record_audit(
            db,
            actor_user_id=admin_user_id,
            target_user_id=payment.user_id,
            action="billing_refund_issued",
            details={
                "amount_cents": amount_cents,
                "currency": payment.currency,
                "provider": payment.provider,
                "status": refund.status,
            },
        )
        db.commit()
        return refund

    refund = Refund(
        user_id=payment.user_id,
        payment_id=payment.id,
        invoice_id=payment.invoice_id,
        provider=payment.provider,
        provider_refund_id=None,
        amount_cents=amount_cents,
        currency=payment.currency,
        reason=reason[:500],
        status="pending",
        created_by_id=admin_user_id,
    )
    db.add(refund)
    payment.refunded_cents = (payment.refunded_cents or 0) + amount_cents
    db.flush()
    refund_id = refund.id
    payment_id = payment.id
    provider = payment.provider
    provider_payment_id = payment.provider_payment_id
    idempotency_key = f"palaro-refund-{refund_id}"
    # Commit the reservation so concurrent refund requests see the reduced
    # balance and no database lock is held during the provider HTTP call.
    db.commit()

    try:
        if provider == PROVIDER_STRIPE:
            response = _stripe_post(
                "/v1/refunds",
                {
                    "payment_intent": provider_payment_id,
                    "amount": str(amount_cents),
                    "reason": "requested_by_customer",
                    "metadata[palaro_refund_id]": str(refund_id),
                },
                idempotency_key=idempotency_key,
            )
        else:
            response = _paymongo_post(
                "/v1/refunds",
                {
                    "data": {
                        "attributes": {
                            "amount": amount_cents,
                            "payment_id": provider_payment_id,
                            "reason": "others",
                            "notes": reason[:255],
                        }
                    }
                },
                idempotency_key=idempotency_key,
            )
    except Exception as exc:
        db.rollback()
        failed = db.scalar(
            select(Refund)
            .where(Refund.id == refund_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        locked_payment = db.scalar(
            select(Payment)
            .where(Payment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if failed is not None and failed.status == "pending":
            failed.status = "failed"
            if locked_payment is not None:
                locked_payment.refunded_cents = max(
                    0, (locked_payment.refunded_cents or 0) - amount_cents
                )
            db.commit()
        if isinstance(exc, BillingError):
            raise
        raise BillingError(
            "refund_failed",
            "The refund could not be issued. No money was marked as refunded.",
            502,
        ) from exc

    provider_refund_id, raw_status = _parse_refund_provider_response(
        provider, response
    )
    db.rollback()
    refund = db.scalar(
        select(Refund)
        .where(Refund.id == refund_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if refund is None:
        raise BillingError(
            "refund_not_found",
            "The pending refund record disappeared.",
            500,
        )
    _settle_refund(
        db,
        refund,
        raw_status or "succeeded",
        provider_refund_id=provider_refund_id,
    )
    refund = db.get(Refund, refund_id)
    record_audit(
        db,
        actor_user_id=admin_user_id,
        target_user_id=payment.user_id,
        action="billing_refund_issued",
        details={
            "amount_cents": amount_cents,
            "currency": payment.currency,
            "provider": payment.provider,
            "status": refund.status if refund is not None else "pending",
            "provider_refund_id": provider_refund_id,
        },
    )
    db.commit()
    if refund is None:
        raise BillingError(
            "refund_not_found", "The refund record disappeared.", 500
        )
    return refund


# ---------------------------------------------------------------------------
# Admin reporting
# ---------------------------------------------------------------------------


def revenue_summary(db: Session) -> dict:
    now = datetime.now(UTC)
    since = now - timedelta(days=30)
    subscriptions = list(
        db.execute(
            select(Subscription).where(
                Subscription.status.in_(("active", "trialing", "past_due"))
            )
        ).scalars()
    )
    mrr_cents = 0
    for subscription in subscriptions:
        plan = (
            db.get(Plan, subscription.plan_id)
            if subscription.plan_id
            else None
        )
        if plan is not None and subscription.status in {"active", "trialing"}:
            mrr_cents += plan.price_cents
    payments = list(
        db.execute(
            select(Payment).where(
                Payment.status == "paid", Payment.paid_at >= since
            )
        ).scalars()
    )
    refunds = list(
        db.execute(
            select(Refund).where(
                Refund.created_at >= since,
                Refund.status.in_(
                    ("pending", "processed", "recorded", "succeeded")
                ),
            )
        ).scalars()
    )
    gross_cents = sum(payment.amount_cents for payment in payments)
    refunded_cents = sum(refund.amount_cents for refund in refunds)
    return {
        "currency": settings.billing_currency,
        "mrr_cents": mrr_cents,
        "active_subscriptions": sum(
            1 for row in subscriptions if row.status in {"active", "trialing"}
        ),
        "past_due_subscriptions": sum(
            1 for row in subscriptions if row.status == "past_due"
        ),
        "gross_30d_cents": gross_cents,
        "refunded_30d_cents": refunded_cents,
        "net_30d_cents": gross_cents - refunded_cents,
        "payments_30d": len(payments),
        "refunds_30d": len(refunds),
    }


__all__ = [
    "PROVIDER_MANUAL",
    "PROVIDER_PAYMONGO",
    "PROVIDER_STRIPE",
    "BillingError",
    "active_provider",
    "apply_event",
    "available_methods",
    "billing_enabled",
    "billing_portal_url",
    "cancel_subscription",
    "create_checkout",
    "current_subscription",
    "paymongo_configured",
    "plan_price",
    "refund_payment",
    "resume_subscription",
    "revenue_summary",
    "stripe_configured",
    "verify_paymongo_webhook",
    "verify_webhook",
]
