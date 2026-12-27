"""RFC 6238 TOTP helpers for administrator two-factor authentication.

Kept dependency-free so the auth layer does not pull in a new package. Secrets
are 160-bit base32 values compatible with Google Authenticator, 1Password,
Authy, and other standard TOTP apps.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

STEP_SECONDS = 30
DIGITS = 6


def new_secret() -> str:
    """Return a new 160-bit base32 secret without padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _decode_secret(secret: str) -> bytes:
    normalized = secret.strip().replace(" ", "").upper()
    padding = "=" * (-len(normalized) % 8)
    return base64.b32decode(normalized + padding, casefold=True)


def code_at(secret: str, timestamp: float | None = None) -> str:
    """Return the six-digit code for a specific moment."""
    moment = time.time() if timestamp is None else timestamp
    counter = int(moment // STEP_SECONDS)
    digest = hmac.new(
        _decode_secret(secret),
        struct.pack(">Q", counter),
        hashlib.sha1,
    ).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % (10**DIGITS)).zfill(DIGITS)


def matching_step(
    secret: str,
    code: str,
    *,
    timestamp: float | None = None,
    window: int = 1,
) -> int | None:
    """Return the time-step counter a code matches, or ``None``.

    Callers that must prevent replay should store the accepted counter and
    reject codes whose step is not strictly greater than the last one used.
    The window accepts one adjacent step in either direction for clock drift.
    """
    candidate = code.strip().replace(" ", "")
    if len(candidate) != DIGITS or not candidate.isdigit():
        return None
    moment = time.time() if timestamp is None else timestamp
    current_step = int(moment // STEP_SECONDS)
    for offset in range(-window, window + 1):
        step = current_step + offset
        expected = code_at(secret, step * STEP_SECONDS)
        if hmac.compare_digest(candidate, expected):
            return step
    return None


def verify_code(
    secret: str,
    code: str,
    *,
    timestamp: float | None = None,
    window: int = 1,
) -> bool:
    """Verify a code, accepting one adjacent time step for clock drift."""
    return (
        matching_step(secret, code, timestamp=timestamp, window=window)
        is not None
    )


def provisioning_uri(secret: str, account_email: str, issuer: str = "PaLaro") -> str:
    label = quote(f"{issuer}:{account_email}", safe="")
    query = urlencode(
        {
            "secret": secret,
            "issuer": issuer,
            "algorithm": "SHA1",
            "digits": DIGITS,
            "period": STEP_SECONDS,
        }
    )
    return f"otpauth://totp/{label}?{query}"


__all__ = [
    "DIGITS",
    "STEP_SECONDS",
    "code_at",
    "matching_step",
    "new_secret",
    "provisioning_uri",
    "verify_code",
]
