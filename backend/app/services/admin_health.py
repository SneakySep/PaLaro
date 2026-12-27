"""Read-only operational health for the admin console.

The values come from three places: the warehouse tables (slate coverage and
account state), the odds scheduler's report/log files, and the model sidecars
written at training time. Nothing here mutates state or calls an external
service; it is safe to poll from the admin page.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import EmailOutbox
from app.models.auth import User
from app.models.billing import Refund, Subscription, WebhookEvent
from app.models.game import Game
from app.services.mail import mail_configured

BACKEND_ROOT = Path(__file__).resolve().parents[2]
REPORT_DIR = BACKEND_ROOT / "ml" / "reports" / "odds_sync"
MODEL_DIR = BACKEND_ROOT / "ml" / "model_artifacts"
PLAYER_MODEL_DIR = MODEL_DIR / "player"
EASTERN = ZoneInfo("America/New_York")

_LOG_LINE = re.compile(r"^\[(?P<stamp>[^\]]+)\]\s*(?P<message>.*)$")
_FINISHED = re.compile(
    r"finished scoreboard=(?P<scoreboard>\d+)\s+odds=(?P<odds>\d+)"
)
_SEVERITY = {"ok": 0, "warning": 1, "error": 2}


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return _as_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _modified_at(path: Path) -> datetime | None:
    try:
        return datetime.fromtimestamp(path.stat().st_mtime, tz=UTC)
    except OSError:
        return None


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 4)
    except (TypeError, ValueError):
        return None


def _relative(moment: datetime | None, now: datetime) -> str | None:
    if moment is None:
        return None
    seconds = int((now - moment).total_seconds())
    if seconds < 0:
        seconds = -seconds
        if seconds < 3600:
            return f"in {max(1, seconds // 60)}m"
        return f"in {max(1, seconds // 3600)}h"
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def _overall(*statuses: str) -> str:
    return max(statuses, key=lambda value: _SEVERITY.get(value, 0))


def _read_log_lines(limit: int = 240) -> list[str]:
    path = REPORT_DIR / "scheduler.log"
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-limit:]


def _scheduler_health(now: datetime) -> dict[str, Any]:
    lines = _read_log_lines()
    if not lines:
        return {
            "status": "warning",
            "detail": "No scheduler log found.",
            "result": "unknown",
            "last_started_at": None,
            "last_finished_at": None,
            "last_error": None,
            "scoreboard_updates": None,
            "odds_updates": None,
        }

    entries: list[tuple[datetime | None, str]] = []
    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        match = _LOG_LINE.match(line)
        if match:
            entries.append(
                (_parse_datetime(match.group("stamp")), match.group("message").strip())
            )
        else:
            entries.append((None, line))

    start_index: int | None = None
    for index, (_, message) in enumerate(entries):
        if "starting odds snapshot" in message.lower():
            start_index = index
    if start_index is None:
        return {
            "status": "warning",
            "detail": "No scheduled run recorded yet.",
            "result": "unknown",
            "last_started_at": None,
            "last_finished_at": None,
            "last_error": None,
            "scoreboard_updates": None,
            "odds_updates": None,
        }

    started_at = entries[start_index][0]
    finished_at: datetime | None = None
    last_error: str | None = None
    scoreboard_updates: int | None = None
    odds_updates: int | None = None
    result = "running"

    for stamp, message in entries[start_index + 1 :]:
        lower = message.lower()
        finished = _FINISHED.search(message)
        if finished:
            result = "ok"
            finished_at = stamp
            last_error = None
            scoreboard_updates = _int(finished.group("scoreboard"))
            odds_updates = _int(finished.group("odds"))
            continue
        if (
            "preflight failed" in lower
            or "traceback" in lower
            or lower.startswith("error")
            or " failed:" in lower
        ):
            result = "failed"
            last_error = message
            finished_at = None

    if result == "failed":
        status = "error"
        detail = f"Last run failed: {last_error}" if last_error else "Last run failed."
    elif result == "ok":
        status = "ok"
        detail = (
            f"Last run finished {_relative(finished_at or started_at, now)}"
            f" · {scoreboard_updates or 0} scoreboard, {odds_updates or 0} odds updates"
        )
    else:
        status = "warning"
        detail = f"Run started {_relative(started_at, now)} and has not finished."

    return {
        "status": status,
        "detail": detail,
        "result": result,
        "last_started_at": started_at.isoformat() if started_at else None,
        "last_finished_at": finished_at.isoformat() if finished_at else None,
        "last_error": last_error,
        "scoreboard_updates": scoreboard_updates,
        "odds_updates": odds_updates,
    }


def _scoreboard_health(db: Session, now: datetime) -> dict[str, Any]:
    # NBA slates are published in US Eastern time. Between midnight and 06:00
    # ET the previous night's late games may still be in progress, so they are
    # not "unfinished past" yet.
    eastern_now = now.astimezone(EASTERN)
    reference_date = eastern_now.date()
    if eastern_now.hour < 6:
        reference_date -= timedelta(days=1)
    today = reference_date
    horizon_days = max(1, settings.live_sync_horizon_days)
    horizon = today + timedelta(days=horizon_days)

    today_games = (
        db.scalar(
            select(func.count()).select_from(Game).where(Game.game_date == today)
        )
        or 0
    )
    upcoming_games = (
        db.scalar(
            select(func.count())
            .select_from(Game)
            .where(Game.game_date >= today, Game.game_date <= horizon)
        )
        or 0
    )
    next_game_date = db.scalar(
        select(func.min(Game.game_date)).where(Game.game_date >= today)
    )
    last_final_date = db.scalar(
        select(func.max(Game.game_date)).where(Game.status == "final")
    )
    finals_last_7_days = (
        db.scalar(
            select(func.count())
            .select_from(Game)
            .where(
                Game.status == "final",
                Game.game_date >= today - timedelta(days=7),
            )
        )
        or 0
    )
    unfinished_past = (
        db.scalar(
            select(func.count())
            .select_from(Game)
            .where(Game.game_date < today, Game.status == "scheduled")
        )
        or 0
    )

    if unfinished_past:
        status = "warning"
        detail = f"{unfinished_past} past game(s) still marked scheduled."
    elif upcoming_games == 0:
        status = "warning"
        detail = f"No games scheduled in the next {horizon_days} days."
    else:
        status = "ok"
        detail = (
            f"{today_games} game(s) today · {upcoming_games} in the next "
            f"{horizon_days} days"
        )

    return {
        "status": status,
        "detail": detail,
        "today_games": today_games,
        "upcoming_games": upcoming_games,
        "next_game_date": next_game_date.isoformat() if next_game_date else None,
        "last_final_date": last_final_date.isoformat() if last_final_date else None,
        "finals_last_7_days": finals_last_7_days,
        "unfinished_past": unfinished_past,
        "horizon_days": horizon_days,
    }


def _odds_health(now: datetime) -> dict[str, Any]:
    report = _load_json(REPORT_DIR / "latest.json")
    if report is None:
        return {
            "status": "error",
            "detail": "No odds snapshot report found.",
            "generated_at": None,
            "age_hours": None,
            "quotes": 0,
            "stored": 0,
            "events_with_quotes": 0,
            "unmatched_games": 0,
            "unmatched_players": 0,
            "quota_remaining": None,
            "quota_used": None,
        }

    generated_at = _parse_datetime(report.get("generated_at"))
    age_hours = (
        round((now - generated_at).total_seconds() / 3600, 1)
        if generated_at is not None
        else None
    )
    quotes = _int(report.get("quotes"))
    stored = _int(report.get("stored"))
    events_with_quotes = _int(report.get("events_with_quotes"))
    unmatched_games = _int(report.get("unmatched_games"))
    unmatched_players = _int(report.get("unmatched_players"))
    quota_remaining = (
        _int(report.get("quota_remaining"))
        if report.get("quota_remaining") is not None
        else None
    )
    quota_used = (
        _int(report.get("quota_used"))
        if report.get("quota_used") is not None
        else None
    )

    issues: list[str] = []
    status = "ok"
    if generated_at is None:
        status = "error"
        detail = "Snapshot report has no timestamp."
    elif age_hours is not None and age_hours > 72:
        status = "error"
        detail = f"Snapshot is {int(age_hours // 24)}d old."
    else:
        if age_hours is not None and age_hours > 36:
            status = "warning"
            issues.append(f"snapshot {_relative(generated_at, now)}")
        if quota_remaining is not None and quota_remaining < 20:
            status = "error"
            issues.append(f"only {quota_remaining} API credits left")
        elif quota_remaining is not None and quota_remaining < 60:
            status = "warning"
            issues.append(f"{quota_remaining} API credits left")
        if unmatched_games:
            status = "warning" if status == "ok" else status
            issues.append(f"{unmatched_games} unmatched game(s)")
        if unmatched_players:
            status = "warning" if status == "ok" else status
            issues.append(f"{unmatched_players} unmatched player(s)")
        if events_with_quotes == 0:
            status = "warning" if status == "ok" else status
            issues.append("no events priced")
        detail = (
            f"{events_with_quotes} event(s) priced · {quotes} quotes"
            f" · {quota_remaining if quota_remaining is not None else '—'} credits left"
        )
        if issues:
            detail += f" · {'; '.join(issues)}"

    return {
        "status": status,
        "detail": detail,
        "generated_at": generated_at.isoformat() if generated_at else None,
        "age_hours": age_hours,
        "quotes": quotes,
        "stored": stored,
        "events_with_quotes": events_with_quotes,
        "unmatched_games": unmatched_games,
        "unmatched_players": unmatched_players,
        "quota_remaining": quota_remaining,
        "quota_used": quota_used,
    }


def _model_health(now: datetime) -> dict[str, Any]:
    sidecar = _load_json(MODEL_DIR / "feature_columns.json")
    game_modified = _modified_at(MODEL_DIR / "xgb_model.ubj")
    player_artifact = _load_json(PLAYER_MODEL_DIR / "artifact.json")
    player_modified = _modified_at(PLAYER_MODEL_DIR / "artifact.json")
    player_metrics = (
        player_artifact.get("metrics", {}) if player_artifact is not None else {}
    )

    game_age = (
        int((now - game_modified).total_seconds() // 86400)
        if game_modified is not None
        else None
    )
    player_age = (
        int((now - player_modified).total_seconds() // 86400)
        if player_modified is not None
        else None
    )

    game = {
        "version": sidecar.get("version") if sidecar else None,
        "trained_at": game_modified.isoformat() if game_modified else None,
        "age_days": game_age,
        "accuracy": _number((sidecar or {}).get("metrics", {}).get("accuracy")),
        "log_loss": _number((sidecar or {}).get("metrics", {}).get("log_loss")),
        "roc_auc": _number((sidecar or {}).get("metrics", {}).get("roc_auc")),
    }
    availability = player_metrics.get("availability", {}).get("test", {})
    points = player_metrics.get("stats", {}).get("points", {}).get("test", {})
    player = {
        "version": player_artifact.get("version") if player_artifact else None,
        "trained_at": player_artifact.get("trained_at") if player_artifact else None,
        "age_days": player_age,
        "availability_roc_auc": _number(availability.get("roc_auc")),
        "points_mae": _number(points.get("mae")),
    }

    if sidecar is None or player_artifact is None:
        status = "error"
        missing = []
        if sidecar is None:
            missing.append("game")
        if player_artifact is None:
            missing.append("player")
        detail = f"Missing {' and '.join(missing)} model artifact(s)."
    else:
        stale = [age for age in (game_age, player_age) if age is not None and age > 45]
        status = "warning" if stale else "ok"
        detail = (
            f"Game model {game_age if game_age is not None else '—'}d old"
            f" · player model {player_age if player_age is not None else '—'}d old"
        )
        if stale:
            detail += " · retraining may be due"

    return {
        "status": status,
        "detail": detail,
        "game": game,
        "player": player,
    }


def _account_health(db: Session, now: datetime) -> dict[str, int]:
    rows = db.execute(
        select(User.status, User.access_starts_at, User.access_expires_at)
    ).all()
    counts = {
        "total": len(rows),
        "active": 0,
        "pending": 0,
        "scheduled": 0,
        "expiring_7d": 0,
        "expired": 0,
        "suspended": 0,
    }
    soon = now + timedelta(days=7)
    for stored_status, starts_at, expires_at in rows:
        starts = _as_utc(starts_at)
        expires = _as_utc(expires_at)
        if stored_status == "suspended":
            counts["suspended"] += 1
        elif stored_status == "pending":
            counts["pending"] += 1
        elif starts is not None and starts > now:
            counts["scheduled"] += 1
        elif expires is not None and expires <= now:
            counts["expired"] += 1
        else:
            counts["active"] += 1
        if (
            stored_status == "active"
            and expires is not None
            and now < expires <= soon
            and (starts is None or starts <= now)
        ):
            counts["expiring_7d"] += 1
    return counts


def _email_health(db: Session, now: datetime) -> dict[str, Any]:
    """Outbox backlog and SMTP readiness for transactional email."""
    rows = db.execute(
        select(EmailOutbox.status, func.count()).group_by(EmailOutbox.status)
    ).all()
    counts = {str(status): int(count) for status, count in rows}
    queued = counts.get("queued", 0)
    failed = counts.get("failed", 0)
    sent_24h = (
        db.scalar(
            select(func.count())
            .select_from(EmailOutbox)
            .where(
                EmailOutbox.status == "sent",
                EmailOutbox.sent_at >= now - timedelta(days=1),
            )
        )
        or 0
    )
    oldest_queued = _as_utc(
        db.scalar(
            select(func.min(EmailOutbox.created_at)).where(
                EmailOutbox.status == "queued"
            )
        )
    )
    oldest_minutes = (
        max(0, int((now - oldest_queued).total_seconds() // 60))
        if oldest_queued is not None
        else None
    )
    configured = mail_configured()
    stuck_minutes = max(1, settings.email_stuck_minutes)
    stuck_after = timedelta(minutes=stuck_minutes)

    if not configured and (queued or failed):
        status = "error"
        detail = (
            f"SMTP is not configured; {queued + failed} email(s) cannot be "
            "delivered."
        )
    elif oldest_queued is not None and now - oldest_queued > stuck_after:
        status = "error"
        detail = (
            f"{queued} email(s) queued; oldest waiting {oldest_minutes}m "
            "(the outbox flush cron may not be running)."
        )
    elif failed:
        status = "warning"
        detail = f"{failed} email(s) failed delivery and await retry."
    elif queued:
        status = "ok"
        detail = f"{queued} email(s) queued for delivery."
    else:
        status = "ok"
        detail = f"Outbox clear; {sent_24h} sent in the last 24h."

    return {
        "status": status,
        "detail": detail,
        "queued": queued,
        "failed": failed,
        "sent_24h": int(sent_24h),
        "oldest_queued_at": (
            oldest_queued.isoformat() if oldest_queued is not None else None
        ),
        "oldest_queued_minutes": oldest_minutes,
        "smtp_configured": configured,
        "stuck_minutes": stuck_minutes,
    }


def _billing_health(db: Session, now: datetime) -> dict[str, Any]:
    """Failed webhooks, past-due subscriptions, and refunds needing attention."""
    subscription_rows = db.execute(
        select(Subscription.status, func.count()).group_by(Subscription.status)
    ).all()
    subscriptions = {
        str(status): int(count) for status, count in subscription_rows
    }
    active = (
        subscriptions.get("active", 0)
        + subscriptions.get("trialing", 0)
    )
    past_due = subscriptions.get("past_due", 0) + subscriptions.get("unpaid", 0)

    webhook_rows = db.execute(
        select(WebhookEvent.status, func.count()).group_by(WebhookEvent.status)
    ).all()
    webhooks = {str(status): int(count) for status, count in webhook_rows}
    failed_webhooks = webhooks.get("failed", 0)
    stale_webhooks = (
        db.scalar(
            select(func.count())
            .select_from(WebhookEvent)
            .where(
                WebhookEvent.status == "received",
                WebhookEvent.received_at < now - timedelta(minutes=15),
            )
        )
        or 0
    )
    failed_refunds = (
        db.scalar(
            select(func.count())
            .select_from(Refund)
            .where(Refund.status == "failed")
        )
        or 0
    )

    if failed_webhooks:
        status = "error"
        detail = (
            f"{failed_webhooks} failed webhook(s) need replay from Revenue -> "
            "Webhooks."
        )
    elif stale_webhooks:
        status = "warning"
        detail = (
            f"{stale_webhooks} webhook(s) stuck in progress for over 15m; "
            "replay them from Revenue -> Webhooks if the provider did not retry."
        )
    elif past_due:
        status = "warning"
        detail = f"{past_due} subscription(s) are past due."
    elif failed_refunds:
        status = "warning"
        detail = f"{failed_refunds} refund(s) failed and need attention."
    else:
        status = "ok"
        detail = f"No failed webhooks; {active} active subscription(s)."

    return {
        "status": status,
        "detail": detail,
        "active_subscriptions": active,
        "past_due_subscriptions": past_due,
        "failed_webhooks": failed_webhooks,
        "stale_webhooks": int(stale_webhooks),
        "failed_refunds": failed_refunds,
    }


def get_admin_health(db: Session) -> dict[str, Any]:
    """A single payload for the admin health panel."""
    now = datetime.now(UTC)
    scoreboard = _scoreboard_health(db, now)
    odds = _odds_health(now)
    scheduler = _scheduler_health(now)
    models = _model_health(now)
    accounts = _account_health(db, now)
    email = _email_health(db, now)
    billing = _billing_health(db, now)

    return {
        "generated_at": now.isoformat(),
        "overall": _overall(
            scoreboard["status"],
            odds["status"],
            scheduler["status"],
            models["status"],
            email["status"],
            billing["status"],
        ),
        "scoreboard": scoreboard,
        "odds": odds,
        "scheduler": scheduler,
        "models": models,
        "accounts": accounts,
        "email": email,
        "billing": billing,
    }


__all__ = ["get_admin_health"]
