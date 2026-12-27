"""Permanent anonymization for accounts closed more than 30 days ago.

The user row is kept so billing and tax records retain a stable foreign key,
but every personal identifier is erased. Run from cron after the refund window.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.security import ensure_utc
from app.models import (
    AnalyticsEvent,
    EmailOutbox,
    LegalAcceptance,
    TwoFactorRecoveryCode,
    User,
    UserSession,
)
from app.services.auth import record_audit

DELETED_EMAIL_DOMAIN = "deleted.palaro.invalid"


def _anonymized_email(user_id: int) -> str:
    return f"deleted+{user_id}@{DELETED_EMAIL_DOMAIN}"


def _is_anonymized(user: User) -> bool:
    return user.email.endswith(f"@{DELETED_EMAIL_DOMAIN}")


def purge_deleted_accounts(
    db: Session,
    *,
    older_than_days: int = 30,
    limit: int = 500,
    now: datetime | None = None,
) -> list[int]:
    """Erase personal data for closed accounts; return the purged user ids."""
    now = ensure_utc(now) or datetime.now(UTC)
    cutoff = now - timedelta(days=max(1, older_than_days))
    candidates = (
        db.execute(
            select(User)
            .where(User.status == "deleted")
            .order_by(User.deleted_at.asc())
        )
        .scalars()
        .all()
    )

    purged: list[int] = []
    for user in candidates:
        if len(purged) >= limit:
            break
        deleted_at = ensure_utc(user.deleted_at)
        if deleted_at is None or deleted_at > cutoff or _is_anonymized(user):
            continue

        old_email = user.email
        user.email = _anonymized_email(user.id)
        user.name = "Deleted account"
        user.password_hash = None
        user.pending_email = None
        user.email_verified_at = None
        user.totp_secret = None
        user.totp_enabled_at = None
        user.totp_last_used_step = None
        user.must_change_password = False
        user.failed_attempts = 0
        user.locked_until = None
        user.last_login_at = None
        user.signup_ip = None
        user.utm_source = None
        user.utm_medium = None
        user.utm_campaign = None
        user.referral_code = None
        user.referred_by_id = None
        user.marketing_opt_in = False
        user.notes = ""
        user.timezone = "Asia/Manila"
        user.locale = "en-PH"

        db.execute(
            delete(UserSession).where(UserSession.user_id == user.id)
        )
        db.execute(
            delete(TwoFactorRecoveryCode).where(
                TwoFactorRecoveryCode.user_id == user.id
            )
        )
        db.execute(
            delete(AnalyticsEvent).where(AnalyticsEvent.user_id == user.id)
        )
        db.execute(delete(EmailOutbox).where(EmailOutbox.to_email == old_email))

        acceptances = (
            db.execute(
                select(LegalAcceptance).where(
                    LegalAcceptance.user_id == user.id
                )
            )
            .scalars()
            .all()
        )
        for acceptance in acceptances:
            acceptance.ip = None
            acceptance.user_agent = None

        record_audit(
            db,
            actor_user_id=None,
            target_user_id=user.id,
            action="account_purged",
            details={"older_than_days": older_than_days},
        )
        purged.append(user.id)

    if purged:
        db.commit()
    return purged


__all__ = ["DELETED_EMAIL_DOMAIN", "purge_deleted_accounts"]
