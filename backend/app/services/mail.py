"""Transactional email delivery.

The provider is intentionally SMTP-based: Resend, Postmark, Amazon SES, and a
self-hosted mail server all work with the same settings. Nothing here is called
during app startup, so an unconfigured deployment still runs and the admin UI
can fall back to copyable invite links.
"""

from __future__ import annotations

import smtplib
import ssl
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.account import EmailOutbox


class MailError(Exception):
    """A delivery failure that is safe to show to an administrator."""


def mail_configured() -> bool:
    return bool(settings.smtp_host.strip() and settings.smtp_from.strip())


def activation_link(token: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}/activate?token={quote(token, safe='')}"


def _from_header() -> str:
    address = settings.smtp_from.strip()
    name = settings.smtp_from_name.strip()
    if name and "<" not in address:
        return formataddr((name, address))
    return address


def send_email(
    *,
    to: str,
    subject: str,
    text: str,
    html: str | None = None,
) -> None:
    """Send one message over SMTP, raising ``MailError`` on failure."""
    if not mail_configured():
        raise MailError("Email delivery is not configured.")

    message = EmailMessage()
    message["From"] = _from_header()
    message["To"] = to
    message["Subject"] = subject
    message.set_content(text)
    if html:
        message.add_alternative(html, subtype="html")

    host = settings.smtp_host.strip()
    port = settings.smtp_port
    timeout = settings.smtp_timeout_seconds
    context = ssl.create_default_context()

    try:
        if port == 465:
            with smtplib.SMTP_SSL(
                host, port, timeout=timeout, context=context
            ) as smtp:
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=timeout) as smtp:
                smtp.ehlo()
                if settings.smtp_starttls:
                    smtp.starttls(context=context)
                    smtp.ehlo()
                if settings.smtp_username:
                    smtp.login(settings.smtp_username, settings.smtp_password)
                smtp.send_message(message)
    except (OSError, smtplib.SMTPException) as exc:
        # Never include credentials in the message returned to the admin UI.
        raise MailError(f"Could not send email: {exc}") from exc


def send_invite_email(
    *,
    to: str,
    name: str,
    token: str,
    purpose: str = "invite",
) -> None:
    link = activation_link(token)
    first_name = name.strip().split(" ")[0] if name.strip() else "there"
    safe_name = escape(first_name)
    if purpose == "reset":
        subject = "Reset your PaLaro password"
        action = "choose a new password"
        intro = "An administrator asked us to send you a fresh password link."
    else:
        subject = "Your PaLaro invitation"
        action = "activate your account"
        intro = "An administrator created a PaLaro account for you."
    text = (
        f"Hi {first_name},\n\n"
        f"{intro}\n\n"
        f"Use this single-use link to {action}:\n{link}\n\n"
        f"The link expires in {settings.auth_invite_hours} hours. "
        "If you were not expecting this email, you can ignore it.\n\n"
        "— PaLaro\n"
    )
    html = (
        f"<p>Hi {safe_name},</p>"
        f"<p>{intro}</p>"
        f'<p><a href="{link}">Use this single-use link to {action}</a></p>'
        f"<p>The link expires in {settings.auth_invite_hours} hours. "
        "If you were not expecting this email, you can ignore it.</p>"
        "<p>— PaLaro</p>"
    )
    send_email(to=to, subject=subject, text=text, html=html)


def _frontend_url(path: str) -> str:
    base = settings.public_app_url.rstrip("/")
    return f"{base}{path}"


def verification_link(token: str) -> str:
    return _frontend_url(f"/verify-email?token={quote(token, safe='')}")


def password_reset_link(token: str) -> str:
    return _frontend_url(f"/reset-password?token={quote(token, safe='')}")


def _layout(heading: str, body_html: str) -> str:
    return (
        '<div style="font-family:Arial,Helvetica,sans-serif;color:#0b1b3a;'
        'max-width:520px;margin:0 auto;padding:24px">'
        f'<h1 style="font-size:20px;margin:0 0 16px">{heading}</h1>'
        f"{body_html}"
        '<p style="margin-top:24px;font-size:12px;color:#5b6b86">— PaLaro</p>'
        "</div>"
    )


def render_template(template: str, context: dict) -> tuple[str, str, str]:
    """Render a transactional email into ``(subject, text, html)``."""
    name = str(context.get("name") or "").strip()
    first_name = name.split(" ")[0] if name else "there"
    safe_name = escape(first_name)
    link = context.get("link", "")
    hours = context.get("hours", settings.auth_invite_hours)

    if template == "verify_email":
        subject = "Confirm your PaLaro email"
        text = (
            f"Hi {first_name},\n\n"
            "Confirm this email address to finish setting up your PaLaro account:\n"
            f"{link}\n\nThe link expires in {hours} hours. "
            "If you did not sign up, you can ignore this email.\n\n— PaLaro\n"
        )
        html = _layout(
            "Confirm your email",
            f"<p>Hi {safe_name},</p><p>Confirm this email address to finish "
            f'setting up your PaLaro account.</p><p><a href="{link}">Confirm '
            "email</a></p>"
            f"<p style=\"font-size:12px;color:#5b6b86\">The link expires in "
            f"{hours} hours. If you did not sign up, you can ignore this email.</p>",
        )
    elif template == "password_reset":
        subject = "Reset your PaLaro password"
        text = (
            f"Hi {first_name},\n\n"
            "Use this single-use link to choose a new password:\n"
            f"{link}\n\nThe link expires in {hours} hours. "
            "If you did not request this, you can ignore it.\n\n— PaLaro\n"
        )
        html = _layout(
            "Reset your password",
            f"<p>Hi {safe_name},</p><p>Use this single-use link to choose a "
            f'new password.</p><p><a href="{link}">Choose a new password</a></p>'
            f"<p style=\"font-size:12px;color:#5b6b86\">The link expires in "
            f"{hours} hours. If you did not request this, you can ignore it.</p>",
        )
    elif template == "password_changed":
        subject = "Your PaLaro password changed"
        text = (
            f"Hi {first_name},\n\nYour PaLaro password was just changed and any "
            "other active sessions were signed out. If this was not you, reset "
            "your password immediately.\n\n— PaLaro\n"
        )
        html = _layout(
            "Your password changed",
            f"<p>Hi {safe_name},</p><p>Your PaLaro password was just changed "
            "and any other active sessions were signed out. If this was not you, "
            "reset your password immediately.</p>",
        )
    elif template == "welcome":
        subject = "Welcome to PaLaro"
        text = (
            f"Hi {first_name},\n\nYour email is confirmed. Choose a plan to "
            f"unlock predictions and props:\n{link}\n\n— PaLaro\n"
        )
        html = _layout(
            "Welcome to PaLaro",
            f"<p>Hi {safe_name},</p><p>Your email is confirmed. Choose a plan "
            f'to unlock predictions and props.</p><p><a href="{link}">View '
            "plans</a></p>",
        )
    elif template == "account_deleted":
        subject = "Your PaLaro account is scheduled for closure"
        text = (
            f"Hi {first_name},\n\nYour PaLaro account was closed. Personal "
            "details will be erased after 30 days; billing records are retained "
            "where required by law. You can contact support before then if you "
            "change your mind.\n\n— PaLaro\n"
        )
        html = _layout(
            "Account closed",
            f"<p>Hi {safe_name},</p><p>Your PaLaro account was closed. Personal "
            "details will be erased after 30 days; billing records are retained "
            "where required by law. Contact support before then if you change "
            "your mind.</p>",
        )
    elif template == "reset":
        subject = "Reset your PaLaro password"
        text = (
            f"Hi {first_name},\n\nAn administrator sent you a fresh password "
            f"link:\n{link}\n\nThe link expires in {hours} hours.\n\n— PaLaro\n"
        )
        html = _layout(
            "Reset your password",
            f"<p>Hi {safe_name},</p><p>An administrator sent you a fresh "
            f'password link.</p><p><a href="{link}">Choose a new password</a></p>',
        )
    else:  # invite
        subject = "Your PaLaro invitation"
        text = (
            f"Hi {first_name},\n\nAn administrator created a PaLaro account for "
            f"you. Use this single-use link to activate it:\n{link}\n\nThe link "
            f"expires in {hours} hours.\n\n— PaLaro\n"
        )
        html = _layout(
            "Your PaLaro invitation",
            f"<p>Hi {safe_name},</p><p>An administrator created a PaLaro "
            f'account for you.</p><p><a href="{link}">Activate your account</a></p>',
        )
    return subject, text, html


def queue_email(
    db: Session,
    *,
    to: str,
    template: str,
    context: dict | None = None,
) -> EmailOutbox:
    """Persist an email and, when configured, attempt an immediate send.

    The outbox row is committed before sending so a crash or SMTP failure never
    loses the intent. ``flush_outbox`` retries anything still queued.
    """
    context = context or {}
    subject, text, html = render_template(template, context)
    record = EmailOutbox(
        to_email=to[:255],
        template=template[:48],
        subject=subject[:200],
        context=context,
        status="queued",
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    if settings.email_send_inline and mail_configured():
        record.attempts = (record.attempts or 0) + 1
        try:
            send_email(to=to, subject=subject, text=text, html=html)
        except MailError as exc:
            record.status = "failed"
            record.last_error = str(exc)[:500]
        else:
            record.status = "sent"
            record.sent_at = datetime.now(UTC)
        db.commit()
    return record


def flush_outbox(db: Session, limit: int = 50, max_attempts: int = 5) -> dict:
    """Retry queued and failed emails. Safe to run from cron or a worker."""
    if not mail_configured():
        return {"sent": 0, "failed": 0, "skipped": True}
    rows = list(
        db.execute(
            select(EmailOutbox)
            .where(
                EmailOutbox.status.in_(("queued", "failed")),
                EmailOutbox.attempts < max_attempts,
            )
            .order_by(EmailOutbox.scheduled_at.asc())
            .limit(limit)
        ).scalars()
    )
    sent = failed = 0
    for record in rows:
        _, text, html = render_template(record.template, record.context or {})
        record.attempts = (record.attempts or 0) + 1
        try:
            send_email(
                to=record.to_email,
                subject=record.subject,
                text=text,
                html=html,
            )
        except MailError as exc:
            record.status = "failed"
            record.last_error = str(exc)[:500]
            failed += 1
        else:
            record.status = "sent"
            record.sent_at = datetime.now(UTC)
            record.last_error = ""
            sent += 1
        db.commit()
    return {"sent": sent, "failed": failed, "skipped": False}


__all__ = [
    "MailError",
    "activation_link",
    "flush_outbox",
    "mail_configured",
    "password_reset_link",
    "queue_email",
    "render_template",
    "send_email",
    "send_invite_email",
    "verification_link",
]
