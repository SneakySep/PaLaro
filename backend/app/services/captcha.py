"""Cloudflare Turnstile verification for public forms.

Disabled unless both keys are configured. Verification is a best-effort gate
in front of a rate limiter; it never replaces the rate limiter itself.
"""

from __future__ import annotations

import httpx
from fastapi import HTTPException

from app.core.config import settings

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def turnstile_enabled() -> bool:
    return bool(
        settings.turnstile_secret_key.strip() and settings.turnstile_site_key.strip()
    )


def verify_turnstile(token: str | None, ip: str | None = None) -> None:
    """Raise a 400 when a configured Turnstile check fails."""
    if not turnstile_enabled():
        return
    if not token:
        raise HTTPException(
            status_code=400,
            detail={
                "code": "captcha_required",
                "message": "Complete the captcha and try again.",
            },
        )
    payload = {"secret": settings.turnstile_secret_key, "response": token}
    if ip:
        payload["remoteip"] = ip
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.post(VERIFY_URL, data=payload)
            body = response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "captcha_unavailable",
                "message": "The captcha service is unavailable. Try again shortly.",
            },
        ) from exc
    if not body.get("success"):
        raise HTTPException(
            status_code=400,
            detail={
                "code": "captcha_failed",
                "message": "The captcha check failed. Try again.",
            },
        )
