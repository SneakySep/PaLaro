"""Self-serve signup, email verification, and password reset tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import hash_password
from app.db.session import get_db
from app.main import create_app
from app.models import EmailOutbox, LegalAcceptance, Plan, User
from app.services.plans import ensure_default_plans

PASSWORD = "correct horse battery"
NEW_PASSWORD = "a much better password"


@pytest.fixture
def client(db_session, monkeypatch):
    ensure_default_plans(db_session)
    monkeypatch.setattr(settings, "signup_enabled", True)
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
    monkeypatch.setattr(settings, "email_send_inline", False)
    monkeypatch.setattr(settings, "turnstile_secret_key", "")
    monkeypatch.setattr(settings, "turnstile_site_key", "")
    monkeypatch.setattr(settings, "signup_access_code", "")
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _signup_body(email: str = "new@example.com", **overrides) -> dict:
    body = {
        "email": email,
        "password": PASSWORD,
        "name": "New Bettor",
        "accept_terms": True,
        "age_confirmed": True,
    }
    body.update(overrides)
    return body


def _plan(db, key: str = "starter") -> Plan:
    plan = db.scalar(select(Plan).where(Plan.key == key))
    assert plan is not None
    return plan


def _active_user(db, email: str = "member@example.com") -> User:
    now = datetime.now(UTC)
    user = User(
        email=email,
        name="Member",
        password_hash=hash_password(PASSWORD),
        role="user",
        status="active",
        plan_id=_plan(db).id,
        access_starts_at=now,
        access_expires_at=now + timedelta(days=30),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _emails(db, email: str, template: str) -> list[EmailOutbox]:
    return list(
        db.execute(
            select(EmailOutbox)
            .where(
                EmailOutbox.to_email == email,
                EmailOutbox.template == template,
            )
            .order_by(EmailOutbox.id.asc())
        )
        .scalars()
        .all()
    )


def _token(record: EmailOutbox) -> str:
    link = record.context["link"]
    token = parse_qs(urlparse(link).query).get("token")
    assert token, f"email link has no token: {link}"
    return token[0]


def test_signup_can_be_disabled(client, monkeypatch) -> None:
    monkeypatch.setattr(settings, "signup_enabled", False)
    response = client.post("/api/v1/auth/signup", json=_signup_body())
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "signup_disabled"


def test_signup_requires_terms_and_age(client) -> None:
    terms = client.post(
        "/api/v1/auth/signup",
        json=_signup_body(accept_terms=False),
    )
    assert terms.status_code == 400
    assert terms.json()["detail"]["code"] == "terms_required"

    age = client.post(
        "/api/v1/auth/signup",
        json=_signup_body(age_confirmed=False),
    )
    assert age.status_code == 400
    assert age.json()["detail"]["code"] == "age_required"


def test_signup_verify_then_renew_flow(client, db_session) -> None:
    response = client.post(
        "/api/v1/auth/signup",
        json=_signup_body(
            utm_source="facebook",
            utm_campaign="launch",
        ),
    )
    assert response.status_code == 202
    assert response.json()["status"] == "check_email"

    user = db_session.scalar(select(User).where(User.email == "new@example.com"))
    assert user is not None
    assert user.status == "pending_verification"
    assert user.email_verified_at is None
    assert user.plan_id is None
    assert user.referral_code
    assert user.utm_source == "facebook"
    assert user.utm_campaign == "launch"

    acceptance = db_session.scalar(
        select(LegalAcceptance).where(LegalAcceptance.user_id == user.id)
    )
    assert acceptance is not None
    assert acceptance.document == "terms"
    assert acceptance.version == settings.terms_version
    accepted_documents = {
        row.document
        for row in db_session.execute(
            select(LegalAcceptance).where(
                LegalAcceptance.user_id == user.id
            )
        )
        .scalars()
        .all()
    }
    assert accepted_documents == {"terms", "privacy"}

    verify_emails = _emails(db_session, "new@example.com", "verify_email")
    assert len(verify_emails) == 1
    token = _token(verify_emails[0])

    blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "new@example.com", "password": PASSWORD},
    )
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "email_verification_required"

    verified = client.post(
        "/api/v1/auth/verify-email", json={"token": token}
    )
    assert verified.status_code == 200
    assert verified.json()["status"] == "verified"

    db_session.expire_all()
    user = db_session.scalar(select(User).where(User.email == "new@example.com"))
    assert user is not None
    assert user.status == "inactive"
    assert user.email_verified_at is not None
    assert len(_emails(db_session, "new@example.com", "welcome")) == 1

    login = client.post(
        "/api/v1/auth/login",
        json={"email": "new@example.com", "password": PASSWORD},
    )
    assert login.status_code == 200
    assert login.json()["user"]["status"] == "inactive"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["status"] == "inactive"

    games = client.get("/api/v1/games")
    assert games.status_code == 403
    assert games.json()["detail"]["code"] == "subscription_required"

    billing = client.get("/api/v1/billing/plans")
    assert billing.status_code == 200
    assert billing.json()["enabled"] is False

    replay = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert replay.status_code == 400


def test_signup_is_generic_for_duplicate_addresses(client, db_session) -> None:
    _active_user(db_session, "member@example.com")
    response = client.post(
        "/api/v1/auth/signup",
        json=_signup_body("member@example.com"),
    )
    assert response.status_code == 202
    assert response.json()["status"] == "check_email"
    assert _emails(db_session, "member@example.com", "verify_email") == []

    first = client.post(
        "/api/v1/auth/signup",
        json=_signup_body("pending@example.com"),
    )
    assert first.status_code == 202
    second = client.post(
        "/api/v1/auth/signup",
        json=_signup_body("pending@example.com"),
    )
    assert second.status_code == 202
    assert len(_emails(db_session, "pending@example.com", "verify_email")) == 2


def test_resend_verification_only_emails_pending_accounts(
    client, db_session
) -> None:
    _active_user(db_session, "member@example.com")
    active = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": "member@example.com"},
    )
    assert active.status_code == 200
    assert _emails(db_session, "member@example.com", "verify_email") == []

    client.post(
        "/api/v1/auth/signup", json=_signup_body("pending@example.com")
    )
    assert len(_emails(db_session, "pending@example.com", "verify_email")) == 1
    resent = client.post(
        "/api/v1/auth/resend-verification",
        json={"email": "pending@example.com"},
    )
    assert resent.status_code == 200
    assert len(_emails(db_session, "pending@example.com", "verify_email")) == 2


def test_password_reset_is_generic_and_changes_the_password(
    client, db_session
) -> None:
    user = _active_user(db_session, "member@example.com")

    unknown = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody@example.com"},
    )
    assert unknown.status_code == 200
    assert unknown.json()["status"] == "check_email"
    assert _emails(db_session, "nobody@example.com", "password_reset") == []

    requested = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "member@example.com"},
    )
    assert requested.status_code == 200
    assert requested.json()["status"] == "check_email"
    reset_emails = _emails(db_session, "member@example.com", "password_reset")
    assert len(reset_emails) == 1
    token = _token(reset_emails[0])

    reset = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": NEW_PASSWORD},
    )
    assert reset.status_code == 200

    old = client.post(
        "/api/v1/auth/login",
        json={"email": "member@example.com", "password": PASSWORD},
    )
    assert old.status_code == 401

    new = client.post(
        "/api/v1/auth/login",
        json={"email": "member@example.com", "password": NEW_PASSWORD},
    )
    assert new.status_code == 200
    assert new.json()["user"]["id"] == user.id

    replay = client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "another password entirely"},
    )
    assert replay.status_code == 400


def test_public_config_exposes_only_verified_legal_identity(
    client, monkeypatch
) -> None:
    body = client.get("/api/v1/public/config").json()
    assert body["legal"] == {
        "business_name": "",
        "address": "",
        "registration_number": "",
        "tin": "",
    }

    monkeypatch.setattr(settings, "legal_business_name", "PaLaro Analytics OPC")
    monkeypatch.setattr(settings, "legal_business_address", "Makati City")
    monkeypatch.setattr(settings, "legal_business_registration", "OPC-123456")
    monkeypatch.setattr(settings, "legal_business_tin", "000-000-000-000")

    body = client.get("/api/v1/public/config").json()
    assert body["legal"] == {
        "business_name": "PaLaro Analytics OPC",
        "address": "Makati City",
        "registration_number": "OPC-123456",
        "tin": "000-000-000-000",
    }
