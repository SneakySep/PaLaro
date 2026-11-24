from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, aliased

from app.api.deps import require_admin
from app.core.config import settings
from app.core.security import ensure_utc
from app.db.session import get_db
from app.models.auth import (
    AuditEvent,
    Entitlement,
    Invite,
    Plan,
    User,
    UserSession,
)
from app.services.admin_health import get_admin_health
from app.services.auth import (
    client_ip,
    create_invite,
    normalize_email,
    record_audit,
    revoke_all_sessions,
    user_payload,
)
from app.services.mail import MailError, mail_configured, send_invite_email
from app.services.plans import ensure_default_plans, plan_dict

router = APIRouter()


class UserCreateRequest(BaseModel):
    email: str
    name: str = ""
    plan_key: str = "pro"
    days: int = Field(default=30, ge=1, le=3650)
    expires_at: datetime | None = None
    notes: str = ""
    send_email: bool = False

    @field_validator("email")
    @classmethod
    def _email(cls, value: str) -> str:
        value = normalize_email(value)
        if "@" not in value or len(value) > 255:
            raise ValueError("enter a valid email address")
        return value


class ExtendRequest(BaseModel):
    days: int | None = Field(default=30, ge=1, le=3650)
    expires_at: datetime | None = None
    notes: str = ""


class PlanChangeRequest(BaseModel):
    plan_key: str


class SuspendRequest(BaseModel):
    reason: str = ""


class NotesUpdateRequest(BaseModel):
    notes: str = Field(default="", max_length=4000)


class InviteEmailRequest(BaseModel):
    send_email: bool = False


def _get_plan(db: Session, key: str) -> Plan:
    plan = db.scalar(select(Plan).where(Plan.key == key))
    if plan is None:
        raise HTTPException(
            status_code=400,
            detail={"code": "unknown_plan", "message": f"Unknown plan '{key}'."},
        )
    return plan


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="user not found")
    return user


def _invite_response(
    user: User,
    token: str,
    expires_at: datetime,
    email_result: dict | None = None,
) -> dict:
    payload = {
        "user": user_payload(user),
        "invite_token": token,
        "invite_expires_at": ensure_utc(expires_at),
    }
    if email_result is not None:
        payload.update(email_result)
    return payload


def _deliver_invite(
    user: User,
    token: str,
    *,
    purpose: str,
    send_email: bool,
) -> dict:
    """Email an activation link when asked; never fail the invite itself."""
    if not send_email:
        return {}
    if not mail_configured():
        return {
            "email_sent": False,
            "email_error": "Email delivery is not configured.",
        }
    try:
        send_invite_email(
            to=user.email,
            name=user.name,
            token=token,
            purpose=purpose,
        )
    except MailError as exc:
        return {"email_sent": False, "email_error": str(exc)[:240]}
    return {"email_sent": True, "email_error": None}


@router.get("/admin/settings")
def admin_settings(_: User = Depends(require_admin)) -> dict:
    """Capabilities the admin UI can enable without guessing at config."""
    return {
        "email_configured": mail_configured(),
        "billing_enabled": bool(
            settings.stripe_secret_key and settings.stripe_webhook_secret
        ),
        "public_app_url": settings.public_app_url,
    }


@router.get("/admin/plans")
def list_plans(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[dict]:
    plans = ensure_default_plans(db)
    return [plan_dict(plan) for plan in plans if plan.active]


@router.get("/admin/users")
def list_users(
    search: str | None = Query(default=None, max_length=120),
    status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[dict]:
    stmt = select(User).order_by(User.created_at.desc()).limit(limit)
    if status:
        stmt = stmt.where(User.status == status)
    if search:
        needle = f"%{search.strip().lower()}%"
        stmt = stmt.where(
            or_(User.email.ilike(needle), User.name.ilike(needle))
        )
    users = list(db.execute(stmt).scalars().all())
    now = datetime.now(UTC)
    counts = dict(
        db.execute(
            select(UserSession.user_id, func.count(UserSession.id))
            .where(
                UserSession.revoked_at.is_(None),
                UserSession.expires_at > now,
            )
            .group_by(UserSession.user_id)
        ).all()
    )
    return [
        {
            **user_payload(user),
            "active_sessions": counts.get(user.id, 0),
            "notes": user.notes,
        }
        for user in users
    ]


@router.post("/admin/users")
def create_user(
    payload: UserCreateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    ensure_default_plans(db)
    if db.scalar(select(User).where(User.email == payload.email)):
        raise HTTPException(
            status_code=409,
            detail={
                "code": "email_exists",
                "message": "An account with that email already exists.",
            },
        )
    plan = _get_plan(db, payload.plan_key)
    now = datetime.now(UTC)
    expires = ensure_utc(payload.expires_at)
    if expires is None:
        expires = now + timedelta(days=payload.days)
    if expires <= now:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_expiry",
                "message": "The access expiry must be in the future.",
            },
        )

    user = User(
        email=payload.email,
        name=payload.name.strip(),
        password_hash=None,
        role="user",
        status="pending",
        plan_id=plan.id,
        access_starts_at=now,
        access_expires_at=expires,
        notes=payload.notes.strip(),
        created_by_id=admin.id,
    )
    db.add(user)
    db.flush()
    db.add(
        Entitlement(
            user_id=user.id,
            plan_id=plan.id,
            starts_at=now,
            ends_at=expires,
            source="manual",
            notes=payload.notes.strip(),
            created_by_id=admin.id,
        )
    )
    db.commit()
    db.refresh(user)

    token, invite = create_invite(db, user, purpose="invite")
    email_result = _deliver_invite(
        user, token, purpose="invite", send_email=payload.send_email
    )
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="user_created",
        details={
            "plan": plan.key,
            "expires_at": expires.isoformat(),
            "email_sent": email_result.get("email_sent"),
        },
        ip=client_ip(request),
    )
    db.commit()
    return _invite_response(user, token, invite.expires_at, email_result)


@router.get("/admin/users/{user_id}")
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    now = datetime.now(UTC)
    sessions = (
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
    actor = aliased(User)
    audit_rows = db.execute(
        select(AuditEvent, actor.email.label("actor_email"))
        .outerjoin(actor, AuditEvent.actor_user_id == actor.id)
        .where(AuditEvent.target_user_id == user.id)
        .order_by(AuditEvent.created_at.desc())
        .limit(30)
    ).all()
    entitlement_rows = db.execute(
        select(Entitlement, Plan)
        .outerjoin(Plan, Entitlement.plan_id == Plan.id)
        .where(Entitlement.user_id == user.id)
        .order_by(Entitlement.created_at.desc())
        .limit(20)
    ).all()
    invites = (
        db.execute(
            select(Invite)
            .where(Invite.user_id == user.id)
            .order_by(Invite.created_at.desc())
            .limit(5)
        )
        .scalars()
        .all()
    )
    created_by = db.get(User, user.created_by_id) if user.created_by_id else None

    return {
        **user_payload(user),
        "notes": user.notes,
        "created_by": created_by.email if created_by else None,
        "active_sessions": len(sessions),
        "sessions": [
            {
                "id": row.id,
                "created_at": row.created_at,
                "last_seen_at": row.last_seen_at,
                "expires_at": row.expires_at,
                "ip": row.ip,
                "user_agent": row.user_agent,
            }
            for row in sessions
        ],
        "events": [
            {
                "id": event.id,
                "action": event.action,
                "actor": actor_email,
                "details": event.details,
                "ip": event.ip,
                "created_at": event.created_at,
            }
            for event, actor_email in audit_rows
        ],
        "entitlements": [
            {
                "id": entitlement.id,
                "plan_key": plan.key if plan else None,
                "plan_name": plan.name if plan else "No plan",
                "starts_at": entitlement.starts_at,
                "ends_at": entitlement.ends_at,
                "source": entitlement.source,
                "notes": entitlement.notes,
                "amount_paid_cents": entitlement.amount_paid_cents,
                "created_at": entitlement.created_at,
            }
            for entitlement, plan in entitlement_rows
        ],
        "invites": [
            {
                "id": invite.id,
                "purpose": invite.purpose,
                "created_at": invite.created_at,
                "expires_at": invite.expires_at,
                "used_at": invite.used_at,
            }
            for invite in invites
        ],
    }


@router.patch("/admin/users/{user_id}/notes")
def update_notes(
    user_id: int,
    payload: NotesUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    notes = payload.notes.strip()
    user.notes = notes
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="user_notes_updated",
        details={"has_notes": bool(notes)},
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return {"user": user_payload(user), "notes": user.notes}


@router.get("/admin/health")
def admin_health(
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> dict:
    """Freshness of the slate, odds sync, scheduler, and model artifacts."""
    return get_admin_health(db)


@router.post("/admin/users/{user_id}/extend")
def extend_user(
    user_id: int,
    payload: ExtendRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    now = datetime.now(UTC)
    current = ensure_utc(user.access_expires_at)
    requested = ensure_utc(payload.expires_at)
    if requested is not None:
        expires = requested
    else:
        base = current if current is not None and current > now else now
        expires = base + timedelta(days=payload.days or 30)
    if expires <= now:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "invalid_expiry",
                "message": "The new expiry must be in the future.",
            },
        )

    user.access_expires_at = expires
    if user.status == "pending":
        user.status = "active" if user.password_hash else "pending"
    db.add(
        Entitlement(
            user_id=user.id,
            plan_id=user.plan_id,
            starts_at=now,
            ends_at=expires,
            source="manual",
            notes=payload.notes.strip(),
            created_by_id=admin.id,
        )
    )
    db.commit()
    db.refresh(user)
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="user_extended",
        details={
            "expires_at": expires.isoformat(),
            "days": payload.days,
        },
        ip=client_ip(request),
    )
    db.commit()
    return {"user": user_payload(user)}


@router.post("/admin/users/{user_id}/plan")
def change_plan(
    user_id: int,
    payload: PlanChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    plan = _get_plan(db, payload.plan_key)
    previous = user.plan.key if user.plan else None
    user.plan_id = plan.id
    db.add(
        Entitlement(
            user_id=user.id,
            plan_id=plan.id,
            starts_at=datetime.now(UTC),
            ends_at=ensure_utc(user.access_expires_at),
            source="manual",
            notes=f"changed from {previous or 'none'}",
            created_by_id=admin.id,
        )
    )
    db.commit()
    db.refresh(user)
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="plan_changed",
        details={"from": previous, "to": plan.key},
        ip=client_ip(request),
    )
    db.commit()
    return {"user": user_payload(user)}


@router.post("/admin/users/{user_id}/suspend")
def suspend_user(
    user_id: int,
    payload: SuspendRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    if user_id == admin.id:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "cannot_suspend_self",
                "message": "You cannot suspend your own admin account.",
            },
        )
    user = _get_user(db, user_id)
    user.status = "suspended"
    db.commit()
    revoke_all_sessions(db, user.id)
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="user_suspended",
        details={"reason": payload.reason.strip()},
        ip=client_ip(request),
    )
    db.commit()
    return {"user": user_payload(user)}


@router.post("/admin/users/{user_id}/reactivate")
def reactivate_user(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    if user.status == "suspended":
        user.status = "active" if user.password_hash else "pending"
        db.commit()
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="user_reactivated",
        ip=client_ip(request),
    )
    db.commit()
    db.refresh(user)
    return {"user": user_payload(user)}


@router.post("/admin/users/{user_id}/invite")
def reissue_invite(
    user_id: int,
    request: Request,
    payload: InviteEmailRequest | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    token, invite = create_invite(db, user, purpose="invite")
    email_result = _deliver_invite(
        user,
        token,
        purpose="invite",
        send_email=bool(payload and payload.send_email),
    )
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="invite_created",
        details={"email_sent": email_result.get("email_sent")},
        ip=client_ip(request),
    )
    db.commit()
    return _invite_response(user, token, invite.expires_at, email_result)


@router.post("/admin/users/{user_id}/reset-password")
def reset_password(
    user_id: int,
    request: Request,
    payload: InviteEmailRequest | None = None,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    revoke_all_sessions(db, user.id)
    token, invite = create_invite(db, user, purpose="reset")
    email_result = _deliver_invite(
        user,
        token,
        purpose="reset",
        send_email=bool(payload and payload.send_email),
    )
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="password_reset",
        details={"email_sent": email_result.get("email_sent")},
        ip=client_ip(request),
    )
    db.commit()
    return _invite_response(user, token, invite.expires_at, email_result)


@router.post("/admin/users/{user_id}/revoke-sessions")
def revoke_sessions(
    user_id: int,
    request: Request,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> dict:
    user = _get_user(db, user_id)
    revoke_all_sessions(db, user.id)
    record_audit(
        db,
        actor_user_id=admin.id,
        target_user_id=user.id,
        action="sessions_revoked",
        ip=client_ip(request),
    )
    db.commit()
    return {"ok": True}


@router.get("/admin/audit")
def list_audit(
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> list[dict]:
    actor = aliased(User)
    target = aliased(User)
    rows = db.execute(
        select(
            AuditEvent,
            actor.email.label("actor_email"),
            target.email.label("target_email"),
        )
        .outerjoin(actor, AuditEvent.actor_user_id == actor.id)
        .outerjoin(target, AuditEvent.target_user_id == target.id)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
    ).all()
    return [
        {
            "id": event.id,
            "action": event.action,
            "actor": actor_email,
            "target": target_email,
            "details": event.details,
            "ip": event.ip,
            "created_at": event.created_at,
        }
        for event, actor_email, target_email in rows
    ]
