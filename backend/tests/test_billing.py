"""Stripe Checkout and webhook entitlement tests."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import ensure_utc, hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import (
    CheckoutSession,
    Entitlement,
    Invoice,
    Payment,
    Plan,
    Refund,
    Subscription,
    User,
    WebhookEvent,
)
from app.services import billing
from app.services.plans import ensure_default_plans

PASSWORD = "correct horse battery"
WEBHOOK_SECRET = "whsec_test_secret"


@pytest.fixture
def client(db_session):
    ensure_default_plans(db_session)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _plan(db, key: str) -> Plan:
    plan = db.scalar(select(Plan).where(Plan.key == key))
    assert plan is not None
    return plan


def _user(
    db,
    email: str,
    *,
    plan_key: str = "starter",
    expires_in: timedelta | None = timedelta(days=10),
) -> User:
    now = datetime.now(UTC)
    user = User(
        email=email,
        name=email.split("@")[0],
        password_hash=hash_password(PASSWORD),
        role="user",
        status="active",
        plan_id=_plan(db, plan_key).id,
        access_starts_at=now,
        access_expires_at=now + expires_in if expires_in else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get(settings.auth_csrf_cookie_name)}


def _login(client: TestClient, email: str) -> None:
    response = client.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200


def _enable_billing(monkeypatch) -> None:
    monkeypatch.setattr(settings, "stripe_secret_key", "sk_test_123")
    monkeypatch.setattr(settings, "stripe_webhook_secret", WEBHOOK_SECRET)
    monkeypatch.setattr(settings, "billing_provider", "stripe")
    monkeypatch.setattr(settings, "billing_access_days", 30)
    monkeypatch.setattr(settings, "public_app_url", "https://palaro.test")


def _signature(payload: bytes, secret: str = WEBHOOK_SECRET) -> str:
    timestamp = str(int(time.time()))
    signed = f"{timestamp}.".encode() + payload
    digest = hmac.new(
        secret.encode(), signed, hashlib.sha256
    ).hexdigest()
    return f"t={timestamp},v1={digest}"


def _event(
    order: CheckoutSession,
    *,
    event_type: str = "checkout.session.completed",
    payment_status: str = "paid",
) -> dict:
    return {
        "id": "evt_test_1",
        "type": event_type,
        "data": {
            "object": {
                "id": order.stripe_session_id,
                "client_reference_id": str(order.id),
                "payment_status": payment_status,
                "payment_intent": "pi_test_123",
                "amount_total": order.amount_cents,
                "currency": order.currency.lower(),
            }
        },
    }


def _post_webhook(client: TestClient, event: dict, signature: str | None = None):
    payload = json.dumps(event).encode()
    return client.post(
        "/api/v1/billing/webhook",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": signature or _signature(payload),
        },
    )


def test_billing_catalog_is_disabled_without_keys(client, db_session) -> None:
    _user(db_session, "user@example.com", plan_key="starter")
    _login(client, "user@example.com")

    response = client.get("/api/v1/billing/plans")
    assert response.status_code == 200
    body = response.json()
    assert body["enabled"] is False
    assert body["current_plan_key"] == "starter"
    assert [plan["key"] for plan in body["plans"]] == [
        "starter",
        "pro",
        "elite",
    ]


def test_checkout_requires_csrf_and_enabled_billing(
    client, db_session, monkeypatch
) -> None:
    _user(db_session, "user@example.com")
    _login(client, "user@example.com")

    blocked = client.post(
        "/api/v1/billing/checkout", json={"plan_key": "pro"}
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "csrf_failed"

    disabled = client.post(
        "/api/v1/billing/checkout",
        json={"plan_key": "pro"},
        headers=_csrf(client),
    )
    assert disabled.status_code == 503
    assert disabled.json()["detail"]["code"] == "billing_disabled"


def test_checkout_creates_a_pending_stripe_subscription(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    sent: list[dict] = []

    def fake_post(path: str, payload: dict) -> dict:
        sent.append({"path": path, "payload": payload})
        return {
            "id": "cs_test_123",
            "url": "https://checkout.stripe.test/1",
            "subscription": "sub_test_123",
        }

    monkeypatch.setattr(billing, "_stripe_post", fake_post)
    _user(db_session, "user@example.com", plan_key="starter")
    _login(client, "user@example.com")

    response = client.post(
        "/api/v1/billing/checkout",
        json={"plan_key": "pro", "method": "card"},
        headers=_csrf(client),
    )
    assert response.status_code == 200
    body = response.json()
    assert body["checkout_url"].startswith("https://checkout.stripe.test/")
    assert body["plan_key"] == "pro"
    assert body["mode"] == "subscription"
    assert body["amount_cents"] == 79900
    assert body["currency"] == "PHP"

    assert sent and sent[0]["path"] == "/v1/checkout/sessions"
    payload = sent[0]["payload"]
    assert payload["mode"] == "subscription"
    assert payload["line_items[0][price_data][unit_amount]"] == "79900"
    assert payload["line_items[0][price_data][recurring][interval]"] == "month"
    assert payload["metadata[palaro_plan_key]"] == "pro"
    assert payload["success_url"].startswith("https://palaro.test/account")
    assert "checkout=success" in payload["success_url"]

    order = db_session.scalar(
        select(CheckoutSession).where(
            CheckoutSession.stripe_session_id == "cs_test_123"
        )
    )
    assert order is not None
    assert order.status == "open"
    assert order.mode == "subscription"
    assert order.user_id > 0
    assert order.amount_cents == 79900


def test_checkout_can_create_a_one_time_pass(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    sent: list[dict] = []

    def fake_post(path: str, payload: dict) -> dict:
        sent.append({"path": path, "payload": payload})
        return {"id": "cs_pass_1", "url": "https://checkout.stripe.test/pass"}

    monkeypatch.setattr(billing, "_stripe_post", fake_post)
    _user(db_session, "user@example.com", plan_key="starter")
    _login(client, "user@example.com")

    response = client.post(
        "/api/v1/billing/checkout",
        json={"plan_key": "pro", "method": "gcash"},
        headers=_csrf(client),
    )
    assert response.status_code == 200
    assert response.json()["mode"] == "payment"
    payload = sent[0]["payload"]
    assert payload["mode"] == "payment"
    assert "recurring" not in " ".join(payload.keys())


def test_checkout_blocks_plan_downgrades(client, db_session, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    _user(db_session, "user@example.com", plan_key="elite")
    _login(client, "user@example.com")

    response = client.post(
        "/api/v1/billing/checkout",
        json={"plan_key": "starter"},
        headers=_csrf(client),
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "plan_downgrade"


def test_signed_webhook_grants_access_once(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    user = _user(db_session, "user@example.com", plan_key="starter")
    original_expiry = user.access_expires_at
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        stripe_session_id="cs_test_webhook",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)

    first = _post_webhook(client, _event(order))
    assert first.status_code == 200
    assert first.json()["applied"] is True

    db_session.expire_all()
    updated = db_session.get(User, user.id)
    assert updated is not None
    assert updated.plan is not None and updated.plan.key == "pro"
    assert updated.access_expires_at is not None
    assert updated.access_expires_at > original_expiry
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None
    assert entitlement.source == "stripe"
    assert entitlement.amount_paid_cents == 79900
    assert entitlement.payment_reference == "pi_test_123"

    replay = _post_webhook(client, _event(order))
    assert replay.status_code == 200
    assert replay.json()["applied"] is False
    count = len(
        db_session.execute(
            select(Entitlement).where(Entitlement.user_id == user.id)
        )
        .scalars()
        .all()
    )
    assert count == 1


def test_webhook_rejects_non_object_payload(client, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    payload = b"[]"
    response = client.post(
        "/api/v1/billing/webhook",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": _signature(payload),
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_payload"


def test_webhook_rejects_bad_signatures(client, db_session, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    user = _user(db_session, "user@example.com")
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        stripe_session_id="cs_test_bad_sig",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db_session.add(order)
    db_session.commit()

    payload = json.dumps(_event(order)).encode()
    response = client.post(
        "/api/v1/billing/webhook",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Stripe-Signature": "t=1,v1=not-a-real-signature",
        },
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_paid_subscription_invoice_records_revenue_once(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    user = _user(db_session, "subscriber@example.com", plan_key="starter")
    subscription = Subscription(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        provider="stripe",
        provider_customer_id="cus_test_invoice",
        provider_subscription_id="sub_test_invoice",
        status="active",
    )
    db_session.add(subscription)
    db_session.commit()
    db_session.refresh(subscription)

    now = datetime.now(UTC)
    period_start = int(now.timestamp())
    period_end = int((now + timedelta(days=30)).timestamp())
    event = {
        "id": "evt_invoice_paid_1",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_test_paid_1",
                "subscription": subscription.provider_subscription_id,
                "payment_intent": "pi_test_invoice_1",
                "amount_paid": 79900,
                "subtotal": 79900,
                "tax": 0,
                "total": 79900,
                "currency": "php",
                "hosted_invoice_url": "https://invoice.stripe.test/in_test_paid_1",
                "lines": {
                    "data": [
                        {"period": {"start": period_start, "end": period_end}}
                    ]
                },
                "status_transitions": {"paid_at": period_start},
            }
        },
    }

    first = _post_webhook(client, event)
    assert first.status_code == 200
    assert first.json()["applied"] is True

    db_session.expire_all()
    payment = db_session.scalar(
        select(Payment).where(
            Payment.provider_payment_id == "pi_test_invoice_1"
        )
    )
    assert payment is not None
    assert payment.amount_cents == 79900
    assert payment.currency == "PHP"
    assert payment.method == "card"
    assert payment.status == "paid"
    assert payment.paid_at is not None

    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.subscription_id == subscription.id)
    )
    assert entitlement is not None
    assert entitlement.amount_paid_cents == 79900
    summary = billing.revenue_summary(db_session)
    assert summary["gross_30d_cents"] == 79900
    assert summary["net_30d_cents"] == 79900

    replay = _post_webhook(client, event)
    assert replay.status_code == 200
    assert replay.json()["applied"] is False
    count = len(
        db_session.execute(
            select(Payment).where(
                Payment.provider_payment_id == "pi_test_invoice_1"
            )
        )
        .scalars()
        .all()
    )
    assert count == 1
    assert billing.revenue_summary(db_session)["gross_30d_cents"] == 79900


def test_webhook_retries_unknown_sessions(client, db_session, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    event = {
        "id": "evt_unknown",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "id": "cs_unknown",
                "payment_status": "paid",
                "client_reference_id": "999",
            }
        },
    }
    response = _post_webhook(client, event)
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "checkout_not_found"
    db_session.expire_all()
    record = db_session.scalar(
        select(WebhookEvent).where(WebhookEvent.event_id == "evt_unknown")
    )
    assert record is not None
    assert record.status == "failed"
    assert "checkout_not_found" in record.last_error


def test_webhook_marks_unhandled_events_ignored(client, db_session, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    event = {"id": "evt_ignored", "type": "customer.created", "data": {"object": {}}}
    response = _post_webhook(client, event)
    assert response.status_code == 200
    assert response.json()["applied"] is False
    db_session.expire_all()
    record = db_session.scalar(
        select(WebhookEvent).where(WebhookEvent.event_id == "evt_ignored")
    )
    assert record is not None
    assert record.status == "ignored"


def test_webhook_rejects_mismatched_amount_and_currency(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    user = _user(db_session, "mismatch@example.com", plan_key="starter")
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        stripe_session_id="cs_test_mismatch",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)

    bad_amount = _event(order)
    bad_amount["data"]["object"]["amount_total"] = 100
    first = _post_webhook(client, bad_amount)
    assert first.status_code == 400
    assert first.json()["detail"]["code"] == "payment_amount_mismatch"

    bad_currency = _event(order)
    bad_currency["id"] = "evt_test_currency"
    bad_currency["data"]["object"]["currency"] = "usd"
    second = _post_webhook(client, bad_currency)
    assert second.status_code == 400
    assert second.json()["detail"]["code"] == "payment_currency_mismatch"

    db_session.expire_all()
    refreshed = db_session.get(CheckoutSession, order.id)
    assert refreshed is not None and refreshed.status == "open"
    assert (
        db_session.scalar(
            select(Entitlement).where(Entitlement.user_id == user.id)
        )
        is None
    )


def test_checkout_rejects_annual_interval(client, db_session, monkeypatch) -> None:
    _enable_billing(monkeypatch)
    monkeypatch.setattr(billing, "_stripe_post", lambda *a, **k: {})
    _user(db_session, "annual@example.com")
    _login(client, "annual@example.com")
    response = client.post(
        "/api/v1/billing/checkout",
        json={"plan_key": "pro", "method": "card", "interval": "year"},
        headers=_csrf(client),
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_interval"


# ---------------------------------------------------------------------------
# PayMongo webhooks and refunds
# ---------------------------------------------------------------------------

PAYMONGO_SECRET = "pm_whsec_test_secret"


def _enable_paymongo(monkeypatch) -> None:
    monkeypatch.setattr(settings, "paymongo_secret_key", "sk_test_pm")
    monkeypatch.setattr(settings, "paymongo_webhook_secret", PAYMONGO_SECRET)
    monkeypatch.setattr(settings, "billing_provider", "paymongo")
    monkeypatch.setattr(settings, "billing_access_days", 30)
    monkeypatch.setattr(settings, "public_app_url", "https://palaro.test")


def _paymongo_signature(
    payload: bytes,
    *,
    secret: str = PAYMONGO_SECRET,
    timestamp: int | None = None,
) -> str:
    stamp = int(timestamp if timestamp is not None else time.time())
    digest = hmac.new(
        secret.encode(), f"{stamp}.".encode() + payload, hashlib.sha256
    ).hexdigest()
    return f"t={stamp},te={digest},li={digest}"


def _paymongo_paid_event(
    order: CheckoutSession,
    *,
    event_id: str = "evt_pm_paid_1",
    amount: int | None = None,
    currency: str | None = None,
    payment_id: str = "pay_pm_test_1",
) -> dict:
    paid_amount = order.amount_cents if amount is None else amount
    paid_currency = order.currency if currency is None else currency
    return {
        "data": {
            "id": event_id,
            "attributes": {
                "type": "checkout_session.payment.paid",
                "data": {
                    "id": f"cs_pm_{order.id}",
                    "attributes": {
                        "metadata": {"palaro_checkout_id": str(order.id)},
                        "payments": [
                            {
                                "id": payment_id,
                                "attributes": {
                                    "amount": paid_amount,
                                    "currency": paid_currency,
                                    "status": "paid",
                                    "source": {"type": "gcash"},
                                },
                            }
                        ],
                    },
                },
            },
        }
    }


def _post_paymongo_webhook(
    client: TestClient, event: dict, *, timestamp: int | None = None
):
    payload = json.dumps(event).encode()
    return client.post(
        "/api/v1/billing/webhook/paymongo",
        content=payload,
        headers={
            "Content-Type": "application/json",
            "Paymongo-Signature": _paymongo_signature(
                payload, timestamp=timestamp
            ),
        },
    )


def _paymongo_order(db, user: User, *, session_id: str = "cs_pm_test") -> CheckoutSession:
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db, "pro").id,
        provider="paymongo",
        stripe_session_id=session_id,
        payment_method="gcash",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


def test_paymongo_webhook_grants_access_once_and_checks_totals(
    client, db_session, monkeypatch
) -> None:
    _enable_paymongo(monkeypatch)
    user = _user(db_session, "ewallet@example.com", plan_key="starter")
    order = _paymongo_order(db_session, user)

    mismatch = _post_paymongo_webhook(
        client,
        _paymongo_paid_event(order, event_id="evt_pm_bad_total", amount=500),
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["detail"]["code"] == "payment_amount_mismatch"

    event = _paymongo_paid_event(order, event_id="evt_pm_paid_ok")
    first = _post_paymongo_webhook(client, event)
    assert first.status_code == 200
    assert first.json()["applied"] is True

    replay = _post_paymongo_webhook(client, event)
    assert replay.status_code == 200
    assert replay.json()["applied"] is False

    # A different event for the same already-paid checkout is ignored rather
    # than extending the pass a second time.
    duplicate = _paymongo_paid_event(order, event_id="evt_pm_paid_2")
    second = _post_paymongo_webhook(client, duplicate)
    assert second.status_code == 200
    assert second.json()["applied"] is False

    db_session.expire_all()
    payments = list(
        db_session.execute(
            select(Payment).where(Payment.user_id == user.id)
        ).scalars()
    )
    assert len(payments) == 1
    assert payments[0].provider == "paymongo"
    assert payments[0].method == "gcash"
    assert payments[0].provider_payment_id == "pay_pm_test_1"
    assert payments[0].amount_cents == 79900
    assert len(
        db_session.execute(
            select(Entitlement).where(Entitlement.user_id == user.id)
        )
        .scalars()
        .all()
    ) == 1


def test_paymongo_webhook_rejects_stale_timestamp(client, monkeypatch) -> None:
    _enable_paymongo(monkeypatch)
    event = {
        "data": {
            "id": "evt_pm_stale",
            "attributes": {"type": "payment.paid", "data": {}},
        }
    }
    response = _post_paymongo_webhook(
        client, event, timestamp=int(time.time()) - 301
    )
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "invalid_signature"


def test_paymongo_unknown_checkout_is_retryable(client, monkeypatch) -> None:
    _enable_paymongo(monkeypatch)
    event = {
        "data": {
            "id": "evt_pm_unknown",
            "attributes": {
                "type": "checkout_session.payment.paid",
                "data": {
                    "id": "cs_unknown_pm",
                    "attributes": {
                        "metadata": {"palaro_checkout_id": "9999"},
                        "payments": [],
                    },
                },
            },
        }
    }
    response = _post_paymongo_webhook(client, event)
    assert response.status_code == 500
    assert response.json()["detail"]["code"] == "checkout_not_found"


def _create_paid_payment(db, user: User, *, provider: str = "stripe") -> Payment:
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db, "pro").id,
        provider=provider,
        stripe_session_id=f"cs_{provider}_refund",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    granted = billing._extend_pass(
        db,
        order,
        provider_payment_id=f"pi_{provider}_refund",
        method="card" if provider == "stripe" else "gcash",
        event_type="test",
    )
    assert granted is True
    payment = db.scalar(
        select(Payment).where(Payment.user_id == user.id)
    )
    assert payment is not None
    return payment


def test_refund_is_locked_idempotent_and_revokes_full_access(
    db_session, monkeypatch
) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session, "refund@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    calls: list[dict] = []

    def fake_post(path: str, payload: dict, **kwargs) -> dict:
        calls.append({"path": path, "payload": payload, **kwargs})
        return {"id": "re_test_1", "status": "succeeded", "amount": 79900}

    monkeypatch.setattr(billing, "_stripe_post", fake_post)
    refund = billing.refund_payment(
        db_session,
        payment,
        amount_cents=79900,
        reason="duplicate charge",
        admin_user_id=user.id,
    )
    assert refund.status == "processed"
    assert refund.provider_refund_id == "re_test_1"
    assert len(calls) == 1
    assert calls[0]["path"] == "/v1/refunds"
    assert calls[0]["idempotency_key"] == f"palaro-refund-{refund.id}"

    db_session.expire_all()
    refreshed_payment = db_session.get(Payment, payment.id)
    assert refreshed_payment is not None
    assert refreshed_payment.refunded_cents == 79900
    invoice = db_session.get(Invoice, refreshed_payment.invoice_id)
    assert invoice is not None and invoice.amount_refunded_cents == 79900
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None
    assert entitlement.ends_at is not None
    assert ensure_utc(entitlement.ends_at) <= datetime.now(UTC)
    refreshed_user = db_session.get(User, user.id)
    assert refreshed_user is not None
    assert refreshed_user.access_expires_at is not None
    assert ensure_utc(refreshed_user.access_expires_at) <= datetime.now(UTC)

    with pytest.raises(billing.BillingError) as exc_info:
        billing.refund_payment(
            db_session,
            refreshed_payment,
            amount_cents=1,
            reason="too much",
        )
    assert exc_info.value.code == "invalid_refund"


def test_partial_refund_keeps_access_and_failed_refund_releases_reservation(
    db_session, monkeypatch
) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session, "partial@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None
    original_end = entitlement.ends_at

    monkeypatch.setattr(
        billing,
        "_stripe_post",
        lambda *a, **k: {"id": "re_partial", "status": "succeeded"},
    )
    refund = billing.refund_payment(
        db_session, payment, amount_cents=1000, reason="partial"
    )
    assert refund.status == "processed"
    db_session.expire_all()
    refreshed = db_session.get(Entitlement, entitlement.id)
    assert refreshed is not None and refreshed.ends_at == original_end

    def failing_post(*args, **kwargs):
        raise billing.BillingError("stripe_unreachable", "offline", 502)

    monkeypatch.setattr(billing, "_stripe_post", failing_post)
    with pytest.raises(billing.BillingError) as exc_info:
        billing.refund_payment(
            db_session, payment, amount_cents=2000, reason="will fail"
        )
    assert exc_info.value.code == "stripe_unreachable"
    db_session.expire_all()
    refreshed_payment = db_session.get(Payment, payment.id)
    assert refreshed_payment is not None
    assert refreshed_payment.refunded_cents == 1000
    failed = db_session.scalar(
        select(Refund).where(Refund.provider_refund_id.is_(None))
    )
    assert failed is not None and failed.status == "failed"


def test_paymongo_refund_pending_settles_via_webhook(
    client, db_session, monkeypatch
) -> None:
    _enable_paymongo(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(db_session, "pmrefund@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user, provider="paymongo")
    calls: list[dict] = []

    def fake_post(path: str, body: dict, **kwargs) -> dict:
        calls.append({"path": path, "body": body, **kwargs})
        return {
            "data": {
                "id": "re_pm_pending",
                "attributes": {"status": "pending", "amount": 79900},
            }
        }

    monkeypatch.setattr(billing, "_paymongo_post", fake_post)
    refund = billing.refund_payment(
        db_session, payment, amount_cents=79900, reason="duplicate"
    )
    assert refund.status == "pending"
    assert refund.provider_refund_id == "re_pm_pending"
    assert calls[0]["idempotency_key"] == f"palaro-refund-{refund.id}"
    db_session.expire_all()
    reserved = db_session.get(Payment, payment.id)
    assert reserved is not None and reserved.refunded_cents == 79900
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None and ensure_utc(entitlement.ends_at) > datetime.now(UTC)

    event = {
        "data": {
            "id": "evt_pm_refund_ok",
            "attributes": {
                "type": "refund.succeeded",
                "data": {
                    "id": "re_pm_pending",
                    "attributes": {
                        "status": "succeeded",
                        "amount": 79900,
                        "payment_id": "pi_paymongo_refund",
                    },
                },
            },
        }
    }
    response = _post_paymongo_webhook(client, event)
    assert response.status_code == 200
    assert response.json()["applied"] is True
    db_session.expire_all()
    settled = db_session.get(Refund, refund.id)
    assert settled is not None and settled.status == "processed"
    refreshed_entitlement = db_session.get(Entitlement, entitlement.id)
    assert refreshed_entitlement is not None
    assert ensure_utc(refreshed_entitlement.ends_at) <= datetime.now(UTC)


def test_paymongo_refund_failure_webhook_releases_reservation(
    client, db_session, monkeypatch
) -> None:
    _enable_paymongo(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(db_session, "pmfail@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user, provider="paymongo")
    monkeypatch.setattr(
        billing,
        "_paymongo_post",
        lambda *a, **k: {
            "data": {
                "id": "re_pm_fail",
                "attributes": {"status": "pending", "amount": 79900},
            }
        },
    )
    refund = billing.refund_payment(
        db_session, payment, amount_cents=79900, reason="duplicate"
    )
    event = {
        "data": {
            "id": "evt_pm_refund_fail",
            "attributes": {
                "type": "refund.failed",
                "data": {
                    "id": "re_pm_fail",
                    "attributes": {"status": "failed", "amount": 79900},
                },
            },
        }
    }
    response = _post_paymongo_webhook(client, event)
    assert response.status_code == 200
    assert response.json()["applied"] is True
    db_session.expire_all()
    failed = db_session.get(Refund, refund.id)
    assert failed is not None and failed.status == "failed"
    refreshed_payment = db_session.get(Payment, payment.id)
    assert refreshed_payment is not None and refreshed_payment.refunded_cents == 0


def test_webhook_in_progress_is_retryable_and_admin_can_replay(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    admin = _user(db_session, "admin@example.com", plan_key="starter")
    admin.role = "admin"
    db_session.commit()
    user = _user(db_session, "replay@example.com", plan_key="starter")
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        stripe_session_id="cs_test_replay",
        status="open",
        amount_cents=79900,
        currency="PHP",
        access_days=30,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    event = _event(order)
    event["id"] = "evt_in_progress"
    record = WebhookEvent(
        provider="stripe",
        event_id="evt_in_progress",
        event_type="checkout.session.completed",
        payload=event,
        status="received",
        attempts=1,
    )
    db_session.add(record)
    db_session.commit()

    blocked = _post_webhook(client, event)
    assert blocked.status_code == 503
    assert blocked.json()["detail"]["code"] == "webhook_in_progress"

    _login(client, "admin@example.com")
    replay = client.post(
        f"/api/v1/admin/webhooks/{record.id}/replay", headers=_csrf(client)
    )
    assert replay.status_code == 200
    assert replay.json()["applied"] is True
    db_session.expire_all()
    refreshed = db_session.get(WebhookEvent, record.id)
    assert refreshed is not None and refreshed.status == "processed"
    assert db_session.get(CheckoutSession, order.id).status == "paid"


def test_stripe_refund_webhook_races_http_response_via_metadata(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    user = _user(db_session, "race@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    pending = Refund(
        user_id=user.id,
        payment_id=payment.id,
        invoice_id=payment.invoice_id,
        provider="stripe",
        amount_cents=79900,
        currency="PHP",
        reason="race",
        status="pending",
    )
    payment.refunded_cents = 79900
    db_session.add(pending)
    db_session.commit()
    db_session.refresh(pending)

    event = {
        "id": "evt_refund_race",
        "type": "refund.updated",
        "data": {
            "object": {
                "id": "re_race_1",
                "status": "succeeded",
                "amount": 79900,
                "metadata": {"palaro_refund_id": str(pending.id)},
            }
        },
    }
    response = _post_webhook(client, event)
    assert response.status_code == 200
    assert response.json()["applied"] is True
    db_session.expire_all()
    settled = db_session.get(Refund, pending.id)
    assert settled is not None
    assert settled.status == "processed"
    assert settled.provider_refund_id == "re_race_1"
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None and ensure_utc(entitlement.ends_at) <= datetime.now(UTC)


def test_failed_refunds_are_excluded_from_revenue(db_session) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session, "revenue@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    db_session.add_all(
        [
            Refund(
                user_id=user.id,
                payment_id=payment.id,
                invoice_id=payment.invoice_id,
                provider="stripe",
                amount_cents=5000,
                currency="PHP",
                reason="failed",
                status="failed",
            ),
            Refund(
                user_id=user.id,
                payment_id=payment.id,
                invoice_id=payment.invoice_id,
                provider="stripe",
                amount_cents=1500,
                currency="PHP",
                reason="processed",
                status="processed",
            ),
        ]
    )
    db_session.commit()
    summary = billing.revenue_summary(db_session)
    assert summary["gross_30d_cents"] == 79900
    assert summary["refunded_30d_cents"] == 1500
    assert summary["refunds_30d"] == 1


def test_manual_refund_is_recorded_immediately_and_cannot_exceed_balance(
    db_session,
) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session, "manualrefund@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    payment.provider = "manual"
    payment.provider_payment_id = None
    db_session.commit()

    partial = billing.refund_payment(
        db_session,
        payment,
        amount_cents=20000,
        reason="bank reversal",
        admin_user_id=user.id,
    )
    assert partial.status == "recorded"
    assert partial.provider_refund_id is None
    db_session.expire_all()
    refreshed_payment = db_session.get(Payment, payment.id)
    assert refreshed_payment is not None
    assert refreshed_payment.refunded_cents == 20000
    invoice = db_session.get(Invoice, refreshed_payment.invoice_id)
    assert invoice is not None and invoice.amount_refunded_cents == 20000
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.user_id == user.id)
    )
    assert entitlement is not None
    assert ensure_utc(entitlement.ends_at) > datetime.now(UTC)

    remainder = billing.refund_payment(
        db_session,
        refreshed_payment,
        amount_cents=59900,
        reason="remaining balance",
    )
    assert remainder.status == "recorded"
    db_session.expire_all()
    fully_refunded = db_session.get(Payment, payment.id)
    assert fully_refunded is not None
    assert fully_refunded.refunded_cents == 79900
    revoked = db_session.get(Entitlement, entitlement.id)
    assert revoked is not None
    assert ensure_utc(revoked.ends_at) <= datetime.now(UTC)

    with pytest.raises(billing.BillingError) as exc_info:
        billing.refund_payment(
            db_session,
            fully_refunded,
            amount_cents=1,
            reason="over refund",
        )
    assert exc_info.value.code == "invalid_refund"


def test_subscription_invoice_refund_revokes_period_and_stops_renewal(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(
        db_session, "subrefund@example.com", plan_key="starter", expires_in=None
    )

    # A one-time pass first gives the user an independent 30-day entitlement.
    order = CheckoutSession(
        user_id=user.id,
        plan_id=_plan(db_session, "starter").id,
        provider="manual",
        stripe_session_id="cs_manual_pass_before_sub",
        status="open",
        amount_cents=15000,
        currency="PHP",
        access_days=30,
    )
    db_session.add(order)
    db_session.commit()
    db_session.refresh(order)
    assert billing._extend_pass(
        db_session,
        order,
        provider_payment_id=None,
        method="manual",
        event_type="test",
    )
    db_session.expire_all()
    pass_entitlement = db_session.scalar(
        select(Entitlement).where(
            Entitlement.user_id == user.id,
            Entitlement.subscription_id.is_(None),
        )
    )
    assert pass_entitlement is not None and pass_entitlement.ends_at is not None
    pass_end = ensure_utc(pass_entitlement.ends_at)

    now = datetime.now(UTC)
    start = int(now.timestamp())
    end = int((now + timedelta(days=60)).timestamp())
    period_end = datetime.fromtimestamp(end, tz=UTC)
    subscription = Subscription(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        provider="stripe",
        provider_customer_id="cus_sub_refund",
        provider_subscription_id="sub_refund_invoice",
        status="incomplete",
    )
    db_session.add(subscription)
    db_session.commit()
    db_session.refresh(subscription)

    sync_event = {
        "id": "evt_sub_sync_refund",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_refund_invoice",
                "customer": "cus_sub_refund",
                "status": "active",
                "start_date": start,
                "current_period_end": end,
                "cancel_at_period_end": False,
            }
        },
    }
    assert _post_webhook(client, sync_event).status_code == 200

    invoice_event = {
        "id": "evt_inv_refund_sub",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_refund_sub",
                "subscription": "sub_refund_invoice",
                "payment_intent": "pi_inv_refund",
                "amount_paid": 79900,
                "subtotal": 79900,
                "tax": 0,
                "total": 79900,
                "currency": "php",
                "lines": {"data": [{"period": {"start": start, "end": end}}]},
                "status_transitions": {"paid_at": start},
            }
        },
    }
    assert _post_webhook(client, invoice_event).status_code == 200
    db_session.expire_all()
    invoice_payment = db_session.scalar(
        select(Payment).where(Payment.provider_payment_id == "pi_inv_refund")
    )
    assert invoice_payment is not None
    refreshed_user = db_session.get(User, user.id)
    assert refreshed_user is not None
    assert ensure_utc(refreshed_user.access_expires_at) == period_end

    monkeypatch.setattr(
        billing,
        "_stripe_post",
        lambda *a, **k: {"id": "re_sub_full", "status": "succeeded"},
    )
    refund = billing.refund_payment(
        db_session,
        invoice_payment,
        amount_cents=invoice_payment.amount_cents,
        reason="refunded subscription month",
        admin_user_id=user.id,
    )
    assert refund.status == "processed"
    assert refund.provider_refund_id == "re_sub_full"

    db_session.expire_all()
    subscription_entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.subscription_id == subscription.id)
    )
    assert subscription_entitlement is not None
    assert ensure_utc(subscription_entitlement.ends_at) <= datetime.now(UTC)

    remaining_pass = db_session.get(Entitlement, pass_entitlement.id)
    assert remaining_pass is not None
    assert ensure_utc(remaining_pass.ends_at) == pass_end

    refunded_user = db_session.get(User, user.id)
    assert refunded_user is not None
    assert ensure_utc(refunded_user.access_expires_at) == pass_end
    assert ensure_utc(refunded_user.access_expires_at) < period_end

    stopped_subscription = db_session.get(Subscription, subscription.id)
    assert stopped_subscription is not None
    assert stopped_subscription.cancel_at_period_end is True


def test_stale_refund_webhooks_never_downgrade_a_processed_refund(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(db_session, "stale@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    pending = Refund(
        user_id=user.id,
        payment_id=payment.id,
        invoice_id=payment.invoice_id,
        provider="stripe",
        amount_cents=79900,
        currency="PHP",
        reason="race",
        status="pending",
    )
    payment.refunded_cents = 79900
    db_session.add(pending)
    db_session.commit()
    db_session.refresh(pending)

    succeeded = {
        "id": "evt_refund_success_once",
        "type": "refund.updated",
        "data": {
            "object": {
                "id": "re_stale_1",
                "status": "succeeded",
                "amount": 79900,
                "metadata": {"palaro_refund_id": str(pending.id)},
            }
        },
    }
    first = _post_webhook(client, succeeded)
    assert first.status_code == 200
    assert first.json()["applied"] is True

    for index, event_type in enumerate(
        ("refund.updated", "refund.failed"), start=1
    ):
        stale = {
            "id": f"evt_refund_stale_{index}",
            "type": event_type,
            "data": {
                "object": {
                    "id": "re_stale_1",
                    "status": "failed" if event_type == "refund.failed" else "pending",
                    "amount": 79900,
                }
            },
        }
        response = _post_webhook(client, stale)
        assert response.status_code == 200
        assert response.json()["applied"] is False

    unknown = {
        "id": "evt_refund_unknown",
        "type": "refund.failed",
        "data": {"object": {"id": "re_missing", "status": "failed", "amount": 100}},
    }
    missing = _post_webhook(client, unknown)
    assert missing.status_code == 200
    assert missing.json()["applied"] is False

    db_session.expire_all()
    refund = db_session.get(Refund, pending.id)
    assert refund is not None
    assert refund.status == "processed"
    assert refund.provider_refund_id == "re_stale_1"
    refreshed_payment = db_session.get(Payment, payment.id)
    assert refreshed_payment is not None
    assert refreshed_payment.refunded_cents == 79900
    ignored = db_session.scalar(
        select(WebhookEvent).where(WebhookEvent.event_id == "evt_refund_unknown")
    )
    assert ignored is not None and ignored.status == "ignored"


def test_failed_refund_is_rerecorded_pending_only_within_remaining_balance(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(db_session, "rereserve@example.com", plan_key="starter")
    payment = _create_paid_payment(db_session, user)
    payment.refunded_cents = 70000
    too_large = Refund(
        user_id=user.id,
        payment_id=payment.id,
        invoice_id=payment.invoice_id,
        provider="stripe",
        provider_refund_id="re_retry_too_large",
        amount_cents=20000,
        currency="PHP",
        reason="first attempt failed",
        status="failed",
    )
    db_session.add(too_large)
    db_session.commit()
    db_session.refresh(too_large)

    rejected_event = {
        "id": "evt_rereserve_rejected",
        "type": "refund.updated",
        "data": {
            "object": {
                "id": "re_retry_too_large",
                "status": "pending",
                "amount": 20000,
            }
        },
    }
    rejected = _post_webhook(client, rejected_event)
    assert rejected.status_code == 200
    assert rejected.json()["applied"] is False
    db_session.expire_all()
    still_failed = db_session.get(Refund, too_large.id)
    assert still_failed is not None and still_failed.status == "failed"
    payment_after = db_session.get(Payment, payment.id)
    assert payment_after is not None and payment_after.refunded_cents == 70000

    allowed = Refund(
        user_id=user.id,
        payment_id=payment.id,
        invoice_id=payment.invoice_id,
        provider="stripe",
        amount_cents=5000,
        currency="PHP",
        reason="smaller retry",
        status="failed",
    )
    db_session.add(allowed)
    db_session.commit()
    db_session.refresh(allowed)
    retry_event = {
        "id": "evt_rereserve_allowed",
        "type": "refund.updated",
        "data": {
            "object": {
                "id": "re_retry_allowed",
                "status": "pending",
                "amount": 5000,
                "metadata": {"palaro_refund_id": str(allowed.id)},
            }
        },
    }
    accepted = _post_webhook(client, retry_event)
    assert accepted.status_code == 200
    assert accepted.json()["applied"] is True
    db_session.expire_all()
    reserved = db_session.get(Refund, allowed.id)
    assert reserved is not None
    assert reserved.status == "pending"
    assert reserved.provider_refund_id == "re_retry_allowed"
    payment_reserved = db_session.get(Payment, payment.id)
    assert payment_reserved is not None
    assert payment_reserved.refunded_cents == 75000


def test_invoice_payment_failure_and_recovery_updates_subscription(
    client, db_session, monkeypatch
) -> None:
    _enable_billing(monkeypatch)
    ensure_default_plans(db_session)
    user = _user(db_session, "dunning@example.com", plan_key="starter")
    now = datetime.now(UTC)
    start = int(now.timestamp())
    end = int((now + timedelta(days=30)).timestamp())
    period_end = datetime.fromtimestamp(end, tz=UTC)
    subscription = Subscription(
        user_id=user.id,
        plan_id=_plan(db_session, "pro").id,
        provider="stripe",
        provider_customer_id="cus_dunning",
        provider_subscription_id="sub_dunning",
        status="active",
        current_period_start=datetime.fromtimestamp(start, tz=UTC),
        current_period_end=datetime.fromtimestamp(end, tz=UTC),
    )
    db_session.add(subscription)
    db_session.commit()
    db_session.refresh(subscription)

    failed_event = {
        "id": "evt_invoice_failed_dun",
        "type": "invoice.payment_failed",
        "data": {
            "object": {
                "id": "in_dunning_1",
                "subscription": "sub_dunning",
                "amount_due": 79900,
                "amount_paid": 0,
                "subtotal": 79900,
                "tax": 0,
                "total": 79900,
                "currency": "php",
            }
        },
    }
    assert _post_webhook(client, failed_event).status_code == 200
    db_session.expire_all()
    past_due = db_session.get(Subscription, subscription.id)
    assert past_due is not None and past_due.status == "past_due"
    failed_invoice = db_session.scalar(
        select(Invoice).where(Invoice.provider_invoice_id == "in_dunning_1")
    )
    assert failed_invoice is not None
    assert failed_invoice.status == "open"
    assert failed_invoice.total_cents == 79900
    assert (
        db_session.scalar(
            select(Payment).where(Payment.user_id == user.id)
        )
        is None
    )

    paid_event = {
        "id": "evt_invoice_paid_dun",
        "type": "invoice.paid",
        "data": {
            "object": {
                "id": "in_dunning_1",
                "subscription": "sub_dunning",
                "payment_intent": "pi_dunning_recovered",
                "amount_paid": 79900,
                "subtotal": 79900,
                "tax": 0,
                "total": 79900,
                "currency": "php",
                "lines": {"data": [{"period": {"start": start, "end": end}}]},
                "status_transitions": {"paid_at": start},
            }
        },
    }
    assert _post_webhook(client, paid_event).status_code == 200
    db_session.expire_all()
    recovered_invoice = db_session.get(Invoice, failed_invoice.id)
    assert recovered_invoice is not None
    assert recovered_invoice.status == "paid"
    assert recovered_invoice.amount_paid_cents == 79900
    payment = db_session.scalar(
        select(Payment).where(
            Payment.provider_payment_id == "pi_dunning_recovered"
        )
    )
    assert payment is not None
    assert payment.amount_cents == 79900
    entitlement = db_session.scalar(
        select(Entitlement).where(Entitlement.subscription_id == subscription.id)
    )
    assert entitlement is not None
    assert ensure_utc(entitlement.ends_at) == period_end

    recovered_event = {
        "id": "evt_sub_recovered_dun",
        "type": "customer.subscription.updated",
        "data": {
            "object": {
                "id": "sub_dunning",
                "customer": "cus_dunning",
                "status": "active",
                "start_date": start,
                "current_period_end": end,
                "cancel_at_period_end": False,
            }
        },
    }
    assert _post_webhook(client, recovered_event).status_code == 200
    db_session.expire_all()
    active = db_session.get(Subscription, subscription.id)
    assert active is not None and active.status == "active"
    recovered_user = db_session.get(User, user.id)
    assert recovered_user is not None
    assert ensure_utc(recovered_user.access_expires_at) == period_end
