from __future__ import annotations

import hmac

from fastapi import Depends, HTTPException, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.models.auth import User, UserSession
from app.models.game import Game
from app.services.auth import (
    AuthError,
    ensure_active,
    ensure_authenticated,
    get_session,
)
from app.services.plans import plan_features


def _http_error(exc: AuthError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


def get_current_session(
    request: Request, db: Session = Depends(get_db)
) -> UserSession:
    token = request.cookies.get(settings.auth_cookie_name)
    session = get_session(db, token)
    if session is None:
        raise HTTPException(
            status_code=401,
            detail={
                "code": "not_authenticated",
                "message": "Sign in to continue.",
            },
        )
    return session


def get_current_user(
    session: UserSession = Depends(get_current_session),
) -> User:
    """Require a signed-in account with an active access window.

    Administrators are exempt from the paywall so an operator can manage the
    service even without a personal subscription.
    """
    user = session.user
    try:
        if user.role == "admin":
            ensure_authenticated(user)
        else:
            ensure_active(user)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return user


def get_authenticated_user(
    session: UserSession = Depends(get_current_session),
) -> User:
    """Require a session, but allow expired or not-yet-subscribed accounts.

    Account, billing, export, and deletion routes use this so a customer can
    renew or close their account even when predictions are locked.
    """
    user = session.user
    try:
        ensure_authenticated(user)
    except AuthError as exc:
        raise _http_error(exc) from exc
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(
            status_code=403,
            detail={
                "code": "admin_required",
                "message": "Administrator access is required.",
            },
        )
    if settings.admin_require_2fa and not user.totp_enabled_at:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "admin_2fa_required",
                "message": (
                    "Administrator two-factor authentication must be enabled "
                    "before using the admin workspace."
                ),
            },
        )
    return user


def require_csrf(request: Request) -> None:
    """Double-submit CSRF check for cookie-authenticated mutations."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return
    cookie = request.cookies.get(settings.auth_csrf_cookie_name)
    header = request.headers.get("x-csrf-token")
    if not cookie or not header or not hmac.compare_digest(cookie, header):
        raise HTTPException(
            status_code=403,
            detail={
                "code": "csrf_failed",
                "message": "The security token is missing or invalid. Reload and try again.",
            },
        )


def require_feature(feature: str):
    """Build a dependency that requires one boolean tier feature."""

    def dependency(user: User = Depends(get_current_user)) -> User:
        features = plan_features(user.plan)
        if not features.get(feature):
            plan_name = user.plan.name if user.plan else "current"
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "upgrade_required",
                    "feature": feature,
                    "message": (
                        f"Your {plan_name} plan does not include this feature."
                    ),
                },
            )
        return user

    return dependency


def enforce_archive_scope(
    db: Session,
    user: User,
    *,
    season: int | None = None,
    all_seasons: bool = False,
) -> None:
    """Limit non-full plans to the current and previous season."""
    if plan_features(user.plan).get("archive") == "full":
        return
    if all_seasons:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "upgrade_required",
                "feature": "archive",
                "message": "Combined all-season history requires a Pro or Elite plan.",
            },
        )
    if season is None:
        return
    latest = db.scalar(select(func.max(Game.season)))
    if latest is not None and season < int(latest) - 1:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "upgrade_required",
                "feature": "archive",
                "message": "Older seasons require a Pro or Elite plan.",
            },
        )
