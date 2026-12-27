"""TOTP replay protection and stronger recovery-code hashes.

Adds ``users.totp_last_used_step`` so an accepted TOTP time step cannot be
replayed, and widens ``two_factor_recovery_codes.code_hash`` for versioned
PBKDF2 hashes (legacy 64-character SHA-256 hashes still fit and remain valid).

Revision ID: d1a7c4e9b2f3
Revises: c3d8f1a6b2e4
Create Date: 2026-12-27 00:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d1a7c4e9b2f3"
down_revision: str | Sequence[str] | None = "c3d8f1a6b2e4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("totp_last_used_step", sa.Integer(), nullable=True),
    )
    op.alter_column(
        "two_factor_recovery_codes",
        "code_hash",
        existing_type=sa.String(length=64),
        type_=sa.String(length=255),
        existing_nullable=False,
    )


def downgrade() -> None:
    # New hashes are longer than the old column and cannot be truncated into
    # something valid; users can regenerate recovery codes after a downgrade.
    op.execute(
        "DELETE FROM two_factor_recovery_codes "
        "WHERE code_hash LIKE 'pbkdf2_sha256$%'"
    )
    op.alter_column(
        "two_factor_recovery_codes",
        "code_hash",
        existing_type=sa.String(length=255),
        type_=sa.String(length=64),
        existing_nullable=False,
    )
    op.drop_column("users", "totp_last_used_step")
