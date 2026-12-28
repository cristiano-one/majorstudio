"""Sessões opcionais de abertura e fechamento de caixa físico.

Revision ID: 0046_cash_register_sessions
Revises: 0045_perf_indexes
Create Date: 2026-12-25

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0046_cash_register_sessions"
down_revision: str | None = "0045_perf_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE TYPE cash_session_status AS ENUM ('OPEN', 'CLOSED')")

    op.add_column(
        "tenant_settings",
        sa.Column(
            "cash_register_enabled",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )

    op.create_table(
        "cash_register_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("account_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "status",
            postgresql.ENUM(
                "OPEN",
                "CLOSED",
                name="cash_session_status",
                create_type=False,
            ),
            server_default=sa.text("'OPEN'"),
            nullable=False,
        ),
        sa.Column("opened_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "opening_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("closed_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "closed_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "expected_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.Column(
            "counted_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.Column(
            "difference_amount",
            sa.Numeric(precision=12, scale=2),
            nullable=True,
        ),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("closing_notes", sa.Text(), nullable=True),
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
            "opening_amount >= 0",
            name="ck_cash_register_sessions_opening_amount",
        ),
        sa.CheckConstraint(
            "counted_amount IS NULL OR counted_amount >= 0",
            name="ck_cash_register_sessions_counted_amount",
        ),
        sa.CheckConstraint(
            "(status = 'OPEN' AND closed_at IS NULL AND counted_amount IS NULL "
            "AND difference_amount IS NULL) OR "
            "(status = 'CLOSED' AND closed_at IS NOT NULL "
            "AND expected_amount IS NOT NULL AND counted_amount IS NOT NULL "
            "AND difference_amount IS NOT NULL)",
            name="ck_cash_register_sessions_state",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_cash_register_sessions_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["account_id"],
            ["financial_accounts.id"],
            name="fk_cash_register_sessions_account_id_financial_accounts",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["opened_by"],
            ["users.id"],
            name="fk_cash_register_sessions_opened_by_users",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["closed_by"],
            ["users.id"],
            name="fk_cash_register_sessions_closed_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_cash_register_sessions"),
    )
    op.create_index(
        "ix_cash_register_sessions_tenant_id",
        "cash_register_sessions",
        ["tenant_id"],
    )
    op.create_index(
        "ix_cash_register_sessions_account_id",
        "cash_register_sessions",
        ["account_id"],
    )
    op.create_index(
        "ix_cash_register_sessions_status",
        "cash_register_sessions",
        ["status"],
    )
    op.create_index(
        "ix_cash_register_sessions_tenant_status_opened",
        "cash_register_sessions",
        ["tenant_id", "status", "opened_at"],
    )
    op.create_index(
        "uq_cash_register_sessions_open_account",
        "cash_register_sessions",
        ["tenant_id", "account_id"],
        unique=True,
        postgresql_where=sa.text("status = 'OPEN'"),
    )

    op.add_column(
        "financial_entries",
        sa.Column(
            "cash_session_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        "fk_financial_entries_cash_session_id_cash_register_sessions",
        "financial_entries",
        "cash_register_sessions",
        ["cash_session_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_financial_entries_cash_session_id",
        "financial_entries",
        ["cash_session_id"],
    )

    op.execute("ALTER TABLE cash_register_sessions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE cash_register_sessions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY cash_register_sessions_tenant_isolation "
        "ON cash_register_sessions "
        "USING (tenant_id = NULLIF(current_setting('app.current_tenant_id', true), '')::uuid) "
        "WITH CHECK (tenant_id = "
        "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)"
    )


def downgrade() -> None:
    op.drop_column("tenant_settings", "cash_register_enabled")

    op.drop_index(
        "ix_financial_entries_cash_session_id",
        table_name="financial_entries",
    )
    op.drop_constraint(
        "fk_financial_entries_cash_session_id_cash_register_sessions",
        "financial_entries",
        type_="foreignkey",
    )
    op.drop_column("financial_entries", "cash_session_id")

    op.execute(
        "DROP POLICY IF EXISTS cash_register_sessions_tenant_isolation "
        "ON cash_register_sessions"
    )
    op.drop_table("cash_register_sessions")
    op.execute("DROP TYPE cash_session_status")
