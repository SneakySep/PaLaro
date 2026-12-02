"""Encryption-at-rest tests for TOTP secrets."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings
from app.core.crypto import (
    EncryptionKeyMissing,
    SecretDecryptionError,
    decrypt_secret,
    encrypt_secret,
    is_encrypted,
)

SECRET = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
KEY = "unit-test-field-encryption-key-please-change"


@pytest.fixture
def encryption_key(monkeypatch):
    monkeypatch.setattr(settings, "field_encryption_key", KEY)
    return KEY


def test_secret_round_trips_and_hides_plaintext(encryption_key) -> None:
    stored = encrypt_secret(SECRET)

    assert stored.startswith("enc:v2:")
    assert SECRET not in stored
    assert is_encrypted(stored)
    assert decrypt_secret(stored) == SECRET


def test_encrypting_an_encrypted_value_is_idempotent(encryption_key) -> None:
    stored = encrypt_secret(SECRET)

    assert encrypt_secret(stored) == stored


def test_legacy_plaintext_is_still_accepted(encryption_key) -> None:
    assert decrypt_secret(SECRET) == SECRET
    assert not is_encrypted(SECRET)


def test_legacy_v1_ciphertext_is_still_accepted(encryption_key) -> None:
    from app.core.crypto import _legacy_fernet_for

    token = (
        _legacy_fernet_for(encryption_key)
        .encrypt(SECRET.encode("utf-8"))
        .decode("ascii")
    )

    assert decrypt_secret(f"enc:v1:{token}") == SECRET
    assert is_encrypted(f"enc:v1:{token}")


def test_tampered_ciphertext_is_rejected(encryption_key) -> None:
    stored = encrypt_secret(SECRET)
    tampered = f"{stored[:-1]}x"

    with pytest.raises(SecretDecryptionError):
        decrypt_secret(tampered)


def test_a_different_key_cannot_decrypt(monkeypatch) -> None:
    monkeypatch.setattr(settings, "field_encryption_key", KEY)
    stored = encrypt_secret(SECRET)

    monkeypatch.setattr(settings, "field_encryption_key", f"{KEY}-rotated")
    with pytest.raises(SecretDecryptionError):
        decrypt_secret(stored)


def test_missing_key_falls_back_to_plaintext(monkeypatch) -> None:
    monkeypatch.setattr(settings, "field_encryption_key", "")

    assert encrypt_secret(SECRET) == SECRET


def test_missing_key_cannot_decrypt(monkeypatch) -> None:
    monkeypatch.setattr(settings, "field_encryption_key", KEY)
    stored = encrypt_secret(SECRET)

    monkeypatch.setattr(settings, "field_encryption_key", "")
    with pytest.raises(EncryptionKeyMissing):
        decrypt_secret(stored)


def test_backfill_converts_plaintext_and_upgrades_v1(
    db_session, encryption_key
) -> None:
    from app.core.crypto import _legacy_fernet_for
    from app.models.auth import User
    from scripts.encrypt_totp_secrets import convert_secrets

    v1_token = (
        _legacy_fernet_for(encryption_key)
        .encrypt(SECRET.encode("utf-8"))
        .decode("ascii")
    )
    db_session.add_all(
        [
            User(email="legacy@example.com", totp_secret=SECRET),
            User(
                email="upgrade@example.com",
                totp_secret=f"enc:v1:{v1_token}",
            ),
            User(
                email="already@example.com",
                totp_secret=encrypt_secret("MFRGGZDFMZTWQ2LK"),
            ),
            User(email="none@example.com", totp_secret=None),
        ]
    )
    db_session.commit()

    assert convert_secrets(db_session) == 2
    assert convert_secrets(db_session) == 0

    legacy = db_session.query(User).filter_by(email="legacy@example.com").one()
    assert legacy.totp_secret.startswith("enc:v2:")
    assert decrypt_secret(legacy.totp_secret) == SECRET

    upgraded = db_session.query(User).filter_by(email="upgrade@example.com").one()
    assert upgraded.totp_secret.startswith("enc:v2:")
    assert decrypt_secret(upgraded.totp_secret) == SECRET


def test_production_settings_require_a_real_encryption_key() -> None:
    with pytest.raises(ValidationError, match="FIELD_ENCRYPTION_KEY"):
        Settings(
            database_url="sqlite://",
            auth_cookie_secure=True,
            field_encryption_key="",
        )

    with pytest.raises(ValidationError, match="at least 32"):
        Settings(
            database_url="sqlite://",
            auth_cookie_secure=True,
            field_encryption_key="short",
        )

    configured = Settings(
        database_url="sqlite://",
        auth_cookie_secure=True,
        field_encryption_key="a" * 48,
    )
    assert configured.field_encryption_key
