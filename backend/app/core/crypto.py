"""Authenticated encryption for sensitive values stored in the database.

TOTP secrets are the only field that needs reversible encryption: they are
compared against a rotating code, so a one-way hash will not work. Everything
else (passwords, session tokens, invite tokens) is already hashed.

``FIELD_ENCRYPTION_KEY`` can be any long random string. The Fernet key is
derived with PBKDF2-HMAC-SHA256, so the setting does not have to be a valid
Fernet key itself. Local development may leave the setting empty; production
refuses to start without it (see ``Settings``).

The ``enc:v1:`` prefix marks the original SHA-256 derivation. It is still
readable so an early deployment can upgrade in place; new writes use ``enc:v2:``
and ``scripts/encrypt_totp_secrets.py`` rewrites legacy rows.
"""

from __future__ import annotations

import base64
import hashlib
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

_PREFIX = "enc:v2:"
_LEGACY_PREFIX = "enc:v1:"
_DERIVATION_SALT = b"palaro-field-encryption-v1"
_DERIVATION_ROUNDS = 100_000


class SecretCryptoError(RuntimeError):
    """Base class for encryption / decryption failures."""


class EncryptionKeyMissing(SecretCryptoError):
    """Raised when an encrypted value exists but no key is configured."""


class SecretDecryptionError(SecretCryptoError):
    """Raised when a stored value cannot be authenticated or decrypted."""


@lru_cache(maxsize=4)
def _fernet_for(configured: str) -> Fernet:
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        configured.encode("utf-8"),
        _DERIVATION_SALT,
        _DERIVATION_ROUNDS,
        dklen=32,
    )
    return Fernet(base64.urlsafe_b64encode(derived))


@lru_cache(maxsize=4)
def _legacy_fernet_for(configured: str) -> Fernet:
    derived = hashlib.sha256(configured.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(derived))


def _configured_key() -> str:
    configured = settings.field_encryption_key.strip()
    if not configured:
        raise EncryptionKeyMissing(
            "FIELD_ENCRYPTION_KEY is not set; cannot read or write encrypted "
            "secrets."
        )
    return configured


def _fernet() -> Fernet:
    return _fernet_for(_configured_key())


def is_encrypted(value: str | None) -> bool:
    """Whether a stored value is ciphertext in any supported format."""
    return bool(
        value
        and (value.startswith(_PREFIX) or value.startswith(_LEGACY_PREFIX))
    )


def needs_encryption(value: str | None) -> bool:
    """Whether a stored value is plaintext or needs upgrading to v2."""
    return bool(value and not value.startswith(_PREFIX))


def encrypt_secret(value: str) -> str:
    """Encrypt a value, or leave it alone when no key is configured.

    The plaintext fallback keeps local development and the transition from an
    older deployment working. Production must configure a key, and
    ``scripts/encrypt_totp_secrets.py`` converts legacy rows in one pass.
    """
    if value.startswith(_PREFIX):
        return value
    if not settings.field_encryption_key.strip():
        return value
    token = _fernet().encrypt(value.encode("utf-8")).decode("ascii")
    return f"{_PREFIX}{token}"


def decrypt_secret(value: str) -> str:
    """Decrypt a stored value, accepting legacy v1 and plaintext rows."""
    if value.startswith(_PREFIX):
        fernet = _fernet()
        token = value[len(_PREFIX) :]
    elif value.startswith(_LEGACY_PREFIX):
        fernet = _legacy_fernet_for(_configured_key())
        token = value[len(_LEGACY_PREFIX) :]
    else:
        return value
    try:
        plaintext = fernet.decrypt(token.encode("ascii"))
    except (InvalidToken, ValueError, TypeError) as exc:
        raise SecretDecryptionError(
            "The stored secret could not be decrypted. Check "
            "FIELD_ENCRYPTION_KEY and re-enroll the account if the key changed."
        ) from exc
    return plaintext.decode("utf-8")


__all__ = [
    "EncryptionKeyMissing",
    "SecretCryptoError",
    "SecretDecryptionError",
    "decrypt_secret",
    "encrypt_secret",
    "is_encrypted",
    "needs_encryption",
]
