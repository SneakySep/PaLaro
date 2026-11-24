"""Transactional email delivery.

The provider is intentionally SMTP-based: Resend, Postmark, Amazon SES, and a
self-hosted mail server all work with the same settings. Nothing here is called
during app startup, so an unconfigured deployment still runs and the admin UI
can fall back to copyable invite links.
"""

from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr
from urllib.parse import quote

from app.core.config import settings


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
        f"<p>Hi {first_name},</p>"
        f"<p>{intro}</p>"
        f'<p><a href="{link}">Use this single-use link to {action}</a></p>'
        f"<p>The link expires in {settings.auth_invite_hours} hours. "
        "If you were not expecting this email, you can ignore it.</p>"
        "<p>— PaLaro</p>"
    )
    send_email(to=to, subject=subject, text=text, html=html)


__all__ = [
    "MailError",
    "activation_link",
    "mail_configured",
    "send_email",
    "send_invite_email",
]
