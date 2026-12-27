from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    get_authenticated_user,
    get_current_session,
    require_csrf,
)
from app.core.config import settings
from app.core.crypto import SecretCryptoError, encrypt_secret
from app.core.security import (
    PasswordPolicyError,
    ensure_utc,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from app.core.totp import new_secret, provisioning_uri
from app.db.session import get_db
from app.models.auth import AuditEvent, Entitlement, User, UserSession
from app.models.billing import Invoice, Payment, Subscription
from app.services.analytics import track
from app.services.auth import (
    AuthError,
    authenticate,
    client_ip,
    consume_invite,
    consume_recovery_code,
    create_action_token,
    create_session,
    enforce_session_limit,
    ensure_active,
    ensure_authenticated,
    generate_recovery_codes,
    record_audit,
    record_legal_acceptance,
    request_password_reset,
    reset_password,
    revoke_all_sessions,
    revoke_session,
    signup_user,
    user_payload,
    verify_and_consume_totp,
    verify_email_address,
)
from app.services.captcha import verify_turnstile
from app.services.mail import password_reset_link, queue_email, verification_link
from app.services.rate_limit import enforce as enforce_rate_limit


def _verify_stored_totp(db: Session, user: User, code: str) -> bool:
    """Verify and consume a code against the user's stored TOTP secret."""
    try:
        return verify_and_consume_totp(db, user, code)
    except SecretCryptoError as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "code": "two_factor_unavailable",
                "message": (
                    "Two-factor authentication is temporarily unavailable. "
                    "Contact support."
                ),
            },
        ) from exc


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = value.strip().lower()
        if "@" not in value or len(value) > 255:
            raise ValueError("enter a valid email address")
        return value


class ActivateRequest(BaseModel):
    token: str = Field(min_length=10)
    password: str = Field(min_length=10, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=10, max_length=200)


class TwoFactorVerifyRequest(BaseModel):
    challenge_token: str = Field(min_length=10)
    code: str = Field(min_length=6, max_length=12)


class TwoFactorCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=12)


class TwoFactorDisableRequest(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=12)


def _clean_email(value: str) -> str:
    value = value.strip().lower()
    if "@" not in value or len(value) > 255:
        raise ValueError("enter a valid email address")
    return value


class SignupRequest(BaseModel):
    email: str
    password: str = Field(min_length=10, max_length=200)
    name: str = Field(default="", max_length=120)
    accept_terms: bool = False
    age_confirmed: bool = False
    marketing_opt_in: bool = False
    captcha_token: str | None = None
    access_code: str = ""
    utm_source: str | None = Field(default=None, max_length=120)
    utm_medium: str | None = Field(default=None, max_length=120)
    utm_campaign: str | None = Field(default=None, max_length=120)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _clean_email(value)


class VerifyEmailRequest(BaseModel):
    token: str = Field(min_length=10)


class EmailOnlyRequest(BaseModel):
    email: str
    captcha_token: str | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _clean_email(value)


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10)
    password: str = Field(min_length=10, max_length=200)


class AcceptTermsRequest(BaseModel):
    document: str = Field(default="terms", max_length=32)
    version: str = Field(default="", max_length=32)


class DeleteAccountRequest(BaseModel):
    password: str
    confirmation: str = ""
    reason: str = Field(default="", max_length=500)


class RecoveryCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=32)


class TwoFactorRecoverRequest(BaseModel):
    email: str
    password: str
    code: str = Field(min_length=6, max_length=32)

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        return _clean_email(value)


class SessionOut(BaseModel):
    id: int
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    ip: str | None
    user_agent: str | None
    current: bool


router = APIRouter()


def _cookie_max_age() -> int:
    return settings.auth_session_days * 86400


def _set_auth_cookies(response: Response, token: str) -> str:
    csrf = new_token()
    response.set_cookie(
        settings.auth_cookie_name,
        token,
        max_age=_cookie_max_age(),
        httponly=True,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    response.set_cookie(
        settings.auth_csrf_cookie_name,
        csrf,
        max_age=_cookie_max_age(),
        httponly=False,
        secure=settings.auth_cookie_secure,
        samesite="lax",
        path="/",
    )
    return csrf


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(
        settings.auth_cookie_name, path="/", secure=settings.auth_cookie_secure
    )
    response.delete_cookie(
        settings.auth_csrf_cookie_name,
        path="/",
        secure=settings.auth_cookie_secure,
    )


@router.post("/auth/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "login",
        limit=settings.rate_limit_login_per_minute,
        window_seconds=60,
    )
    try:
        user = authenticate(db, payload.email, payload.password)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    if user.totp_enabled_at:
        raw, session = create_session(
            db,
            user,
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
            two_factor_verified=False,
            expires_in=timedelta(
                minutes=settings.auth_two_factor_challenge_minutes
            ),
            enforce_limit=False,
        )
        record_audit(
            db,
            actor_user_id=user.id,
            target_user_id=user.id,
            action="login_2fa_challenged",
            ip=client_ip(request),
        )
        db.commit()
        return {
            "two_factor_required": True,
            "challenge_token": raw,
            "expires_at": session.expires_at,
        }

    token, _ = create_session(
        db,
        user,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="login",
        ip=client_ip(request),
    )
    db.commit()
    csrf = _set_auth_cookies(response, token)
    return {
        "user": user_payload(user),
        "csrf_token": csrf,
    }


@router.post("/auth/2fa/verify")
def verify_two_factor(
    payload: TwoFactorVerifyRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "login_2fa",
        limit=settings.rate_limit_login_per_minute,
        window_seconds=60,
    )
    now = datetime.now(UTC)
    session = db.scalar(
        select(UserSession).where(
            UserSession.token_hash == token_hash(payload.challenge_token),
            UserSession.revoked_at.is_(None),
        )
    )
    if session is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "invalid_challenge",
                "message": "This sign-in challenge is invalid or has expired.",
            },
        )
    expires = ensure_utc(session.expires_at)
    if expires is None or expires <= now or session.two_factor_verified:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "invalid_challenge",
                "message": "This sign-in challenge is invalid or has expired.",
            },
        )

    user = session.user
    try:
        ensure_authenticated(user)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    if not user.totp_enabled_at or not user.totp_secret:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_not_enabled",
                "message": "Two-factor authentication is not enabled.",
            },
        )
    if session.two_factor_attempts >= settings.auth_two_factor_max_attempts:
        session.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=429,
            detail={
                "code": "too_many_attempts",
                "message": "Too many incorrect codes. Sign in again.",
            },
        )
    if not _verify_stored_totp(db, user, payload.code):
        session.two_factor_attempts = (session.two_factor_attempts or 0) + 1
        if session.two_factor_attempts >= settings.auth_two_factor_max_attempts:
            session.revoked_at = now
        record_audit(
            db,
            actor_user_id=user.id,
            target_user_id=user.id,
            action="login_2fa_failed",
            details={"attempts": session.two_factor_attempts},
            ip=client_ip(request),
        )
        db.commit()
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_code",
                "message": "That authentication code is incorrect.",
            },
        )

    session.two_factor_verified = True
    session.two_factor_attempts = 0
    session.last_seen_at = now
    session.expires_at = now + timedelta(days=settings.auth_session_days)
    enforce_session_limit(db, user, now=now, keep_session_id=session.id)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="login_2fa_verified",
        ip=client_ip(request),
    )
    db.commit()
    csrf = _set_auth_cookies(response, payload.challenge_token)
    return {"user": user_payload(user), "csrf_token": csrf}


@router.post("/auth/activate")
def activate(
    payload: ActivateRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> dict:
    try:
        user = consume_invite(db, payload.token, payload.password)
        ensure_active(user)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    except PasswordPolicyError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "weak_password", "message": str(exc)},
        ) from exc

    token, _ = create_session(
        db,
        user,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="account_activated",
        ip=client_ip(request),
    )
    db.commit()
    csrf = _set_auth_cookies(response, token)
    return {
        "user": user_payload(user),
        "csrf_token": csrf,
    }


@router.post("/auth/signup", status_code=202)
def signup(
    payload: SignupRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Create an unverified account and email a confirmation link."""
    enforce_rate_limit(
        request,
        "signup",
        limit=settings.rate_limit_signup_per_hour,
        window_seconds=3600,
    )
    if not settings.signup_enabled:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "signup_disabled",
                "message": "Sign-up is not open yet. Join the waitlist for an invite.",
            },
        )
    verify_turnstile(payload.captcha_token, client_ip(request))
    if settings.signup_access_code and (
        payload.access_code.strip() != settings.signup_access_code
    ):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "access_code_invalid",
                "message": "That access code is not valid.",
            },
        )
    if not payload.accept_terms:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "terms_required",
                "message": "Accept the Terms of Service and Privacy Policy to continue.",
            },
        )
    if not payload.age_confirmed:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "age_required",
                "message": f"You must be at least {settings.minimum_age} to use PaLaro.",
            },
        )

    generic = {
        "status": "check_email",
        "message": "Check your inbox for a confirmation link.",
    }
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        # Do not reveal whether an account exists. Resend only when the address
        # is waiting for verification.
        if existing.status == "pending_verification":
            raw, _ = create_action_token(
                db,
                existing,
                purpose="verify_email",
                hours=settings.auth_email_verification_hours,
            )
            queue_email(
                db,
                to=existing.email,
                template="verify_email",
                context={
                    "name": existing.name,
                    "link": verification_link(raw),
                    "hours": settings.auth_email_verification_hours,
                },
            )
        track(db, "signup_duplicate", properties={"source": "signup"})
        db.commit()
        return generic

    try:
        user, raw = signup_user(
            db,
            email=payload.email,
            password=payload.password,
            name=payload.name,
            ip=client_ip(request),
            user_agent=request.headers.get("user-agent"),
            utm_source=payload.utm_source,
            utm_medium=payload.utm_medium,
            utm_campaign=payload.utm_campaign,
        )
    except IntegrityError:
        db.rollback()
        return generic
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    if payload.marketing_opt_in:
        user.marketing_opt_in = True
        db.commit()

    queue_email(
        db,
        to=user.email,
        template="verify_email",
        context={
            "name": user.name,
            "link": verification_link(raw),
            "hours": settings.auth_email_verification_hours,
        },
    )
    track(
        db,
        "signup_completed",
        user_id=user.id,
        properties={
            "utm_source": payload.utm_source,
            "utm_medium": payload.utm_medium,
            "utm_campaign": payload.utm_campaign,
        },
    )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="signup",
        ip=client_ip(request),
    )
    db.commit()
    return generic


@router.post("/auth/verify-email")
def verify_email(
    payload: VerifyEmailRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(request, "verify_email", limit=20, window_seconds=3600)
    try:
        user = verify_email_address(db, payload.token)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    queue_email(
        db,
        to=user.email,
        template="welcome",
        context={
            "name": user.name,
            "link": f"{settings.public_app_url.rstrip('/')}/pricing",
        },
    )
    track(db, "email_verified", user_id=user.id)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="email_verified",
        ip=client_ip(request),
    )
    db.commit()
    return {"status": "verified", "email": user.email}


@router.post("/auth/resend-verification")
def resend_verification(
    payload: EmailOnlyRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "resend_verification",
        limit=settings.rate_limit_forgot_per_hour,
        window_seconds=3600,
    )
    verify_turnstile(payload.captcha_token, client_ip(request))
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is not None and user.status == "pending_verification":
        raw, _ = create_action_token(
            db,
            user,
            purpose="verify_email",
            hours=settings.auth_email_verification_hours,
        )
        queue_email(
            db,
            to=user.email,
            template="verify_email",
            context={
                "name": user.name,
                "link": verification_link(raw),
                "hours": settings.auth_email_verification_hours,
            },
        )
        db.commit()
    return {
        "status": "check_email",
        "message": "If that address needs confirmation, a new link is on its way.",
    }


@router.post("/auth/forgot-password")
def forgot_password(
    payload: EmailOnlyRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "forgot_password",
        limit=settings.rate_limit_forgot_per_hour,
        window_seconds=3600,
    )
    enforce_rate_limit(
        request,
        f"forgot_password:email:{payload.email}",
        limit=settings.rate_limit_forgot_per_hour,
        window_seconds=3600,
    )
    verify_turnstile(payload.captcha_token, client_ip(request))
    user, raw = request_password_reset(db, payload.email)
    if user is not None and raw is not None:
        queue_email(
            db,
            to=user.email,
            template="password_reset",
            context={
                "name": user.name,
                "link": password_reset_link(raw),
                "hours": settings.auth_password_reset_hours,
            },
        )
        record_audit(
            db,
            actor_user_id=user.id,
            target_user_id=user.id,
            action="password_reset_requested",
            ip=client_ip(request),
        )
        db.commit()
    return {
        "status": "check_email",
        "message": "If that address has an account, a reset link is on its way.",
    }


@router.post("/auth/reset-password")
def reset_password_route(
    payload: ResetPasswordRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    enforce_rate_limit(
        request,
        "reset_password",
        limit=settings.rate_limit_forgot_per_hour,
        window_seconds=3600,
    )
    try:
        user = reset_password(db, payload.token, payload.password)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc
    queue_email(
        db,
        to=user.email,
        template="password_changed",
        context={"name": user.name},
    )
    track(db, "password_reset_completed", user_id=user.id)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="password_reset_completed",
        ip=client_ip(request),
    )
    db.commit()
    return {
        "status": "password_reset",
        "message": "Your password was updated. Sign in with the new password.",
    }


@router.post("/auth/accept-terms", dependencies=[Depends(require_csrf)])
def accept_terms(
    payload: AcceptTermsRequest,
    request: Request,
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> dict:
    if payload.document not in {"terms", "privacy"}:
        raise HTTPException(status_code=400, detail="Unknown document.")
    version = payload.version or (
        settings.terms_version
        if payload.document == "terms"
        else settings.privacy_version
    )
    record_legal_acceptance(
        db,
        user,
        document=payload.document,
        version=version,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    db.commit()
    return {"ok": True, "document": payload.document, "version": version}


@router.post("/auth/delete", dependencies=[Depends(require_csrf)])
def delete_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> dict:
    """Close an account immediately; permanent anonymization follows later."""
    if payload.confirmation.strip().upper() != "DELETE":
        raise HTTPException(
            status_code=400,
            detail={
                "code": "confirmation_required",
                "message": 'Type DELETE to confirm closing the account.',
            },
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_password",
                "message": "The current password is incorrect.",
            },
        )

    now = datetime.now(UTC)
    subscriptions = (
        db.execute(
            select(Subscription).where(
                Subscription.user_id == user.id,
                Subscription.status.in_(("active", "past_due", "trialing", "incomplete")),
            )
        )
        .scalars()
        .all()
    )
    for subscription in subscriptions:
        subscription.cancel_at_period_end = True
        subscription.status = "canceled"
        subscription.canceled_at = now
        subscription.ended_at = now

    user.status = "deleted"
    user.deleted_at = now
    user.access_expires_at = now
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="account_deleted",
        details={"reason": payload.reason[:500]},
        ip=client_ip(request),
    )
    track(db, "account_deleted", user_id=user.id)
    db.commit()
    revoke_all_sessions(db, user.id)
    queue_email(
        db,
        to=user.email,
        template="account_deleted",
        context={"name": user.name},
    )
    _clear_auth_cookies(response)
    return {
        "status": "scheduled_for_deletion",
        "message": (
            "Your account is closed. Personal details will be erased after 30 "
            "days; billing records are retained where required by law."
        ),
    }


@router.get("/auth/export")
def export_account(
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> JSONResponse:
    """Download the account's own data in a portable JSON document."""

    def iso(value: datetime | None) -> str | None:
        value = ensure_utc(value)
        return value.isoformat() if value else None

    entitlements = (
        db.execute(
            select(Entitlement)
            .where(Entitlement.user_id == user.id)
            .order_by(Entitlement.starts_at.desc())
        )
        .scalars()
        .all()
    )
    invoices = (
        db.execute(
            select(Invoice)
            .where(Invoice.user_id == user.id)
            .order_by(Invoice.created_at.desc())
        )
        .scalars()
        .all()
    )
    payments = (
        db.execute(
            select(Payment)
            .where(Payment.user_id == user.id)
            .order_by(Payment.created_at.desc())
        )
        .scalars()
        .all()
    )
    sessions = (
        db.execute(
            select(UserSession)
            .where(UserSession.user_id == user.id)
            .order_by(UserSession.created_at.desc())
        )
        .scalars()
        .all()
    )
    events = (
        db.execute(
            select(AuditEvent)
            .where(AuditEvent.target_user_id == user.id)
            .order_by(AuditEvent.created_at.desc())
            .limit(500)
        )
        .scalars()
        .all()
    )
    payload = {
        "exported_at": datetime.now(UTC).isoformat(),
        "account": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "status": user.status,
            "timezone": user.timezone,
            "locale": user.locale,
            "email_verified_at": iso(user.email_verified_at),
            "created_at": iso(user.created_at),
            "referral_code": user.referral_code,
        },
        "plan": {
            "key": user.plan.key if user.plan else None,
            "name": user.plan.name if user.plan else None,
            "access_starts_at": iso(user.access_starts_at),
            "access_expires_at": iso(user.access_expires_at),
        },
        "entitlements": [
            {
                "plan_id": row.plan_id,
                "starts_at": iso(row.starts_at),
                "ends_at": iso(row.ends_at),
                "source": row.source,
                "amount_paid_cents": row.amount_paid_cents,
                "notes": row.notes,
            }
            for row in entitlements
        ],
        "invoices": [
            {
                "number": row.number,
                "status": row.status,
                "currency": row.currency,
                "total_cents": row.total_cents,
                "paid_at": iso(row.paid_at),
                "created_at": iso(row.created_at),
            }
            for row in invoices
        ],
        "payments": [
            {
                "method": row.method,
                "status": row.status,
                "currency": row.currency,
                "amount_cents": row.amount_cents,
                "paid_at": iso(row.paid_at),
            }
            for row in payments
        ],
        "sessions": [
            {
                "created_at": iso(row.created_at),
                "last_seen_at": iso(row.last_seen_at),
                "ip": row.ip,
                "user_agent": row.user_agent,
                "revoked_at": iso(row.revoked_at),
            }
            for row in sessions
        ],
        "audit_events": [
            {
                "action": row.action,
                "details": row.details,
                "created_at": iso(row.created_at),
            }
            for row in events
        ],
    }
    return JSONResponse(
        payload,
        headers={
            "Content-Disposition": (
                f'attachment; filename="palaro-account-{user.id}.json"'
            )
        },
    )


@router.post(
    "/auth/2fa/recovery-codes", dependencies=[Depends(require_csrf)]
)
def create_recovery_codes(
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> dict:
    if not user.totp_enabled_at:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_not_enabled",
                "message": "Enable two-factor authentication first.",
            },
        )
    codes = generate_recovery_codes(db, user)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="two_factor_recovery_codes_created",
        details={"count": len(codes)},
    )
    db.commit()
    return {
        "codes": codes,
        "message": "Store these codes somewhere safe. They will not be shown again.",
    }


@router.post("/auth/2fa/recover")
def recover_two_factor(
    payload: TwoFactorRecoverRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Use a recovery code to remove a lost authenticator."""
    enforce_rate_limit(
        request,
        "two_factor_recover",
        limit=settings.rate_limit_forgot_per_hour,
        window_seconds=3600,
    )
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=401,
            detail={
                "code": "invalid_credentials",
                "message": "Invalid email or password.",
            },
        )
    if not user.totp_enabled_at:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_not_enabled",
                "message": "Two-factor authentication is not enabled.",
            },
        )
    if not consume_recovery_code(db, user, payload.code):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_code",
                "message": "That recovery code is invalid or has already been used.",
            },
        )
    user.totp_secret = None
    user.totp_enabled_at = None
    user.totp_last_used_step = None
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="two_factor_recovered",
        ip=client_ip(request),
    )
    db.commit()
    revoke_all_sessions(db, user.id)
    return {
        "status": "two_factor_reset",
        "message": "Two-factor authentication was removed. Sign in and set it up again.",
    }


@router.get("/auth/me")
def me(
    request: Request,
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    user = session.user
    try:
        ensure_authenticated(user)
    except AuthError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": exc.message},
        ) from exc

    csrf = request.cookies.get(settings.auth_csrf_cookie_name)
    if not csrf:
        csrf = new_token()
        response.set_cookie(
            settings.auth_csrf_cookie_name,
            csrf,
            max_age=_cookie_max_age(),
            httponly=False,
            secure=settings.auth_cookie_secure,
            samesite="lax",
            path="/",
        )
    return {
        "user": user_payload(user),
        "csrf_token": csrf,
    }


@router.post("/auth/2fa/setup", dependencies=[Depends(require_csrf)])
def setup_two_factor(
    user: User = Depends(get_authenticated_user),
    db: Session = Depends(get_db),
) -> dict:
    if user.totp_enabled_at:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_already_enabled",
                "message": "Two-factor authentication is already enabled.",
            },
        )
    secret = new_secret()
    user.totp_secret = encrypt_secret(secret)
    user.totp_last_used_step = None
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="two_factor_setup_started",
    )
    db.commit()
    return {
        "secret": secret,
        "otpauth_uri": provisioning_uri(secret, user.email),
        "issuer": "PaLaro",
        "digits": 6,
        "period": 30,
    }


@router.post("/auth/2fa/enable", dependencies=[Depends(require_csrf)])
def enable_two_factor(
    payload: TwoFactorCodeRequest,
    user: User = Depends(get_authenticated_user),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    if user.totp_enabled_at:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_already_enabled",
                "message": "Two-factor authentication is already enabled.",
            },
        )
    if not user.totp_secret:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_setup_required",
                "message": "Start two-factor setup first.",
            },
        )
    if not _verify_stored_totp(db, user, payload.code):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_code",
                "message": "That authentication code is incorrect.",
            },
        )

    user.totp_enabled_at = datetime.now(UTC)
    session.two_factor_verified = True
    db.commit()
    revoke_all_sessions(db, user.id, except_session_id=session.id)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="two_factor_enabled",
    )
    db.commit()
    db.refresh(user)
    return {"user": user_payload(user), "enabled": True}


@router.post("/auth/2fa/disable", dependencies=[Depends(require_csrf)])
def disable_two_factor(
    payload: TwoFactorDisableRequest,
    user: User = Depends(get_authenticated_user),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    if user.role == "admin" and settings.admin_require_2fa:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "admin_2fa_required",
                "message": (
                    "Two-factor authentication is required for administrator "
                    "accounts and cannot be disabled."
                ),
            },
        )
    if not user.totp_enabled_at or not user.totp_secret:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "two_factor_not_enabled",
                "message": "Two-factor authentication is not enabled.",
            },
        )
    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_password",
                "message": "The current password is incorrect.",
            },
        )
    if not _verify_stored_totp(db, user, payload.code):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_code",
                "message": "That authentication code is incorrect.",
            },
        )

    user.totp_secret = None
    user.totp_enabled_at = None
    user.totp_last_used_step = None
    session.two_factor_verified = True
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="two_factor_disabled",
    )
    db.commit()
    db.refresh(user)
    return {"user": user_payload(user), "enabled": False}


@router.post("/auth/logout", dependencies=[Depends(require_csrf)])
def logout(
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    record_audit(
        db,
        actor_user_id=session.user_id,
        target_user_id=session.user_id,
        action="logout",
    )
    db.commit()
    revoke_session(db, session)
    _clear_auth_cookies(response)
    return {"ok": True}


@router.post("/auth/change-password", dependencies=[Depends(require_csrf)])
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: User = Depends(get_authenticated_user),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_password",
                "message": "The current password is incorrect.",
            },
        )
    try:
        user.password_hash = hash_password(payload.new_password)
    except PasswordPolicyError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "weak_password", "message": str(exc)},
        ) from exc
    user.must_change_password = False
    db.commit()

    revoke_all_sessions(db, user.id)
    token, _ = create_session(
        db,
        user,
        ip=client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="password_changed",
        ip=client_ip(request),
    )
    db.commit()
    csrf = _set_auth_cookies(response, token)
    return {"user": user_payload(user), "csrf_token": csrf}


@router.get("/auth/sessions", response_model=list[SessionOut])
def list_sessions(
    user: User = Depends(get_authenticated_user),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> list[SessionOut]:
    now = datetime.now(UTC)
    rows = (
        db.execute(
            select(UserSession)
            .where(
                UserSession.user_id == user.id,
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .order_by(UserSession.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [
        SessionOut(
            id=row.id,
            created_at=row.created_at,
            last_seen_at=row.last_seen_at,
            expires_at=row.expires_at,
            ip=row.ip,
            user_agent=row.user_agent,
            current=row.id == session.id,
        )
        for row in rows
    ]


@router.post(
    "/auth/sessions/{session_id}/revoke", dependencies=[Depends(require_csrf)]
)
def revoke_one_session(
    session_id: int,
    response: Response,
    user: User = Depends(get_authenticated_user),
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    target = db.scalar(
        select(UserSession).where(
            UserSession.id == session_id,
            UserSession.user_id == user.id,
        )
    )
    if target is None:
        raise HTTPException(status_code=404, detail="session not found")
    revoke_session(db, target)
    record_audit(
        db,
        actor_user_id=user.id,
        target_user_id=user.id,
        action="session_revoked",
        details={"session_id": session_id},
    )
    db.commit()
    if target.id == session.id:
        _clear_auth_cookies(response)
    return {"ok": True}
