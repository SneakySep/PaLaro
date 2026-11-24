"""Add Stripe checkout orders.

Revision ID: d5b9e2a7c1f4
Revises: c4f8a2d6e1b9
Create Date: 2026-11-23
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d5b9e2a7c1f4"
down_revision: str | Sequence[str] | None = "c4f8a2d6e1b9"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "checkout_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column("stripe_session_id", sa.String(length=255), nullable=True),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column(
            "amount_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "currency",
            sa.String(length=8),
            nullable=False,
            server_default="USD",
        ),
        sa.Column(
            "access_days", sa.Integer(), nullable=False, server_default="30"
        ),
        sa.Column("payment_reference", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "completed_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
    )
    op.create_index(
        "ix_checkout_sessions_user_id", "checkout_sessions", ["user_id"]
    )
    op.create_index(
        "ix_checkout_sessions_stripe_session_id",
        "checkout_sessions",
        ["stripe_session_id"],
        unique=True,
    )
    op.create_index(
        "ix_checkout_sessions_status", "checkout_sessions", ["status"]
    )


def downgrade() -> None:
    op.drop_table("checkout_sessions")
