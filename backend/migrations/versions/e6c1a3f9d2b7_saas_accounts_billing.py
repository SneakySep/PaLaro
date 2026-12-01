"""self-serve accounts, compliance, and billing foundation

Revision ID: e6c1a3f9d2b7
Revises: d5b9e2a7c1f4
Create Date: 2026-11-29
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e6c1a3f9d2b7"
down_revision = "d5b9e2a7c1f4"
branch_labels = None
depends_on = None


# Philippine peso prices for the public launch. Values are centavos.
PHP_PLANS = {
    "starter": {
        "price_cents": 29900,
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
    "pro": {
        "price_cents": 79900,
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
    "elite": {
        "price_cents": 199900,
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
            "api_access": False,
            "alerts": False,
            "max_sessions": 3,
        },
    },
}


def upgrade() -> None:
    # ---- Billing provider tables (created before the columns that reference) ----
    op.create_table(
        "plan_prices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("plan_id", sa.Integer(), nullable=False),
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
        sa.Column(
            "interval", sa.String(length=16), nullable=False, server_default="month"
        ),
        sa.Column(
            "currency", sa.String(length=8), nullable=False, server_default="PHP"
        ),
        sa.Column(
            "amount_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("provider_price_id", sa.String(length=255), nullable=True),
        sa.Column(
            "active", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.UniqueConstraint(
            "plan_id", "provider", "interval", "currency", name="uq_plan_price"
        ),
    )
    op.create_index("ix_plan_prices_plan_id", "plan_prices", ["plan_id"])

    op.create_table(
        "billing_customers",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("provider_customer_id", sa.String(length=255), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint(
            "user_id", "provider", name="uq_billing_customer_user"
        ),
        sa.UniqueConstraint(
            "provider", "provider_customer_id", name="uq_billing_customer_ref"
        ),
    )
    op.create_index(
        "ix_billing_customers_user_id", "billing_customers", ["user_id"]
    )

    op.create_table(
        "subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
        sa.Column("provider_customer_id", sa.String(length=255), nullable=True),
        sa.Column(
            "provider_subscription_id", sa.String(length=255), nullable=True
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default="incomplete",
        ),
        sa.Column(
            "current_period_start", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "current_period_end", sa.DateTime(timezone=True), nullable=True
        ),
        sa.Column(
            "cancel_at_period_end",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("trial_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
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
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.UniqueConstraint(
            "provider",
            "provider_subscription_id",
            name="uq_subscription_provider_ref",
        ),
    )
    op.create_index("ix_subscriptions_user_id", "subscriptions", ["user_id"])
    op.create_index("ix_subscriptions_status", "subscriptions", ["status"])
    op.create_index(
        "ix_subscriptions_provider_subscription_id",
        "subscriptions",
        ["provider_subscription_id"],
    )
    op.create_index(
        "ix_subscriptions_current_period_end",
        "subscriptions",
        ["current_period_end"],
    )

    op.create_table(
        "invoices",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("subscription_id", sa.Integer(), nullable=True),
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
        sa.Column("provider_invoice_id", sa.String(length=255), nullable=True),
        sa.Column("number", sa.String(length=64), nullable=True),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default="open"
        ),
        sa.Column(
            "currency", sa.String(length=8), nullable=False, server_default="PHP"
        ),
        sa.Column(
            "subtotal_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("tax_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("total_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "amount_paid_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "amount_refunded_cents",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("hosted_url", sa.String(length=512), nullable=True),
        sa.Column("pdf_url", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscriptions.id"]),
        sa.UniqueConstraint(
            "provider", "provider_invoice_id", name="uq_invoice_provider_ref"
        ),
    )
    op.create_index("ix_invoices_user_id", "invoices", ["user_id"])
    op.create_index("ix_invoices_status", "invoices", ["status"])

    op.create_table(
        "payments",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("invoice_id", sa.Integer(), nullable=True),
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
        sa.Column("provider_payment_id", sa.String(length=255), nullable=True),
        sa.Column("method", sa.String(length=24), nullable=True),
        sa.Column(
            "amount_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "currency", sa.String(length=8), nullable=False, server_default="PHP"
        ),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default="pending"
        ),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("refunded_cents", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"]),
        sa.UniqueConstraint(
            "provider", "provider_payment_id", name="uq_payment_provider_ref"
        ),
    )
    op.create_index("ix_payments_user_id", "payments", ["user_id"])
    op.create_index("ix_payments_status", "payments", ["status"])

    op.create_table(
        "refunds",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=True),
        sa.Column("invoice_id", sa.Integer(), nullable=True),
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
        sa.Column("provider_refund_id", sa.String(length=255), nullable=True),
        sa.Column(
            "amount_cents", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "currency", sa.String(length=8), nullable=False, server_default="PHP"
        ),
        sa.Column("reason", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "status", sa.String(length=24), nullable=False, server_default="pending"
        ),
        sa.Column("created_by_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["payment_id"], ["payments.id"]),
        sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"]),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"]),
    )
    op.create_index("ix_refunds_user_id", "refunds", ["user_id"])

    op.create_table(
        "webhook_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("provider", sa.String(length=24), nullable=False),
        sa.Column("event_id", sa.String(length=255), nullable=False),
        sa.Column(
            "event_type", sa.String(length=80), nullable=False, server_default=""
        ),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="received"
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("provider", "event_id", name="uq_webhook_event_ref"),
    )
    op.create_index("ix_webhook_events_status", "webhook_events", ["status"])

    op.create_table(
        "coupons",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("code", sa.String(length=40), nullable=False, unique=True),
        sa.Column("percent_off", sa.Integer(), nullable=True),
        sa.Column("amount_off_cents", sa.Integer(), nullable=True),
        sa.Column(
            "currency", sa.String(length=8), nullable=False, server_default="PHP"
        ),
        sa.Column(
            "duration", sa.String(length=16), nullable=False, server_default="once"
        ),
        sa.Column("max_redemptions", sa.Integer(), nullable=True),
        sa.Column("redeemed_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "active", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("provider_coupon_id", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_coupons_code", "coupons", ["code"], unique=True)

    op.create_table(
        "coupon_redemptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("coupon_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("subscription_id", sa.Integer(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(["coupon_id"], ["coupons.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["subscription_id"], ["subscriptions.id"]),
        sa.UniqueConstraint("coupon_id", "user_id", name="uq_coupon_redemption"),
    )
    op.create_index(
        "ix_coupon_redemptions_coupon_id", "coupon_redemptions", ["coupon_id"]
    )
    op.create_index(
        "ix_coupon_redemptions_user_id", "coupon_redemptions", ["user_id"]
    )

    # ---- Account, compliance, and email tables ----
    op.create_table(
        "legal_acceptances",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("document", sa.String(length=32), nullable=False),
        sa.Column("version", sa.String(length=32), nullable=False),
        sa.Column(
            "accepted_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("ip", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_legal_acceptances_user_id", "legal_acceptances", ["user_id"]
    )

    op.create_table(
        "two_factor_recovery_codes",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
    )
    op.create_index(
        "ix_two_factor_recovery_codes_user_id",
        "two_factor_recovery_codes",
        ["user_id"],
    )
    op.create_index(
        "ix_two_factor_recovery_codes_code_hash",
        "two_factor_recovery_codes",
        ["code_hash"],
    )

    op.create_table(
        "waitlist",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False, unique=True),
        sa.Column("name", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("source", sa.String(length=40), nullable=False, server_default=""),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_waitlist_email", "waitlist", ["email"], unique=True)

    op.create_table(
        "email_outbox",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("to_email", sa.String(length=255), nullable=False),
        sa.Column("template", sa.String(length=48), nullable=False),
        sa.Column("subject", sa.String(length=200), nullable=False, server_default=""),
        sa.Column("context", sa.JSON(), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="queued"
        ),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("last_error", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "scheduled_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_email_outbox_to_email", "email_outbox", ["to_email"])
    op.create_index("ix_email_outbox_status", "email_outbox", ["status"])

    op.create_table(
        "analytics_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("event", sa.String(length=48), nullable=False),
        sa.Column("properties", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="SET NULL"
        ),
    )
    op.create_index("ix_analytics_events_user_id", "analytics_events", ["user_id"])
    op.create_index("ix_analytics_events_event", "analytics_events", ["event"])
    op.create_index(
        "ix_analytics_events_created_at", "analytics_events", ["created_at"]
    )

    # ---- New columns on existing tables ----
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True))
    )
    op.add_column("users", sa.Column("pending_email", sa.String(length=255)))
    op.add_column(
        "users",
        sa.Column(
            "timezone",
            sa.String(length=64),
            nullable=False,
            server_default="Asia/Manila",
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "locale", sa.String(length=16), nullable=False, server_default="en-PH"
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "marketing_opt_in",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("signup_ip", sa.String(length=64)))
    op.add_column("users", sa.Column("utm_source", sa.String(length=120)))
    op.add_column("users", sa.Column("utm_medium", sa.String(length=120)))
    op.add_column("users", sa.Column("utm_campaign", sa.String(length=120)))
    op.add_column("users", sa.Column("referral_code", sa.String(length=24)))
    op.add_column("users", sa.Column("referred_by_id", sa.Integer()))
    op.create_foreign_key(
        "fk_users_referred_by_id", "users", "users", ["referred_by_id"], ["id"]
    )
    op.create_index(
        "ix_users_referral_code", "users", ["referral_code"], unique=True
    )

    op.add_column("invites", sa.Column("sent_to", sa.String(length=255)))

    op.add_column("entitlements", sa.Column("subscription_id", sa.Integer()))
    op.add_column("entitlements", sa.Column("invoice_id", sa.Integer()))
    op.create_foreign_key(
        "fk_entitlements_subscription_id",
        "entitlements",
        "subscriptions",
        ["subscription_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_entitlements_invoice_id",
        "entitlements",
        "invoices",
        ["invoice_id"],
        ["id"],
    )

    op.add_column(
        "checkout_sessions",
        sa.Column(
            "provider", sa.String(length=24), nullable=False, server_default="stripe"
        ),
    )
    op.add_column(
        "checkout_sessions",
        sa.Column(
            "mode", sa.String(length=16), nullable=False, server_default="payment"
        ),
    )
    op.add_column(
        "checkout_sessions", sa.Column("plan_price_id", sa.Integer())
    )
    op.add_column(
        "checkout_sessions", sa.Column("subscription_id", sa.Integer())
    )
    op.add_column(
        "checkout_sessions", sa.Column("payment_method", sa.String(length=24))
    )
    op.add_column(
        "checkout_sessions",
        sa.Column(
            "failure_reason", sa.Text(), nullable=False, server_default=""
        ),
    )
    op.create_foreign_key(
        "fk_checkout_sessions_plan_price_id",
        "checkout_sessions",
        "plan_prices",
        ["plan_price_id"],
        ["id"],
    )
    op.create_foreign_key(
        "fk_checkout_sessions_subscription_id",
        "checkout_sessions",
        "subscriptions",
        ["subscription_id"],
        ["id"],
    )

    op.add_column("audit_events", sa.Column("request_id", sa.String(length=64)))

    # ---- Data updates: PHP prices and honest feature flags ----
    plans = sa.table(
        "plans",
        sa.column("key", sa.String),
        sa.column("price_cents", sa.Integer),
        sa.column("currency", sa.String),
        sa.column("features", sa.JSON),
    )
    conn = op.get_bind()
    for key, values in PHP_PLANS.items():
        conn.execute(
            plans.update()
            .where(plans.c.key == key)
            .values(
                price_cents=values["price_cents"],
                currency="PHP",
                features=values["features"],
            )
        )

    # Existing accounts were created before email verification existed: trust
    # their current address and record a legacy terms acceptance so the audit
    # trail starts clean.
    conn.execute(
        sa.text(
            "UPDATE users SET email_verified_at = created_at "
            "WHERE email_verified_at IS NULL"
        )
    )
    conn.execute(
        sa.text(
            "INSERT INTO legal_acceptances (user_id, document, version, accepted_at) "
            "SELECT id, 'terms', 'legacy', created_at FROM users"
        )
    )


def downgrade() -> None:
    op.drop_column("audit_events", "request_id")
    op.drop_constraint(
        "fk_checkout_sessions_subscription_id", "checkout_sessions", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_checkout_sessions_plan_price_id", "checkout_sessions", type_="foreignkey"
    )
    op.drop_column("checkout_sessions", "failure_reason")
    op.drop_column("checkout_sessions", "payment_method")
    op.drop_column("checkout_sessions", "subscription_id")
    op.drop_column("checkout_sessions", "plan_price_id")
    op.drop_column("checkout_sessions", "mode")
    op.drop_column("checkout_sessions", "provider")
    op.drop_constraint(
        "fk_entitlements_invoice_id", "entitlements", type_="foreignkey"
    )
    op.drop_constraint(
        "fk_entitlements_subscription_id", "entitlements", type_="foreignkey"
    )
    op.drop_column("entitlements", "invoice_id")
    op.drop_column("entitlements", "subscription_id")
    op.drop_column("invites", "sent_to")
    op.drop_index("ix_users_referral_code", table_name="users")
    op.drop_constraint("fk_users_referred_by_id", "users", type_="foreignkey")
    op.drop_column("users", "referred_by_id")
    op.drop_column("users", "referral_code")
    op.drop_column("users", "utm_campaign")
    op.drop_column("users", "utm_medium")
    op.drop_column("users", "utm_source")
    op.drop_column("users", "signup_ip")
    op.drop_column("users", "deleted_at")
    op.drop_column("users", "marketing_opt_in")
    op.drop_column("users", "locale")
    op.drop_column("users", "timezone")
    op.drop_column("users", "pending_email")
    op.drop_column("users", "email_verified_at")

    op.drop_table("analytics_events")
    op.drop_table("email_outbox")
    op.drop_table("waitlist")
    op.drop_table("two_factor_recovery_codes")
    op.drop_table("legal_acceptances")
    op.drop_table("coupon_redemptions")
    op.drop_table("coupons")
    op.drop_table("webhook_events")
    op.drop_table("refunds")
    op.drop_table("payments")
    op.drop_table("invoices")
    op.drop_table("subscriptions")
    op.drop_table("billing_customers")
    op.drop_table("plan_prices")
