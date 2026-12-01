"""Widen users.status for self-serve lifecycle values.

``pending_verification`` is longer than the original ``varchar(16)`` and was
rejected by PostgreSQL when an account was created through public signup.

Revision ID: f7d2b4c8e9a1
Revises: e6c1a3f9d2b7
Create Date: 2026-12-01
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f7d2b4c8e9a1"
down_revision: str | None = "e6c1a3f9d2b7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "users",
        "status",
        existing_type=sa.String(length=16),
        type_=sa.String(length=32),
        existing_nullable=False,
    )


def downgrade() -> None:
    # Keep the column narrowable if a verification state is still present.
    op.execute(
        "UPDATE users SET status = 'pending' "
        "WHERE status = 'pending_verification'"
    )
    op.alter_column(
        "users",
        "status",
        existing_type=sa.String(length=32),
        type_=sa.String(length=16),
        existing_nullable=False,
    )
