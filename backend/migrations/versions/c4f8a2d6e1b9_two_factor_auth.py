"""Add TOTP two-factor authentication state.

Revision ID: c4f8a2d6e1b9
Revises: b7e3c1a9d2f4
Create Date: 2026-11-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c4f8a2d6e1b9"
down_revision: str | Sequence[str] | None = "b7e3c1a9d2f4"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("totp_secret", sa.String(length=64)))
    op.add_column(
        "users",
        sa.Column("totp_enabled_at", sa.DateTime(timezone=True)),
    )
    op.add_column(
        "user_sessions",
        sa.Column(
            "two_factor_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
    )
    op.add_column(
        "user_sessions",
        sa.Column(
            "two_factor_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )


def downgrade() -> None:
    op.drop_column("user_sessions", "two_factor_attempts")
    op.drop_column("user_sessions", "two_factor_verified")
    op.drop_column("users", "totp_enabled_at")
    op.drop_column("users", "totp_secret")
