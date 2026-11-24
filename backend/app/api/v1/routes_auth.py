from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_session, get_current_user, require_csrf
from app.core.config import settings
from app.core.security import (
    PasswordPolicyError,
    ensure_utc,
    hash_password,
    new_token,
    token_hash,
    verify_password,
)
from app.core.totp import new_secret, provisioning_uri, verify_code
from app.db.session import get_db
from app.models.auth import User, UserSession
from app.services.auth import (
    AuthError,
    authenticate,
    client_ip,
    consume_invite,
    create_session,
    enforce_session_limit,
    ensure_active,
    record_audit,
    revoke_all_sessions,
    revoke_session,
    user_payload,
)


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
        ensure_active(user, now)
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
    if not verify_code(user.totp_secret, payload.code):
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


@router.get("/auth/me")
def me(
    request: Request,
    response: Response,
    session: UserSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> dict:
    user = session.user
    try:
        ensure_active(user)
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
    user: User = Depends(get_current_user),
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
    user.totp_secret = secret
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
    user: User = Depends(get_current_user),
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
    if not verify_code(user.totp_secret, payload.code):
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
    user: User = Depends(get_current_user),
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
    if not verify_code(user.totp_secret, payload.code):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_code",
                "message": "That authentication code is incorrect.",
            },
        )

    user.totp_secret = None
    user.totp_enabled_at = None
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
    user: User = Depends(get_current_user),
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
    user: User = Depends(get_current_user),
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
    user: User = Depends(get_current_user),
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
