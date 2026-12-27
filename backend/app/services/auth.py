from __future__ import annotations

import base64
import hashlib
import hmac
import math
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.core.security import (
    PasswordPolicyError,
    ensure_utc,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from app.core.totp import matching_step
from app.models.account import LegalAcceptance, TwoFactorRecoveryCode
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
    if user.status == "deleted":
        return "deleted"
    if user.status == "suspended":
        return "suspended"
    if user.status == "pending_verification":
        return "pending_verification"
    if user.status == "pending":
        return "pending"
    # A verified account with no plan and no access window has signed up but
    # not subscribed yet. It can reach billing and account settings, nothing
    # else.
    if user.plan_id is None and ensure_utc(user.access_expires_at) is None:
        return "inactive"
    starts = ensure_utc(user.access_starts_at)
    if starts is not None and starts > now:
        return "scheduled"
    expires = ensure_utc(user.access_expires_at)
    if expires is not None and expires <= now:
        return "expired"
    return "active"


def ensure_authenticated(user: User) -> None:
    """Require a usable session, without requiring an active paid window.

    Account and billing screens use this so an expired or not-yet-subscribed
    customer can still sign in, renew, export their data, or close the account.
    """
    status = effective_status(user)
    if status == "deleted":
        raise AuthError(
            "account_deleted",
            "This account has been closed.",
            401,
        )
    if status == "suspended":
        raise AuthError(
            "account_suspended",
            "This account is suspended. Contact support if you think this is a mistake.",
            403,
        )


def ensure_active(user: User, now: datetime | None = None) -> None:
    status = effective_status(user, now)
    if status == "deleted":
        raise AuthError(
            "account_deleted",
            "This account has been closed.",
            401,
        )
    if status == "suspended":
        raise AuthError(
            "account_suspended",
            "This account is suspended. Contact support if you think this is a mistake.",
            403,
        )
    if status == "pending_verification":
        raise AuthError(
            "email_verification_required",
            "Verify your email address to continue. Check your inbox for the link.",
            403,
        )
    if status == "pending":
        raise AuthError(
            "activation_required",
            "This account has not been activated yet.",
            403,
        )
    if status == "inactive":
        raise AuthError(
            "subscription_required",
            "Choose a plan to unlock predictions and props.",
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
            "Your plan has ended. Renew in Account → Billing to keep your access.",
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
    if effective_status(user, now) == "pending_verification":
        raise AuthError(
            "email_verification_required",
            "Verify your email address to continue. Check your inbox for the link.",
            403,
        )
    # Expired and not-yet-subscribed accounts may still sign in so they can
    # renew or manage the account; only suspension and closure block login.
    ensure_authenticated(user)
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
    touch_every = timedelta(minutes=max(1, settings.auth_session_touch_minutes))
    if now - last_seen > touch_every:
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


def record_legal_acceptance(
    db: Session,
    user: User,
    *,
    document: str,
    version: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> LegalAcceptance:
    """Append a versioned record of a user accepting a policy document."""
    acceptance = LegalAcceptance(
        user_id=user.id,
        document=document,
        version=version,
        accepted_at=datetime.now(UTC),
        ip=ip,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(acceptance)
    db.flush()
    return acceptance


def create_action_token(
    db: Session,
    user: User,
    *,
    purpose: str,
    hours: int,
    sent_to: str | None = None,
) -> tuple[str, Invite]:
    """Create a single-use token for email verification or a password reset."""
    now = datetime.now(UTC)
    raw = new_token()
    invite = Invite(
        user_id=user.id,
        token_hash=token_hash(raw),
        purpose=purpose,
        sent_to=(sent_to or "")[:255] or None,
        expires_at=now + timedelta(hours=max(1, hours)),
        created_at=now,
    )
    db.add(invite)
    db.flush()
    return raw, invite


def consume_action_token(
    db: Session,
    raw_token: str,
    *,
    purpose: str,
) -> User:
    """Validate and consume a single-use token, returning its owner."""
    now = datetime.now(UTC)
    invite = db.scalar(
        select(Invite).where(
            Invite.token_hash == token_hash(raw_token),
            Invite.used_at.is_(None),
            Invite.purpose == purpose,
        )
    )
    if invite is None:
        raise AuthError(
            "invalid_token", "This link is invalid or has already been used.", 400
        )
    expires = ensure_utc(invite.expires_at)
    if expires is None or expires <= now:
        raise AuthError("invalid_token", "This link has expired.", 400)
    invite.used_at = now
    user = invite.user
    db.flush()
    return user


def generate_referral_code(db: Session) -> str:
    """A short, unique, human-friendly referral code."""
    for _ in range(10):
        code = secrets.token_hex(3).upper()
        exists = db.scalar(select(User.id).where(User.referral_code == code))
        if exists is None:
            return code
    return secrets.token_hex(4).upper()


def signup_user(
    db: Session,
    *,
    email: str,
    password: str,
    name: str,
    ip: str | None = None,
    user_agent: str | None = None,
    utm_source: str | None = None,
    utm_medium: str | None = None,
    utm_campaign: str | None = None,
) -> tuple[User, str]:
    """Create a pending, unverified account and return its verification token."""
    try:
        password_hash = hash_password(password)
    except PasswordPolicyError as exc:
        raise AuthError("weak_password", str(exc), 400) from exc

    user = User(
        email=normalize_email(email),
        name=name.strip()[:120],
        password_hash=password_hash,
        role="user",
        status="pending_verification",
        plan_id=None,
        access_starts_at=None,
        access_expires_at=None,
        email_verified_at=None,
        signup_ip=ip,
        utm_source=(utm_source or "")[:120] or None,
        utm_medium=(utm_medium or "")[:120] or None,
        utm_campaign=(utm_campaign or "")[:120] or None,
        referral_code=generate_referral_code(db),
    )
    db.add(user)
    db.flush()
    record_legal_acceptance(
        db,
        user,
        document="terms",
        version=settings.terms_version,
        ip=ip,
        user_agent=user_agent,
    )
    record_legal_acceptance(
        db,
        user,
        document="privacy",
        version=settings.privacy_version,
        ip=ip,
        user_agent=user_agent,
    )
    raw, _ = create_action_token(
        db,
        user,
        purpose="verify_email",
        hours=settings.auth_email_verification_hours,
    )
    db.commit()
    db.refresh(user)
    return user, raw


def verify_email_address(db: Session, raw_token: str) -> User:
    user = consume_action_token(db, raw_token, purpose="verify_email")
    if user.email_verified_at is None:
        user.email_verified_at = datetime.now(UTC)
    if user.status == "pending_verification":
        user.status = "inactive"
    db.commit()
    db.refresh(user)
    return user


def request_password_reset(
    db: Session, email: str
) -> tuple[User, str] | tuple[None, None]:
    """Create a reset token for an eligible account, without revealing match."""
    user = db.scalar(select(User).where(User.email == normalize_email(email)))
    if user is None or user.status in {"deleted"} or not user.password_hash:
        return None, None
    raw, _ = create_action_token(
        db,
        user,
        purpose="reset_password",
        hours=settings.auth_password_reset_hours,
    )
    db.commit()
    return user, raw


def reset_password(db: Session, raw_token: str, new_password: str) -> User:
    user = consume_action_token(db, raw_token, purpose="reset_password")
    try:
        user.password_hash = hash_password(new_password)
    except PasswordPolicyError as exc:
        raise AuthError("weak_password", str(exc), 400) from exc
    user.failed_attempts = 0
    user.locked_until = None
    user.must_change_password = False
    if user.status == "pending_verification":
        # Clicking the emailed reset link proves control of the address.
        user.email_verified_at = user.email_verified_at or datetime.now(UTC)
        user.status = "inactive"
    db.commit()
    revoke_all_sessions(db, user.id)
    db.refresh(user)
    return user


_RECOVERY_HASH_PREFIX = "pbkdf2_sha256"
_RECOVERY_HASH_ITERATIONS = 100_000


def _normalize_recovery_code(code: str) -> str:
    return "".join(
        ch for ch in code.strip().lower() if ch.isascii() and ch.isalnum()
    )


def _hash_recovery_code(code: str) -> str:
    """Hash a recovery code with per-code salt and PBKDF2-HMAC-SHA256.

    The stored value is self-describing (``pbkdf2_sha256$iterations$salt$hash``)
    so parameters can change without breaking older codes and a database leak
    alone is not enough to test guesses cheaply. New codes also carry 96 bits
    of entropy instead of the original 40 bits.
    """
    normalized = _normalize_recovery_code(code)
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        normalized.encode("utf-8"),
        salt,
        _RECOVERY_HASH_ITERATIONS,
    )
    return (
        f"{_RECOVERY_HASH_PREFIX}${_RECOVERY_HASH_ITERATIONS}$"
        f"{salt.hex()}${digest.hex()}"
    )


def _verify_recovery_hash(code: str, stored: str) -> bool:
    if stored.startswith(f"{_RECOVERY_HASH_PREFIX}$"):
        try:
            _, iterations_raw, salt_hex, digest_hex = stored.split("$", 3)
            iterations = int(iterations_raw)
            salt = bytes.fromhex(salt_hex)
            expected = bytes.fromhex(digest_hex)
        except (TypeError, ValueError):
            return False
        if iterations <= 0:
            return False
        candidate = hashlib.pbkdf2_hmac(
            "sha256",
            _normalize_recovery_code(code).encode("utf-8"),
            salt,
            iterations,
        )
        return hmac.compare_digest(candidate, expected)
    # Codes issued before the hash upgrade were unsalted SHA-256 of the
    # lowercased code with the 5-5 hyphen retained; keep them valid until
    # consumed or regenerated.
    legacy_input = code.strip().lower().replace(" ", "")
    legacy_digest = hashlib.sha256(legacy_input.encode("utf-8")).hexdigest()
    return hmac.compare_digest(legacy_digest, stored)


def generate_recovery_codes(db: Session, user: User) -> list[str]:
    """Replace all recovery codes for a user and return the plaintext once."""
    for existing in db.execute(
        select(TwoFactorRecoveryCode).where(
            TwoFactorRecoveryCode.user_id == user.id
        )
    ).scalars():
        db.delete(existing)
    codes: list[str] = []
    for _ in range(max(1, settings.auth_max_recovery_codes)):
        raw = (
            base64.b32encode(secrets.token_bytes(12))
            .decode("ascii")
            .rstrip("=")
            .lower()
        )
        display = "-".join(
            raw[index : index + 5] for index in range(0, len(raw), 5)
        )
        codes.append(display)
        db.add(
            TwoFactorRecoveryCode(
                user_id=user.id,
                code_hash=_hash_recovery_code(display),
            )
        )
    db.commit()
    return codes


def consume_recovery_code(db: Session, user: User, code: str) -> bool:
    now = datetime.now(UTC)
    records = list(
        db.execute(
            select(TwoFactorRecoveryCode).where(
                TwoFactorRecoveryCode.user_id == user.id,
                TwoFactorRecoveryCode.used_at.is_(None),
            )
        ).scalars()
    )
    matched = next(
        (
            record
            for record in records
            if _verify_recovery_hash(code, record.code_hash)
        ),
        None,
    )
    if matched is None:
        return False
    result = db.execute(
        update(TwoFactorRecoveryCode)
        .where(
            TwoFactorRecoveryCode.id == matched.id,
            TwoFactorRecoveryCode.used_at.is_(None),
        )
        .values(used_at=now)
    )
    if result.rowcount != 1:
        db.rollback()
        return False
    db.commit()
    return True


def verify_and_consume_totp(db: Session, user: User, code: str) -> bool:
    """Verify a TOTP code and atomically consume its time step.

    A code may only be accepted once per account: the conditional UPDATE fails
    when another request already consumed the same (or a later) step, which
    also makes concurrent replay attempts safe.
    """
    if not user.totp_secret:
        return False
    step = matching_step(decrypt_secret(user.totp_secret), code)
    if step is None:
        return False
    result = db.execute(
        update(User)
        .where(User.id == user.id)
        .where(
            (User.totp_last_used_step.is_(None))
            | (User.totp_last_used_step < step)
        )
        .values(totp_last_used_step=step)
    )
    if result.rowcount != 1:
        return False
    user.totp_last_used_step = step
    return True


def plan_payload(user: User) -> dict:
    plan = user.plan
    features = plan_features(plan)
    return {
        "key": plan.key if plan else None,
        "name": plan.name if plan else "No plan",
        "rank": plan.rank if plan else 0,
        "price_cents": plan.price_cents if plan else 0,
        "currency": plan.currency if plan else settings.billing_currency,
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
        "email_verified": user.email_verified_at is not None,
        "timezone": user.timezone,
        "locale": user.locale,
        "referral_code": user.referral_code,
    }


def client_ip(request: Any) -> str | None:
    # Imported lazily to keep the auth <-> rate_limit module graph simple.
    from app.services.rate_limit import resolve_client_ip

    return resolve_client_ip(request)
