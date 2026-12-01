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
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import (
    CheckoutSession,
    Entitlement,
    Payment,
    Plan,
    Subscription,
    User,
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


def test_webhook_ignores_unknown_sessions(client, monkeypatch) -> None:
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
    assert response.status_code == 200
    assert response.json()["applied"] is False
