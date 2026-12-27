"""Security hardening regression tests.

Covers response security headers, trusted-proxy client-IP resolution, TOTP
replay protection, recovery-code entropy/hashing, session touch throttling,
and rate limiting on the prediction endpoints.
"""

from __future__ import annotations

import hashlib
import time
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from starlette.requests import Request

from app.core.config import settings
from app.core.security import ensure_utc, hash_password
from app.core.totp import code_at, new_secret
from app.db.session import get_db
from app.main import create_app
from app.models import Plan, TwoFactorRecoveryCode, User
from app.services.auth import (
    client_ip,
    consume_recovery_code,
    create_session,
    generate_recovery_codes,
    get_session,
)
from app.services.plans import ensure_default_plans
from app.services.rate_limit import client_host, resolve_client_ip
from tests.conftest import install_test_auth

PASSWORD = "correct horse battery"


@pytest.fixture
def client(db_session):
    ensure_default_plans(db_session)
    app = create_app()
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _user(db, email: str = "user@example.com") -> User:
    plan = db.scalar(select(Plan).where(Plan.key == "elite"))
    assert plan is not None
    now = datetime.now(UTC)
    user = User(
        email=email,
        name=email.split("@")[0],
        password_hash=hash_password(PASSWORD),
        role="user",
        status="active",
        plan_id=plan.id,
        access_starts_at=now,
        access_expires_at=now + timedelta(days=30),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# Security headers
# ---------------------------------------------------------------------------


def test_api_responses_include_security_and_csp_headers() -> None:
    app = create_app()
    with TestClient(app) as test_client:
        response = test_client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert response.headers["permissions-policy"] == (
        "camera=(), microphone=(), geolocation=()"
    )
    assert response.headers["content-security-policy"] == (
        "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'none'"
    )


def test_enabled_docs_get_a_relaxed_csp(monkeypatch) -> None:
    monkeypatch.setattr(settings, "enable_docs", True)
    app = create_app()
    with TestClient(app) as test_client:
        response = test_client.get("/docs")
    assert response.status_code == 200
    csp = response.headers["content-security-policy"]
    assert "cdn.jsdelivr.net" in csp
    assert "script-src" in csp
    assert "frame-ancestors 'none'" in csp


# ---------------------------------------------------------------------------
# Trusted proxy client-IP resolution
# ---------------------------------------------------------------------------


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if forwarded is not None:
        headers.append((b"x-forwarded-for", forwarded.encode("ascii")))
    return Request(
        {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/",
            "raw_path": b"/",
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "client": (peer, 12345),
            "server": ("api.local", 80),
        }
    )


def test_direct_client_cannot_spoof_x_forwarded_for(monkeypatch) -> None:
    monkeypatch.setattr(
        settings, "trusted_proxies", ["127.0.0.1/32", "::1/128"]
    )
    request = _request("203.0.113.50", "198.51.100.99")
    assert resolve_client_ip(request) == "203.0.113.50"
    assert client_host(request) == "203.0.113.50"
    assert client_ip(request) == "203.0.113.50"


def test_trusted_proxy_uses_forwarded_client_ip(monkeypatch) -> None:
    monkeypatch.setattr(
        settings, "trusted_proxies", ["127.0.0.1/32", "::1/128"]
    )
    request = _request("127.0.0.1", "198.51.100.7")
    assert resolve_client_ip(request) == "198.51.100.7"
    assert client_ip(request) == "198.51.100.7"


def test_forwarded_chain_walks_right_to_left_skipping_trusted_hops(
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", ["10.0.0.0/8"])
    # Leftmost entry is attacker-supplied; the nearest untrusted hop is the
    # real client recorded by the trusted proxy chain.
    request = _request(
        "10.0.0.5", "1.2.3.4, 198.51.100.8, 10.0.0.9"
    )
    assert resolve_client_ip(request) == "198.51.100.8"


def test_all_trusted_forwarded_hops_fall_back_to_peer(monkeypatch) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", ["10.0.0.0/8"])
    request = _request("10.0.0.5", "10.1.2.3, 10.4.5.6")
    assert resolve_client_ip(request) == "10.0.0.5"


def test_non_ip_peer_ignores_forwarded_header() -> None:
    request = _request("testclient", "198.51.100.7")
    assert resolve_client_ip(request) == "testclient"


# ---------------------------------------------------------------------------
# TOTP replay protection
# ---------------------------------------------------------------------------


def test_totp_code_cannot_be_replayed_across_login_challenges(
    client, db_session
) -> None:
    secret = new_secret()
    user = _user(db_session)
    user.totp_secret = secret
    user.totp_enabled_at = datetime.now(UTC)
    db_session.commit()

    first = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": PASSWORD},
    )
    assert first.status_code == 200
    code = code_at(secret)
    verified = client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": first.json()["challenge_token"],
            "code": code,
        },
    )
    assert verified.status_code == 200

    logged_out = client.post(
        "/api/v1/auth/logout",
        headers={"X-CSRF-Token": client.cookies.get(settings.auth_csrf_cookie_name)},
    )
    assert logged_out.status_code == 200

    second = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": PASSWORD},
    )
    assert second.json()["two_factor_required"] is True
    replay = client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": second.json()["challenge_token"],
            "code": code,
        },
    )
    assert replay.status_code == 400
    assert replay.json()["detail"]["code"] == "invalid_code"

    # A later time step is still accepted after the replay is rejected.
    next_code = code_at(secret, time.time() + 30)
    accepted = client.post(
        "/api/v1/auth/2fa/verify",
        json={
            "challenge_token": second.json()["challenge_token"],
            "code": next_code,
        },
    )
    assert accepted.status_code == 200


# ---------------------------------------------------------------------------
# Recovery codes
# ---------------------------------------------------------------------------


def test_recovery_codes_have_high_entropy_and_keyed_hashes(db_session) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session)
    codes = generate_recovery_codes(db_session, user)
    assert len(codes) == settings.auth_max_recovery_codes
    assert len(set(codes)) == len(codes)
    for code in codes:
        raw = code.replace("-", "")
        assert len(raw) == 20
        assert raw.isalnum() and raw == raw.lower()

    stored = list(
        db_session.execute(
            select(TwoFactorRecoveryCode).where(
                TwoFactorRecoveryCode.user_id == user.id
            )
        ).scalars()
    )
    assert len(stored) == len(codes)
    for record in stored:
        assert record.code_hash.startswith("pbkdf2_sha256$")
        for code in codes:
            assert code not in record.code_hash

    # Unicode/case/hyphen normalization works, then the code is single-use.
    assert consume_recovery_code(db_session, user, codes[0].upper()) is True
    assert consume_recovery_code(db_session, user, codes[0]) is False
    assert consume_recovery_code(db_session, user, codes[1]) is True
    assert consume_recovery_code(db_session, user, "not-a-real-code") is False


def test_legacy_sha256_recovery_codes_remain_usable(db_session) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session)
    legacy = "abcde-12345"
    db_session.add(
        TwoFactorRecoveryCode(
            user_id=user.id,
            code_hash=hashlib.sha256(legacy.encode("utf-8")).hexdigest(),
        )
    )
    db_session.commit()
    assert consume_recovery_code(db_session, user, " ABCDE-12345 ") is True
    assert consume_recovery_code(db_session, user, legacy) is False


# ---------------------------------------------------------------------------
# Session last_seen_at throttling
# ---------------------------------------------------------------------------


def test_session_last_seen_touch_is_throttled(db_session) -> None:
    ensure_default_plans(db_session)
    user = _user(db_session)
    raw, session = create_session(db_session, user)
    old_seen = datetime.now(UTC) - timedelta(minutes=2)
    session.last_seen_at = old_seen
    db_session.commit()

    assert get_session(db_session, raw) is not None
    db_session.refresh(session)
    assert ensure_utc(session.last_seen_at) == ensure_utc(old_seen)

    stale_seen = datetime.now(UTC) - timedelta(minutes=10)
    session.last_seen_at = stale_seen
    db_session.commit()
    assert get_session(db_session, raw) is not None
    db_session.refresh(session)
    assert ensure_utc(session.last_seen_at) > ensure_utc(stale_seen)


# ---------------------------------------------------------------------------
# Prediction endpoint rate limits
# ---------------------------------------------------------------------------


def test_predict_endpoints_are_rate_limited(db_session, monkeypatch) -> None:
    monkeypatch.setattr(settings, "rate_limit_expensive_per_minute", 1)
    app = create_app()
    install_test_auth(app)
    app.dependency_overrides[get_db] = lambda: db_session
    with TestClient(app) as client:
        first = client.get("/api/v1/predict/upcoming")
        assert first.status_code != 429
        second = client.get("/api/v1/predict/upcoming")
        assert second.status_code == 429
        assert second.json()["detail"]["code"] == "rate_limited"
        assert second.headers.get("retry-after")

        payload = {
            "game_id": "G1",
            "home_team": "AAA",
            "away_team": "BBB",
            "features": {},
        }
        first_post = client.post("/api/v1/predict", json=payload)
        assert first_post.status_code != 429
        second_post = client.post("/api/v1/predict", json=payload)
        assert second_post.status_code == 429
        assert second_post.json()["detail"]["code"] == "rate_limited"
