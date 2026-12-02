"""Encrypt (or decrypt) TOTP secrets that are already in the users table.

Run this once after setting ``FIELD_ENCRYPTION_KEY`` on an existing deployment.
New secrets are encrypted by the API automatically. The script is idempotent,
so a missed or repeated run is safe.

Usage::

    python -m scripts.encrypt_totp_secrets
    python -m scripts.encrypt_totp_secrets --decrypt   # before a downgrade
"""

from __future__ import annotations

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import (
    decrypt_secret,
    encrypt_secret,
    is_encrypted,
    needs_encryption,
)
from app.db.session import SessionLocal
from app.models.auth import User


def convert_secrets(db: Session, *, decrypt: bool = False) -> int:
    """Convert every stored TOTP secret and return the number changed."""
    users = db.scalars(select(User).where(User.totp_secret.is_not(None))).all()
    changed = 0
    for user in users:
        stored = user.totp_secret
        if not stored:
            continue
        if decrypt:
            if is_encrypted(stored):
                user.totp_secret = decrypt_secret(stored)
                changed += 1
        elif needs_encryption(stored):
            user.totp_secret = encrypt_secret(decrypt_secret(stored))
            changed += 1
    db.commit()
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Encrypt or decrypt TOTP secrets at rest."
    )
    parser.add_argument(
        "--decrypt",
        action="store_true",
        help="write plaintext back (only for a deliberate downgrade)",
    )
    args = parser.parse_args()

    if not settings.field_encryption_key.strip():
        raise SystemExit(
            "FIELD_ENCRYPTION_KEY is not set. Nothing was changed."
        )

    with SessionLocal() as db:
        changed = convert_secrets(db, decrypt=args.decrypt)

    verb = "decrypted" if args.decrypt else "encrypted"
    print(f"{verb} {changed} TOTP secret(s)")


if __name__ == "__main__":
    main()
