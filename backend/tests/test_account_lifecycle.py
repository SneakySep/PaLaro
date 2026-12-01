"""Closed-account retention and anonymization tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.security import hash_password
from app.models import (
    AnalyticsEvent,
    AuditEvent,
    EmailOutbox,
    LegalAcceptance,
    TwoFactorRecoveryCode,
    User,
    UserSession,
)
from app.services.account_lifecycle import (
    DELETED_EMAIL_DOMAIN,
    purge_deleted_accounts,
)


def _closed_user(db, email: str, *, days_ago: int) -> User:
    deleted_at = datetime.now(UTC) - timedelta(days=days_ago)
    user = User(
        email=email,
        name="Old Name",
        password_hash=hash_password("correct horse battery"),
        role="user",
        status="deleted",
        plan_id=None,
        access_starts_at=None,
        access_expires_at=deleted_at,
        deleted_at=deleted_at,
        signup_ip="203.0.113.9",
        utm_source="facebook",
        utm_medium="social",
        utm_campaign="launch",
        referral_code=f"REF{abs(hash(email)) % 100000}",
        marketing_opt_in=True,
        notes="call me maybe",
    )
    db.add(user)
    db.flush()

    db.add(
        UserSession(
            user_id=user.id,
            token_hash=("a" * 63) + str(user.id),
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    db.add(
        TwoFactorRecoveryCode(
            user_id=user.id,
            code_hash=("b" * 63) + str(user.id),
        )
    )
    db.add(
        LegalAcceptance(
            user_id=user.id,
            document="terms",
            version="2026-11-01",
            ip="203.0.113.9",
            user_agent="pytest",
        )
    )
    db.add(
        AnalyticsEvent(
            user_id=user.id,
            event="signup_completed",
            properties={"email": email},
        )
    )
    db.add(
        EmailOutbox(
            to_email=email,
            template="account_deleted",
            subject="Account closed",
            context={},
        )
    )
    db.commit()
    db.refresh(user)
    return user


def test_purge_anonymizes_only_accounts_past_the_window(db_session) -> None:
    old = _closed_user(db_session, "old@example.com", days_ago=31)
    recent = _closed_user(db_session, "recent@example.com", days_ago=10)

    purged = purge_deleted_accounts(db_session, older_than_days=30)
    assert purged == [old.id]

    db_session.expire_all()
    old = db_session.get(User, old.id)
    recent = db_session.get(User, recent.id)
    assert old is not None and recent is not None

    assert old.email == f"deleted+{old.id}@{DELETED_EMAIL_DOMAIN}"
    assert old.name == "Deleted account"
    assert old.password_hash is None
    assert old.signup_ip is None
    assert old.utm_source is None
    assert old.utm_medium is None
    assert old.utm_campaign is None
    assert old.referral_code is None
    assert old.marketing_opt_in is False
    assert old.notes == ""
    assert old.status == "deleted"

    assert recent.email == "recent@example.com"
    assert recent.name == "Old Name"

    assert db_session.scalar(
        select(UserSession).where(UserSession.user_id == old.id)
    ) is None
    assert db_session.scalar(
        select(TwoFactorRecoveryCode).where(
            TwoFactorRecoveryCode.user_id == old.id
        )
    ) is None
    assert db_session.scalar(
        select(AnalyticsEvent).where(AnalyticsEvent.user_id == old.id)
    ) is None
    assert db_session.scalar(
        select(EmailOutbox).where(EmailOutbox.to_email == "old@example.com")
    ) is None

    acceptance = db_session.scalar(
        select(LegalAcceptance).where(LegalAcceptance.user_id == old.id)
    )
    assert acceptance is not None
    assert acceptance.ip is None
    assert acceptance.user_agent is None

    audit = db_session.scalar(
        select(AuditEvent).where(
            AuditEvent.target_user_id == old.id,
            AuditEvent.action == "account_purged",
        )
    )
    assert audit is not None

    assert purge_deleted_accounts(db_session, older_than_days=30) == []
