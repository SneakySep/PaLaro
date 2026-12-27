"""Observability regression tests: request IDs, logs, and ops health."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.logging import (
    JsonFormatter,
    RequestIdFilter,
    reset_request_id,
    set_request_id,
)
from app.main import create_app
from app.models import (
    EmailOutbox,
    Payment,
    Refund,
    Subscription,
    User,
    WebhookEvent,
)
from app.services.admin_health import get_admin_health


def test_responses_echo_or_generate_request_id() -> None:
    app = create_app()
    with TestClient(app) as client:
        echoed = client.get("/health", headers={"X-Request-ID": "trace-abc-123"})
        assert echoed.headers["x-request-id"] == "trace-abc-123"

        generated = client.get("/health")
        assert len(generated.headers["x-request-id"]) == 32

        rejected = client.get("/health", headers={"X-Request-ID": "bad value!"})
        assert rejected.headers["x-request-id"] != "bad value!"
        assert len(rejected.headers["x-request-id"]) == 32


def test_errors_are_logged_with_request_context(caplog) -> None:
    app = create_app()
    caplog.set_level(logging.INFO, logger="app.requests")
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/does-not-exist", headers={"X-Request-ID": "req-warn-1"}
        )
    assert response.status_code == 404
    entries = [
        record
        for record in caplog.records
        if record.name == "app.requests" and "does-not-exist" in record.getMessage()
    ]
    assert entries
    assert entries[0].levelno == logging.WARNING
    assert "status=404" in entries[0].getMessage()
    assert "duration_ms=" in entries[0].getMessage()
    assert "client=" in entries[0].getMessage()


def test_health_probes_are_not_logged_at_info(caplog) -> None:
    app = create_app()
    caplog.set_level(logging.INFO, logger="app.requests")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    assert not [
        record
        for record in caplog.records
        if record.name == "app.requests" and "/health" in record.getMessage()
    ]


def test_json_formatter_includes_request_id_and_exception() -> None:
    token = set_request_id("req-json-1")
    try:
        try:
            raise ValueError("boom")
        except ValueError:
            record = logging.LogRecord(
                "app.test",
                logging.ERROR,
                __file__,
                1,
                "failed %s",
                ("thing",),
                exc_info=sys.exc_info(),
            )
            RequestIdFilter().filter(record)
            payload = json.loads(JsonFormatter().format(record))
    finally:
        reset_request_id(token)
    assert payload["level"] == "ERROR"
    assert payload["logger"] == "app.test"
    assert payload["message"] == "failed thing"
    assert payload["request_id"] == "req-json-1"
    assert "ValueError: boom" in payload["exception"]


def test_admin_health_reports_email_backlog_and_billing_failures(
    db_session, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(settings, "smtp_from", "access@palaro.local")
    now = datetime.now(UTC)

    db_session.add(
        EmailOutbox(
            to_email="buyer@example.com",
            template="invite",
            subject="Invite",
            status="queued",
            created_at=now - timedelta(hours=2),
        )
    )
    db_session.add(
        WebhookEvent(
            provider="stripe",
            event_id="evt_failed_health",
            event_type="invoice.paid",
            status="failed",
            received_at=now,
            last_error="boom",
        )
    )
    user = User(email="buyer@example.com", name="Buyer", status="active")
    db_session.add(user)
    db_session.flush()
    payment = Payment(
        user_id=user.id,
        provider="stripe",
        provider_payment_id="pi_health",
        amount_cents=1000,
        currency="PHP",
        status="paid",
    )
    db_session.add(payment)
    db_session.flush()
    db_session.add(
        Refund(
            user_id=user.id,
            payment_id=payment.id,
            provider="stripe",
            amount_cents=1000,
            currency="PHP",
            status="failed",
        )
    )
    db_session.add(
        Subscription(
            user_id=user.id,
            provider="stripe",
            provider_subscription_id="sub_health",
            status="past_due",
        )
    )
    db_session.commit()

    health = get_admin_health(db_session)
    assert health["email"]["status"] == "error"
    assert health["email"]["queued"] == 1
    assert health["email"]["oldest_queued_minutes"] >= 120
    assert health["billing"]["status"] == "error"
    assert health["billing"]["failed_webhooks"] == 1
    assert health["billing"]["past_due_subscriptions"] == 1
    assert health["billing"]["failed_refunds"] == 1
    assert health["overall"] == "error"


def test_admin_health_flags_missing_smtp_and_warns_on_past_due(
    db_session, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "smtp_from", "")
    db_session.add(
        EmailOutbox(
            to_email="buyer@example.com",
            template="invite",
            subject="Invite",
            status="queued",
        )
    )
    user = User(email="buyer2@example.com", name="Buyer", status="active")
    db_session.add(user)
    db_session.flush()
    db_session.add(
        Subscription(
            user_id=user.id,
            provider="stripe",
            provider_subscription_id="sub_past_due",
            status="past_due",
        )
    )
    db_session.commit()

    health = get_admin_health(db_session)
    assert health["email"]["status"] == "error"
    assert "SMTP is not configured" in health["email"]["detail"]
    assert health["billing"]["status"] == "warning"
    assert health["billing"]["past_due_subscriptions"] == 1
