"""auth, tiers, and audit

Revision ID: b7e3c1a9d2f4
Revises: a7c41f9e2b30
Create Date: 2026-11-19
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7e3c1a9d2f4"
down_revision = "a7c41f9e2b30"
branch_labels = None
depends_on = None


DEFAULT_PLANS = [
    {
        "key": "starter",
        "name": "Starter",
        "rank": 1,
        "price_cents": 900,
        "currency": "USD",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": 1,
            "alternate_lines": False,
            "parlay": False,
            "parlay_max_legs": 0,
            "parlay_max_draws": 0,
            "archive": "recent",
            "export": False,
            "api_access": False,
            "alerts": False,
            "max_sessions": 1,
        },
    },
    {
        "key": "pro",
        "name": "Pro",
        "rank": 2,
        "price_cents": 2900,
        "currency": "USD",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": None,
            "alternate_lines": True,
            "parlay": True,
            "parlay_max_legs": 6,
            "parlay_max_draws": 40000,
            "archive": "full",
            "export": "slate",
            "api_access": False,
            "alerts": False,
            "max_sessions": 2,
        },
    },
    {
        "key": "elite",
        "name": "Elite",
        "rank": 3,
        "price_cents": 7900,
        "currency": "USD",
        "features": {
            "game_predictions": True,
            "props": True,
            "prop_games": None,
            "alternate_lines": True,
            "parlay": True,
            "parlay_max_legs": 10,
            "parlay_max_draws": 100000,
            "archive": "full",
            "export": "history",
            "api_access": True,
            "alerts": True,
            "max_sessions": 3,
        },
    },
]


def upgrade() -> None:
    op.create_table(
        "plans",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("key", sa.String(length=32), nullable=False, unique=True),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.Column(
            "rank", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "price_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "currency",
            sa.String(length=8),
            nullable=False,
            server_default="USD",
        ),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column(
            "active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.true(),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )

    op.create_table(
        "users",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False, unique=True),
        sa.Column(
            "name",
            sa.String(length=120),
            nullable=False,
            server_default="",
        ),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column(
            "role",
            sa.String(length=16),
            nullable=False,
            server_default="user",
        ),
        sa.Column(
            "status",
            sa.String(length=16),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column(
            "access_starts_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "access_expires_at", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "failed_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "must_change_password",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column(
            "notes", sa.Text(), nullable=False, server_default=""
        ),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_index("ix_users_role", "users", ["role"])
    op.create_index("ix_users_status", "users", ["status"])
    op.create_index(
        "ix_users_access_expires_at", "users", ["access_expires_at"]
    )

    op.create_table(
        "user_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "expires_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index(
        "ix_user_sessions_token_hash",
        "user_sessions",
        ["token_hash"],
        unique=True,
    )
    op.create_index(
        "ix_user_sessions_expires_at", "user_sessions", ["expires_at"]
    )

    op.create_table(
        "invites",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column(
            "purpose",
            sa.String(length=16),
            nullable=False,
            server_default="invite",
        ),
        sa.Column(
            "expires_at", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
    )
    op.create_index("ix_invites_user_id", "invites", ["user_id"])
    op.create_index(
        "ix_invites_token_hash", "invites", ["token_hash"], unique=True
    )
    op.create_index("ix_invites_expires_at", "invites", ["expires_at"])

    op.create_table(
        "entitlements",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column(
            "starts_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "source",
            sa.String(length=24),
            nullable=False,
            server_default="manual",
        ),
        sa.Column("amount_paid_cents", sa.Integer(), nullable=True),
        sa.Column("payment_reference", sa.String(length=120), nullable=True),
        sa.Column(
            "notes", sa.Text(), nullable=False, server_default=""
        ),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
    )
    op.create_index(
        "ix_entitlements_user_id", "entitlements", ["user_id"]
    )

    op.create_table(
        "audit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("actor_user_id", sa.Integer(), nullable=True),
        sa.Column("target_user_id", sa.Integer(), nullable=True),
        sa.Column("action", sa.String(length=60), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["target_user_id"], ["users.id"]),
    )
    op.create_index(
        "ix_audit_events_actor_user_id",
        "audit_events",
        ["actor_user_id"],
    )
    op.create_index(
        "ix_audit_events_target_user_id",
        "audit_events",
        ["target_user_id"],
    )
    op.create_index("ix_audit_events_action", "audit_events", ["action"])
    op.create_index(
        "ix_audit_events_created_at", "audit_events", ["created_at"]
    )

    plans = sa.table(
        "plans",
        sa.column("key", sa.String),
        sa.column("name", sa.String),
        sa.column("rank", sa.Integer),
        sa.column("price_cents", sa.Integer),
        sa.column("currency", sa.String),
        sa.column("features", sa.JSON),
        sa.column("active", sa.Boolean),
    )
    op.bulk_insert(
        plans,
        [
            {
                "key": plan["key"],
                "name": plan["name"],
                "rank": plan["rank"],
                "price_cents": plan["price_cents"],
                "currency": plan["currency"],
                "features": plan["features"],
                "active": True,
            }
            for plan in DEFAULT_PLANS
        ],
    )


def downgrade() -> None:
    op.drop_table("audit_events")
    op.drop_table("entitlements")
    op.drop_table("invites")
    op.drop_table("user_sessions")
    op.drop_table("users")
    op.drop_table("plans")
