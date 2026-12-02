"""Widen users.totp_secret for encrypted-at-rest values.

Fernet ciphertext is roughly twice the length of the 32-character base32
secret, so the original ``varchar(64)`` cannot hold it.

Revision ID: b8e4f2a6c1d3
Revises: f7d2b4c8e9a1
Create Date: 2026-12-02
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "b8e4f2a6c1d3"
down_revision: str | None = "f7d2b4c8e9a1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "totp_secret",
        existing_type=sa.String(length=64),
        type_=sa.String(length=255),
        existing_nullable=True,
    )


def downgrade() -> None:
    # Truncating ciphertext would silently lock every enrolled account out of
    # two-factor authentication. Require an explicit decrypt first.
    encrypted = op.get_bind().execute(
        sa.text("SELECT count(*) FROM users WHERE totp_secret LIKE 'enc:%'")
    ).scalar_one()
    if encrypted:
        raise RuntimeError(
            f"Cannot downgrade: {encrypted} encrypted TOTP secret(s) still "
            "exist. Run scripts/encrypt_totp_secrets.py --decrypt first."
        )
    op.alter_column(
        "users",
        "totp_secret",
        existing_type=sa.String(length=255),
        type_=sa.String(length=64),
        existing_nullable=True,
    )
