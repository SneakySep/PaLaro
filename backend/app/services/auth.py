from __future__ import annotations

import math
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    PasswordPolicyError,
    ensure_utc,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from app.models.auth import AuditEvent, Invite, User, UserSession
from app.services.plans import plan_features, plan_max_sessions

# A valid hash used to keep password failures roughly constant-time even when
# the email does not exist.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(24))


class AuthError(Exception):
    """An authentication/authorization failure with an API-safe code."""

    def __init__(self, code: str, message: str, status_code: int = 401):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def normalize_email(email: str) -> str:
    return email.strip().lower()


def effective_status(user: User, now: datetime | None = None) -> str:
    now = ensure_utc(now) or datetime.now(UTC)
    if user.status == "suspended":
        return "suspended"
    if user.status == "pending":
        return "pending"
    starts = ensure_utc(user.access_starts_at)
    if starts is not None and starts > now:
        return "scheduled"
    expires = ensure_utc(user.access_expires_at)
    if expires is not None and expires <= now:
        return "expired"
    return "active"


def ensure_active(user: User, now: datetime | None = None) -> None:
    status = effective_status(user, now)
    if status == "suspended":
        raise AuthError(
            "account_suspended",
            "This account is suspended. Contact the administrator.",
            403,
        )
    if status == "pending":
        raise AuthError(
            "activation_required",
            "This account has not been activated yet.",
            403,
        )
    if status == "scheduled":
        raise AuthError(
            "access_not_started",
            "This account's access has not started yet.",
            403,
        )
    if status == "expired":
        raise AuthError(
            "access_expired",
            "This account's access has expired. Contact the administrator to renew.",
            403,
        )


def days_remaining(user: User, now: datetime | None = None) -> int | None:
    expires = ensure_utc(user.access_expires_at)
    if expires is None:
        return None
    now = ensure_utc(now) or datetime.now(UTC)
    seconds = (expires - now).total_seconds()
    if seconds <= 0:
        return 0
    return math.ceil(seconds / 86400)


def authenticate(
    db: Session,
    email: str,
    password: str,
    *,
    now: datetime | None = None,
) -> User:
    now = ensure_utc(now) or datetime.now(UTC)
    normalized = normalize_email(email)
    user = db.scalar(select(User).where(User.email == normalized))

    if user is None:
        verify_password(password, _DUMMY_HASH)
        raise AuthError(
            "invalid_credentials", "Invalid email or password.", 401
        )

    locked_until = ensure_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        raise AuthError(
            "account_locked",
            "Too many failed attempts. Try again later.",
            429,
        )

    if not verify_password(password, user.password_hash):
        user.failed_attempts = (user.failed_attempts or 0) + 1
        if user.failed_attempts >= settings.auth_login_max_attempts:
            user.locked_until = now + timedelta(
                minutes=settings.auth_login_lock_minutes
            )
            user.failed_attempts = 0
        db.commit()
        raise AuthError(
            "invalid_credentials", "Invalid email or password.", 401
        )

    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now
    db.commit()
    db.refresh(user)
    ensure_active(user, now)
    return user


def create_session(
    db: Session,
    user: User,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    now: datetime | None = None,
    max_sessions: int | None = None,
    two_factor_verified: bool = True,
    expires_in: timedelta | None = None,
    enforce_limit: bool = True,
) -> tuple[str, UserSession]:
    now = ensure_utc(now) or datetime.now(UTC)
    limit = max_sessions or plan_max_sessions(user.plan)
    if enforce_limit and two_factor_verified:
        active = list(
            db.execute(
                select(UserSession)
                .where(
                    UserSession.user_id == user.id,
                    UserSession.revoked_at.is_(None),
                    UserSession.expires_at > now,
                    UserSession.two_factor_verified.is_(True),
                )
                .order_by(UserSession.created_at.asc())
            )
            .scalars()
            .all()
        )
        if len(active) >= limit:
            for stale in active[: len(active) - limit + 1]:
                stale.revoked_at = now

    raw = new_token()
    session = UserSession(
        user_id=user.id,
        token_hash=token_hash(raw),
        created_at=now,
        last_seen_at=now,
        expires_at=now
        + (expires_in or timedelta(days=settings.auth_session_days)),
        ip=ip,
        user_agent=(user_agent or "")[:255] or None,
        two_factor_verified=two_factor_verified,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return raw, session


def enforce_session_limit(
    db: Session,
    user: User,
    *,
    now: datetime | None = None,
    keep_session_id: int | None = None,
) -> None:
    """Trim verified sessions to the plan limit after a 2FA login."""
    now = ensure_utc(now) or datetime.now(UTC)
    limit = plan_max_sessions(user.plan)
    rows = list(
        db.execute(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
                UserSession.two_factor_verified.is_(True),
            )
            .order_by(UserSession.created_at.asc())
        )
        .scalars()
        .all()
    )
    others = [row for row in rows if row.id != keep_session_id]
    allowed_others = max(0, limit - 1)
    changed = False
    for stale in others[: max(0, len(others) - allowed_others)]:
        stale.revoked_at = now
        changed = True
    if changed:
        db.commit()


def get_session(
    db: Session,
    raw_token: str | None,
    *,
    now: datetime | None = None,
) -> UserSession | None:
    if not raw_token:
        return None
    now = ensure_utc(now) or datetime.now(UTC)
    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash(raw_token)
        )
    )
    if session is None or session.revoked_at is not None:
        return None
    if not session.two_factor_verified:
        return None
    expires = ensure_utc(session.expires_at)
    if expires is None or expires <= now:
        return None
    last_seen = ensure_utc(session.last_seen_at) or now
    if last_seen < now - timedelta(days=settings.auth_session_idle_days):
        session.revoked_at = now
        db.commit()
        return None
    if now - last_seen > timedelta(minutes=1):
        session.last_seen_at = now
        db.commit()
    return session


def revoke_session(
    db: Session, session: UserSession, *, now: datetime | None = None
) -> None:
    if session.revoked_at is None:
        session.revoked_at = ensure_utc(now) or datetime.now(UTC)
        db.commit()


def revoke_all_sessions(
    db: Session,
    user_id: int,
    *,
    now: datetime | None = None,
    except_session_id: int | None = None,
) -> None:
    now = ensure_utc(now) or datetime.now(UTC)
    sessions = (
        db.execute(
            select(UserSession).where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    changed = False
    for session in sessions:
        if except_session_id is not None and session.id == except_session_id:
            continue
        session.revoked_at = now
        changed = True
    if changed:
        db.commit()


def create_invite(
    db: Session,
    user: User,
    *,
    purpose: str = "invite",
    now: datetime | None = None,
) -> tuple[str, Invite]:
    now = ensure_utc(now) or datetime.now(UTC)
    raw = new_token()
    invite = Invite(
        user_id=user.id,
        token_hash=token_hash(raw),
        purpose=purpose,
        expires_at=now + timedelta(hours=settings.auth_invite_hours),
        created_at=now,
    )
    db.add(invite)
    db.commit()
    db.refresh(invite)
    return raw, invite


def consume_invite(
    db: Session,
    raw_token: str,
    password: str,
    *,
    now: datetime | None = None,
) -> User:
    now = ensure_utc(now) or datetime.now(UTC)
    invite = db.scalar(
        select(Invite).where(
            Invite.token_hash == token_hash(raw_token),
            Invite.used_at.is_(None),
        )
    )
    if invite is None:
        raise AuthError(
            "invalid_invite", "This invitation is invalid or has expired.", 400
        )
    expires = ensure_utc(invite.expires_at)
    if expires is None or expires <= now:
        raise AuthError(
            "invalid_invite", "This invitation is invalid or has expired.", 400
        )
    user = invite.user
    try:
        user.password_hash = hash_password(password)
    except PasswordPolicyError as exc:
        raise AuthError("weak_password", str(exc), 400) from exc

    if user.status == "pending":
        user.status = "active"
    if user.access_starts_at is None:
        user.access_starts_at = now
    invite.used_at = now
    user.failed_attempts = 0
    user.locked_until = None
    user.must_change_password = False
    db.commit()
    revoke_all_sessions(db, user.id, now=now)
    db.refresh(user)
    return user


def record_audit(
    db: Session,
    *,
    actor_user_id: int | None,
    target_user_id: int | None,
    action: str,
    details: dict[str, Any] | None = None,
    ip: str | None = None,
) -> None:
    db.add(
        AuditEvent(
            actor_user_id=actor_user_id,
            target_user_id=target_user_id,
            action=action,
            details=details or {},
            ip=ip,
        )
    )
    db.flush()


def plan_payload(user: User) -> dict:
    plan = user.plan
    features = plan_features(plan)
    return {
        "key": plan.key if plan else None,
        "name": plan.name if plan else "No plan",
        "rank": plan.rank if plan else 0,
        "price_cents": plan.price_cents if plan else 0,
        "currency": plan.currency if plan else "USD",
        "features": features,
        "max_sessions": plan_max_sessions(plan),
    }


def user_payload(user: User, *, now: datetime | None = None) -> dict:
    now = ensure_utc(now) or datetime.now(UTC)
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "status": effective_status(user, now),
        "stored_status": user.status,
        "plan": plan_payload(user),
        "access_starts_at": ensure_utc(user.access_starts_at),
        "access_expires_at": ensure_utc(user.access_expires_at),
        "days_remaining": days_remaining(user, now),
        "last_login_at": ensure_utc(user.last_login_at),
        "created_at": ensure_utc(user.created_at),
        "must_change_password": user.must_change_password,
        "two_factor_enabled": bool(user.totp_enabled_at),
        "two_factor_required": bool(
            user.role == "admin" and settings.admin_require_2fa
        ),
    }


def client_ip(request: Any) -> str | None:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None
