"""Authentication, access-window, and admin API tests."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import (
    ensure_utc,
    hash_password,
    new_token,
    token_hash,
)
from app.core.totp import code_at, new_secret
from app.db.session import get_db
from app.main import create_app
from app.models import EmailOutbox, Invite, Plan, User, UserSession
from app.services import rate_limit
from app.services.plans import ensure_default_plans

PASSWORD = "correct horse battery"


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
    password: str | None = PASSWORD,
    plan_key: str | None = "elite",
    role: str = "user",
    status: str = "active",
    expires_in: timedelta | None = timedelta(days=30),
    starts_in: timedelta | None = None,
) -> User:
    now = datetime.now(UTC)
    user = User(
        email=email,
        name=email.split("@")[0],
        password_hash=hash_password(password) if password else None,
        role=role,
        status=status,
        plan_id=_plan(db, plan_key).id if plan_key else None,
        access_starts_at=now + starts_in if starts_in else now,
        access_expires_at=now + expires_in if expires_in else None,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _csrf(client: TestClient) -> dict[str, str]:
    return {"X-CSRF-Token": client.cookies.get(settings.auth_csrf_cookie_name)}


def _login(client: TestClient, email: str, password: str = PASSWORD):
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )


def test_health_is_public_but_data_requires_login(client) -> None:
    assert client.get("/health").status_code == 200
    response = client.get("/api/v1/games")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "not_authenticated"


def test_login_me_and_logout_flow(client, db_session) -> None:
    _user(db_session, "user@example.com")

    assert _login(client, "user@example.com").status_code == 200
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["email"] == "user@example.com"
    assert me.json()["user"]["status"] == "active"

    assert client.get("/api/v1/games").status_code == 200
    assert client.post("/api/v1/auth/logout", headers=_csrf(client)).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_login_rejects_bad_password_and_unknown_email(client, db_session) -> None:
    _user(db_session, "user@example.com")

    bad = _login(client, "user@example.com", "wrong password")
    assert bad.status_code == 401
    assert bad.json()["detail"]["code"] == "invalid_credentials"

    unknown = _login(client, "nobody@example.com", PASSWORD)
    assert unknown.status_code == 401
    assert unknown.json()["detail"]["code"] == "invalid_credentials"


def test_login_is_rate_limited_per_client(
    client, db_session, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_login_per_minute", 2)
    monkeypatch.setattr(rate_limit.time, "monotonic", lambda: 1_000_000.0)
    _user(db_session, "user@example.com")

    assert _login(client, "user@example.com").status_code == 200
    assert _login(client, "user@example.com").status_code == 200
    blocked = _login(client, "user@example.com")
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "rate_limited"


def _login_with_two_factor(
    client: TestClient, email: str, secret: str, password: str = PASSWORD
):
    first = _login(client, email, password)
    assert first.status_code == 200
    body = first.json()
    assert body["two_factor_required"] is True
    assert settings.auth_cookie_name not in first.cookies
    return client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": body["challenge_token"],
            "code": code_at(secret),
        },
    )


def test_two_factor_secret_is_encrypted_at_rest(
    client, db_session, monkeypatch
) -> None:
    monkeypatch.setattr(
        settings, "field_encryption_key", "endpoint-encryption-key"
    )
    user = _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    setup = client.post("/api/v1/auth/2fa/setup", headers=_csrf(client))
    assert setup.status_code == 200
    secret = setup.json()["secret"]

    db_session.expire_all()
    stored = db_session.get(User, user.id)
    assert stored is not None
    assert stored.totp_secret is not None
    assert stored.totp_secret.startswith("enc:v2:")
    assert secret not in stored.totp_secret

    enabled = client.post(
        "/api/v1/auth/2fa/enable",
        # Use the previous step so the same code is not replayed by the
        # login verification below; replay protection consumes each step.
        json={"code": code_at(secret, time.time() - 30)},
        headers=_csrf(client),
    )
    assert enabled.status_code == 200

    client.post("/api/v1/auth/logout", headers=_csrf(client))
    challenge = _login(client, "admin@example.com")
    assert challenge.json()["two_factor_required"] is True

    verified = client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": challenge.json()["challenge_token"],
            "code": code_at(secret),
        },
    )
    assert verified.status_code == 200


def test_two_factor_login_challenge_flow(client, db_session) -> None:
    secret = new_secret()
    user = _user(db_session, "user@example.com")
    user.totp_secret = secret
    user.totp_enabled_at = datetime.now(UTC)
    db_session.commit()

    challenge = _login(client, "user@example.com")
    assert challenge.status_code == 200
    body = challenge.json()
    assert body["two_factor_required"] is True
    assert body["challenge_token"]
    assert settings.auth_cookie_name not in challenge.cookies
    assert client.get("/api/v1/auth/me").status_code == 401

    wrong = client.post(
        "/api/v1/auth/2fa/verify",
        json={"challenge_token": body["challenge_token"], "code": "000000"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["detail"]["code"] == "invalid_code"

    verified = client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": body["challenge_token"],
            "code": code_at(secret),
        },
    )
    assert verified.status_code == 200
    assert verified.json()["user"]["two_factor_enabled"] is True
    assert client.get("/api/v1/auth/me").status_code == 200

    db_session.expire_all()
    session = db_session.scalar(
        select(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.two_factor_verified.is_(True),
        )
    )
    assert session is not None
    assert ensure_utc(session.expires_at) > datetime.now(UTC) + timedelta(days=1)


def test_admin_2fa_setup_is_required_for_admin_routes(
    client, db_session, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "admin_require_2fa", True)
    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    blocked = client.get("/api/v1/admin/users")
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "admin_2fa_required"

    setup = client.post("/api/v1/auth/2fa/setup", headers=_csrf(client))
    assert setup.status_code == 200
    secret = setup.json()["secret"]
    assert setup.json()["otpauth_uri"].startswith("otpauth://totp/")

    enabled = client.post(
        "/api/v1/auth/2fa/enable",
        json={"code": code_at(secret)},
        headers=_csrf(client),
    )
    assert enabled.status_code == 200
    assert enabled.json()["enabled"] is True
    assert client.get("/api/v1/admin/users").status_code == 200

    # Once enrolled, the next sign-in needs the code.
    client.post("/api/v1/auth/logout", headers=_csrf(client))
    assert _login(client, "admin@example.com").json()["two_factor_required"] is True


def test_required_admin_2fa_cannot_be_disabled(client, db_session, monkeypatch) -> None:
    monkeypatch.setattr(settings, "admin_require_2fa", True)
    secret = new_secret()
    admin = _user(db_session, "admin@example.com", role="admin")
    admin.totp_secret = secret
    admin.totp_enabled_at = datetime.now(UTC)
    db_session.commit()

    assert _login_with_two_factor(client, "admin@example.com", secret).status_code == 200
    disabled = client.post(
        "/api/v1/auth/2fa/disable",
        json={"password": PASSWORD, "code": code_at(secret)},
        headers=_csrf(client),
    )
    assert disabled.status_code == 400
    assert disabled.json()["detail"]["code"] == "admin_2fa_required"


def test_two_factor_setup_requires_csrf(client, db_session) -> None:
    _user(db_session, "user@example.com")
    assert _login(client, "user@example.com").status_code == 200
    response = client.post("/api/v1/auth/2fa/setup")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "csrf_failed"


def test_admin_without_a_plan_can_still_manage_the_service(
    client, db_session
) -> None:
    _user(
        db_session,
        "admin@example.com",
        role="admin",
        plan_key=None,
        expires_in=None,
    )

    assert _login(client, "admin@example.com").status_code == 200
    assert client.get("/api/v1/admin/users").status_code == 200
    assert client.get("/api/v1/games").status_code == 200


def test_expired_access_can_sign_in_to_renew_but_not_read_data(
    client, db_session
) -> None:
    user = _user(db_session, "user@example.com")
    assert _login(client, "user@example.com").status_code == 200

    user.access_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()

    response = client.get("/api/v1/games")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "access_expired"

    # An expired customer must still be able to reach billing and account
    # screens, so login and /auth/me stay available.
    assert _login(client, "user@example.com").status_code == 200
    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["status"] == "expired"


def test_expired_access_with_two_factor_can_sign_in_to_renew(
    client, db_session
) -> None:
    secret = new_secret()
    user = _user(db_session, "user@example.com")
    user.totp_secret = secret
    user.totp_enabled_at = datetime.now(UTC)
    user.access_expires_at = datetime.now(UTC) - timedelta(minutes=1)
    db_session.commit()

    verified = _login_with_two_factor(client, "user@example.com", secret)
    assert verified.status_code == 200
    assert verified.json()["user"]["status"] == "expired"

    me = client.get("/api/v1/auth/me")
    assert me.status_code == 200
    assert me.json()["user"]["status"] == "expired"

    games = client.get("/api/v1/games")
    assert games.status_code == 403
    assert games.json()["detail"]["code"] == "access_expired"


def test_suspended_access_is_rejected(client, db_session) -> None:
    user = _user(db_session, "user@example.com")
    assert _login(client, "user@example.com").status_code == 200

    user.status = "suspended"
    db_session.commit()

    response = client.get("/api/v1/auth/me")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "account_suspended"
    assert _login(client, "user@example.com").status_code == 403


def test_scheduled_access_can_sign_in_but_cannot_read_data(
    client, db_session
) -> None:
    _user(db_session, "user@example.com", starts_in=timedelta(days=2))

    assert _login(client, "user@example.com").status_code == 200
    response = client.get("/api/v1/games")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "access_not_started"


def test_activation_consumes_a_single_use_invite(client, db_session) -> None:
    user = _user(
        db_session,
        "invitee@example.com",
        password=None,
        status="pending",
    )
    raw = new_token()
    db_session.add(
        Invite(
            user_id=user.id,
            token_hash=token_hash(raw),
            purpose="invite",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    db_session.commit()

    activated = client.post(
        "/api/v1/auth/activate",
        json={"token": raw, "password": "a long enough password"},
    )
    assert activated.status_code == 200
    assert activated.json()["user"]["status"] == "active"
    db_session.refresh(user)
    assert user.status == "active"
    assert user.password_hash is not None

    reused = client.post(
        "/api/v1/auth/activate",
        json={"token": raw, "password": "another long password"},
    )
    assert reused.status_code == 400
    assert reused.json()["detail"]["code"] == "invalid_invite"


def test_activation_enforces_password_policy(client, db_session) -> None:
    user = _user(
        db_session,
        "invitee@example.com",
        password=None,
        status="pending",
    )
    raw = new_token()
    db_session.add(
        Invite(
            user_id=user.id,
            token_hash=token_hash(raw),
            purpose="invite",
            expires_at=datetime.now(UTC) + timedelta(hours=1),
        )
    )
    db_session.commit()

    response = client.post(
        "/api/v1/auth/activate", json={"token": raw, "password": "short"}
    )
    assert response.status_code == 422
    assert user.password_hash is None


def test_regular_users_cannot_reach_admin_routes(client, db_session) -> None:
    _user(db_session, "user@example.com")
    assert _login(client, "user@example.com").status_code == 200

    response = client.get("/api/v1/admin/users")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "admin_required"

    health = client.get("/api/v1/admin/health")
    assert health.status_code == 403
    assert health.json()["detail"]["code"] == "admin_required"


def test_admin_mutations_require_csrf(client, db_session) -> None:
    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    payload = {
        "email": "new@example.com",
        "name": "New User",
        "plan_key": "pro",
        "days": 30,
    }
    blocked = client.post("/api/v1/admin/users", json=payload)
    assert blocked.status_code == 403
    assert blocked.json()["detail"]["code"] == "csrf_failed"

    allowed = client.post(
        "/api/v1/admin/users", json=payload, headers=_csrf(client)
    )
    assert allowed.status_code == 200
    assert allowed.json()["invite_token"]


def test_admin_can_manage_the_full_account_lifecycle(client, db_session) -> None:
    admin = _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.com",
            "name": "Buyer",
            "plan_key": "starter",
            "days": 14,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200
    body = created.json()
    user_id = body["user"]["id"]
    assert body["user"]["status"] == "pending"
    assert body["user"]["plan"]["key"] == "starter"
    assert body["invite_token"]

    changed = client.post(
        f"/api/v1/admin/users/{user_id}/plan",
        json={"plan_key": "pro"},
        headers=_csrf(client),
    )
    assert changed.status_code == 200
    assert changed.json()["user"]["plan"]["key"] == "pro"

    extended = client.post(
        f"/api/v1/admin/users/{user_id}/extend",
        json={"days": 30},
        headers=_csrf(client),
    )
    assert extended.status_code == 200
    assert extended.json()["user"]["days_remaining"] >= 30

    suspended = client.post(
        f"/api/v1/admin/users/{user_id}/suspend",
        json={"reason": "chargeback"},
        headers=_csrf(client),
    )
    assert suspended.status_code == 200
    assert suspended.json()["user"]["status"] == "suspended"

    reactivated = client.post(
        f"/api/v1/admin/users/{user_id}/reactivate", headers=_csrf(client)
    )
    assert reactivated.status_code == 200
    assert reactivated.json()["user"]["status"] == "pending"

    audit = client.get("/api/v1/admin/audit")
    assert audit.status_code == 200
    actions = {event["action"] for event in audit.json()}
    assert {
        "user_created",
        "plan_changed",
        "user_extended",
        "user_suspended",
        "user_reactivated",
    } <= actions

    # Admins cannot suspend themselves.
    blocked = client.post(
        f"/api/v1/admin/users/{admin.id}/suspend",
        json={"reason": "oops"},
        headers=_csrf(client),
    )
    assert blocked.status_code == 400
    assert blocked.json()["detail"]["code"] == "cannot_suspend_self"


def test_admin_can_queue_an_activation_link_in_the_outbox(
    client, db_session, monkeypatch
) -> None:
    from app.services import mail

    sent: list[dict] = []

    def fake_send(**kwargs):
        sent.append(kwargs)

    monkeypatch.setattr(mail, "send_email", fake_send)
    monkeypatch.setattr(mail.settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(mail.settings, "smtp_from", "access@palaro.local")
    monkeypatch.setattr(mail.settings, "public_app_url", "https://palaro.local")
    monkeypatch.setattr(mail.settings, "email_send_inline", False)

    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.com",
            "name": "Buyer",
            "plan_key": "pro",
            "days": 30,
            "send_email": True,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200
    body = created.json()
    assert body["email_sent"] is False
    assert body["email_queued"] is True
    assert body["email_error"] is None
    assert not sent

    db_session.expire_all()
    outbox = db_session.scalar(
        select(EmailOutbox).where(EmailOutbox.to_email == "buyer@example.com")
    )
    assert outbox is not None
    assert outbox.template == "invite"
    assert outbox.status == "queued"
    assert body["invite_token"] in outbox.context["link"]

    flushed = mail.flush_outbox(db_session)
    assert flushed == {"sent": 1, "failed": 0, "skipped": False}
    assert sent and sent[0]["to"] == "buyer@example.com"
    assert body["invite_token"] in sent[0]["text"]
    db_session.expire_all()
    refreshed = db_session.get(EmailOutbox, outbox.id)
    assert refreshed is not None
    assert refreshed.status == "sent"

    settings_response = client.get("/api/v1/admin/settings")
    assert settings_response.status_code == 200
    assert settings_response.json()["email_configured"] is True


def test_invite_email_failure_keeps_the_copyable_link(
    client, db_session, monkeypatch
) -> None:
    from app.services import mail

    def fail_send(**kwargs):
        raise mail.MailError("Could not send email: connection refused")

    monkeypatch.setattr(mail, "send_email", fail_send)
    monkeypatch.setattr(mail.settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(mail.settings, "smtp_from", "access@palaro.local")
    monkeypatch.setattr(mail.settings, "email_send_inline", True)

    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.com",
            "plan_key": "pro",
            "days": 30,
            "send_email": True,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200
    body = created.json()
    assert body["invite_token"]
    assert body["email_sent"] is False
    assert body["email_queued"] is False
    assert "connection refused" in body["email_error"]
    db_session.expire_all()
    outbox = db_session.scalar(
        select(EmailOutbox).where(EmailOutbox.to_email == "buyer@example.com")
    )
    assert outbox is not None
    assert outbox.status == "failed"
    assert "connection refused" in outbox.last_error


def test_admin_password_reset_queues_a_reset_email(
    client, db_session, monkeypatch
) -> None:
    from app.services import mail

    monkeypatch.setattr(mail.settings, "smtp_host", "smtp.resend.com")
    monkeypatch.setattr(mail.settings, "smtp_from", "access@palaro.local")
    monkeypatch.setattr(mail.settings, "email_send_inline", False)

    _user(db_session, "admin@example.com", role="admin")
    target = _user(db_session, "buyer@example.com")
    assert _login(client, "admin@example.com").status_code == 200
    reset = client.post(
        f"/api/v1/admin/users/{target.id}/reset-password",
        json={"send_email": True},
        headers=_csrf(client),
    )
    assert reset.status_code == 200
    body = reset.json()
    assert body["email_sent"] is False
    assert body["email_queued"] is True
    db_session.expire_all()
    outbox = db_session.scalar(
        select(EmailOutbox).where(EmailOutbox.to_email == "buyer@example.com")
    )
    assert outbox is not None
    assert outbox.template == "reset"
    assert outbox.status == "queued"
    assert body["invite_token"] in outbox.context["link"]


def test_invite_email_is_skipped_when_smtp_is_not_configured(
    client, db_session, monkeypatch
) -> None:
    from app.services import mail

    monkeypatch.setattr(mail.settings, "smtp_host", "")
    monkeypatch.setattr(mail.settings, "smtp_from", "")

    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.com",
            "plan_key": "pro",
            "days": 30,
            "send_email": True,
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200
    body = created.json()
    assert body["invite_token"]
    assert body["email_sent"] is False
    assert body["email_queued"] is False
    assert "not configured" in body["email_error"]
    assert (
        db_session.scalar(
            select(EmailOutbox).where(
                EmailOutbox.to_email == "buyer@example.com"
            )
        )
        is None
    )


def test_admin_user_detail_includes_history_and_editable_notes(
    client, db_session
) -> None:
    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    created = client.post(
        "/api/v1/admin/users",
        json={
            "email": "buyer@example.com",
            "name": "Buyer",
            "plan_key": "starter",
            "days": 14,
            "notes": "Initial note",
        },
        headers=_csrf(client),
    )
    assert created.status_code == 200
    user_id = created.json()["user"]["id"]

    changed = client.post(
        f"/api/v1/admin/users/{user_id}/plan",
        json={"plan_key": "elite"},
        headers=_csrf(client),
    )
    assert changed.status_code == 200

    detail = client.get(f"/api/v1/admin/users/{user_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["created_by"] == "admin@example.com"
    assert body["active_sessions"] == 0
    actions = {event["action"] for event in body["events"]}
    assert {"user_created", "plan_changed"} <= actions
    assert {entry["plan_key"] for entry in body["entitlements"]} >= {
        "starter",
        "elite",
    }
    assert body["invites"]
    assert body["invites"][0]["used_at"] is None

    notes = client.patch(
        f"/api/v1/admin/users/{user_id}/notes",
        json={"notes": "Paid by bank transfer"},
        headers=_csrf(client),
    )
    assert notes.status_code == 200
    assert notes.json()["notes"] == "Paid by bank transfer"

    refreshed = client.get(f"/api/v1/admin/users/{user_id}")
    assert refreshed.status_code == 200
    refreshed_body = refreshed.json()
    assert refreshed_body["notes"] == "Paid by bank transfer"
    assert "user_notes_updated" in {
        event["action"] for event in refreshed_body["events"]
    }


def test_admin_health_reports_pipeline_state_and_missing_files(
    client, db_session, monkeypatch, tmp_path
) -> None:
    from app.services import admin_health

    _user(db_session, "admin@example.com", role="admin")
    assert _login(client, "admin@example.com").status_code == 200

    response = client.get("/api/v1/admin/health")
    assert response.status_code == 200
    body = response.json()
    assert body["overall"] in {"ok", "warning", "error"}
    assert {
        "scoreboard",
        "odds",
        "scheduler",
        "models",
        "accounts",
        "email",
        "billing",
    } <= set(body)
    assert body["accounts"]["total"] >= 1
    assert body["scoreboard"]["horizon_days"] >= 1

    monkeypatch.setattr(admin_health, "REPORT_DIR", tmp_path)
    missing = client.get("/api/v1/admin/health")
    assert missing.status_code == 200
    missing_body = missing.json()
    assert missing_body["odds"]["status"] == "error"
    assert missing_body["scheduler"]["status"] == "warning"


def test_starters_are_gated_out_of_archive_and_parlay(client, db_session) -> None:
    _user(db_session, "starter@example.com", plan_key="starter")
    assert _login(client, "starter@example.com").status_code == 200

    parlay = client.post(
        "/api/v1/parlay",
        json={"legs": [{"player_id": 1, "stat": "points", "line": 24.5}]},
    )
    assert parlay.status_code == 403
    assert parlay.json()["detail"]["code"] == "upgrade_required"

    archive = client.get(
        "/api/v1/teams/AAA", params={"all_seasons": "true"}
    )
    assert archive.status_code == 403
    assert archive.json()["detail"]["code"] == "upgrade_required"


def test_starter_session_limit_and_revoke(client, db_session) -> None:
    _user(db_session, "starter@example.com", plan_key="starter")

    assert _login(client, "starter@example.com").status_code == 200
    assert _login(client, "starter@example.com").status_code == 200

    sessions = client.get("/api/v1/auth/sessions")
    assert sessions.status_code == 200
    assert len(sessions.json()) == 1
    current = sessions.json()[0]
    assert current["current"] is True

    revoked = client.post(
        f"/api/v1/auth/sessions/{current['id']}/revoke", headers=_csrf(client)
    )
    assert revoked.status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401


def test_admin_session_revoke_forces_logout(client, db_session) -> None:
    _user(db_session, "admin@example.com", role="admin")
    victim = _user(db_session, "victim@example.com")

    # Victim signs in and gets a session.
    victim_client = TestClient(client.app)
    assert _login(victim_client, "victim@example.com").status_code == 200
    assert victim_client.get("/api/v1/auth/me").status_code == 200

    assert _login(client, "admin@example.com").status_code == 200
    revoked = client.post(
        f"/api/v1/admin/users/{victim.id}/revoke-sessions", headers=_csrf(client)
    )
    assert revoked.status_code == 200
    assert victim_client.get("/api/v1/auth/me").status_code == 401
    victim_client.close()

    assert db_session.scalar(
        select(UserSession).where(UserSession.user_id == victim.id)
    ) is not None
