"""Billing SaaS do tenant e histórico de pagamentos da mensalidade.

Revision ID: 0049_tenant_billing_access
Revises: 0048_whatsapp_consent_optout
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0049_tenant_billing_access"
down_revision: str | None = "0048_whatsapp_consent_optout"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE TYPE tenant_billing_status AS ENUM "
        "('ACTIVE', 'PAST_DUE', 'BLOCKED', 'CANCELED')"
    )

    op.create_table(
        "tenant_billing",
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "plan_name",
            sa.String(length=120),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column(
            "monthly_price",
            sa.Numeric(precision=12, scale=2),
            server_default=sa.text("0"),
            nullable=False,
        ),
        sa.Column(
            "due_day",
            sa.Integer(),
            server_default=sa.text("5"),
            nullable=False,
        ),
        sa.Column(
            "grace_days",
            sa.Integer(),
            server_default=sa.text("5"),
            nullable=False,
        ),
        sa.Column("paid_until", sa.Date(), nullable=True),
        sa.Column(
            "status",
            postgresql.ENUM(
                "ACTIVE",
                "PAST_DUE",
                "BLOCKED",
                "CANCELED",
                name="tenant_billing_status",
                create_type=False,
            ),
            server_default=sa.text("'ACTIVE'"),
            nullable=False,
        ),
        sa.Column(
            "blocked_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("blocked_reason", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "monthly_price >= 0",
            name="ck_tenant_billing_monthly_price",
        ),
        sa.CheckConstraint(
            "due_day BETWEEN 1 AND 31",
            name="ck_tenant_billing_due_day",
        ),
        sa.CheckConstraint(
            "grace_days BETWEEN 0 AND 120",
            name="ck_tenant_billing_grace_days",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_billing_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("tenant_id", name="pk_tenant_billing"),
    )

    op.create_table(
        "tenant_payments",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
        ),
        sa.Column(
            "amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("paid_at", sa.Date(), nullable=False),
        sa.Column("method", sa.String(length=20), nullable=False),
        sa.Column("reference", sa.String(length=255), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_tenant_payments_amount",
        ),
        sa.CheckConstraint(
            "method IN ('PIX', 'BOLETO', 'CARD', 'TRANSFER', 'CASH', 'OTHER')",
            name="ck_tenant_payments_method",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_payments_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_tenant_payments"),
    )
    op.create_index(
        "ix_tenant_payments_tenant_id",
        "tenant_payments",
        ["tenant_id"],
    )
    op.create_index(
        "ix_tenant_payments_tenant_paid_at",
        "tenant_payments",
        ["tenant_id", "paid_at"],
    )

    op.execute(
        "INSERT INTO tenant_billing (tenant_id) "
        "SELECT id FROM tenants ON CONFLICT DO NOTHING"
    )

    op.execute("ALTER TABLE tenant_billing ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_billing FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_billing_tenant_isolation "
        "ON tenant_billing "
        "USING (tenant_id = "
        "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = "
        "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)"
    )

    op.execute("ALTER TABLE tenant_payments ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_payments FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_payments_tenant_isolation "
        "ON tenant_payments "
        "USING (tenant_id = "
        "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = "
        "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS tenant_payments_tenant_isolation "
        "ON tenant_payments"
    )
    op.execute(
        "DROP POLICY IF EXISTS tenant_billing_tenant_isolation "
        "ON tenant_billing"
    )
    op.drop_index("ix_tenant_payments_tenant_paid_at", table_name="tenant_payments")
    op.drop_index("ix_tenant_payments_tenant_id", table_name="tenant_payments")
    op.drop_table("tenant_payments")
    op.drop_table("tenant_billing")
    op.execute("DROP TYPE tenant_billing_status")
