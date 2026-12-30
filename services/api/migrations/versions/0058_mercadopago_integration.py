"""Integração Mercado Pago: contas por clínica, preapprovals e cobranças SaaS.

Revision ID: 0058_mercadopago_integration
Revises: 0057_system_functions
Create Date: 2026-12-30

"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0058_mercadopago_integration"
down_revision: str | None = "0057_system_functions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_FUNCTIONS = (
    "public.resolve_tenant_id_by_mercadopago_user(text)",
    "public.resolve_tenant_id_by_mercadopago_preapproval(text)",
    "public.resolve_tenant_id_by_platform_charge(text)",
)


def _role(env_name: str, default: str) -> str:
    value = os.environ.get(env_name, default).strip()
    if not value or not _IDENT_RE.fullmatch(value):
        return default
    return value


def _quoted(role: str) -> str:
    return f'"{role}"'


def upgrade() -> None:
    app_role = _role("POSTGRES_APP_USER", "major_app")
    system_role = _role("POSTGRES_SYSTEM_USER", "major_system")
    system_ident = _quoted(system_role)
    app_ident = _quoted(app_role)

    # payment_intents: id externo do gateway (idempotência/consulta)
    op.add_column(
        "payment_intents",
        sa.Column("external_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_payment_intents_provider_external_id",
        "payment_intents",
        ["provider", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    # tenant_payments: origem do pagamento (manual/mercadopago) e id externo
    op.add_column(
        "tenant_payments",
        sa.Column("provider", sa.String(length=30), nullable=True),
    )
    op.add_column(
        "tenant_payments",
        sa.Column("external_id", sa.String(length=64), nullable=True),
    )
    op.create_index(
        "uq_tenant_payments_provider_external_id",
        "tenant_payments",
        ["provider", "external_id"],
        unique=True,
        postgresql_where=sa.text("external_id IS NOT NULL"),
    )

    op.create_table(
        "tenant_payment_accounts",
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "provider",
            sa.String(length=30),
            server_default=sa.text("'mercadopago'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'DISCONNECTED'"),
            nullable=False,
        ),
        sa.Column("connection_type", sa.String(length=20), nullable=True),
        sa.Column("mp_user_id", sa.String(length=64), nullable=True),
        sa.Column("access_token_encrypted", sa.Text(), nullable=True),
        sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "token_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("webhook_secret_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "connected_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("connected_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("last_error", sa.String(length=500), nullable=True),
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
            "status IN ('CONNECTED', 'DISCONNECTED', 'ERROR')",
            name="ck_tenant_payment_accounts_status",
        ),
        sa.CheckConstraint(
            "connection_type IS NULL OR connection_type IN ('OAUTH', 'MANUAL')",
            name="ck_tenant_payment_accounts_connection_type",
        ),
        sa.CheckConstraint(
            "status <> 'CONNECTED' OR "
            "(mp_user_id IS NOT NULL AND access_token_encrypted IS NOT NULL)",
            name="ck_tenant_payment_accounts_connected_fields",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_tenant_payment_accounts_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["connected_by"],
            ["users.id"],
            name="fk_tenant_payment_accounts_connected_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint(
            "tenant_id",
            name="pk_tenant_payment_accounts",
        ),
        sa.UniqueConstraint(
            "mp_user_id",
            name="uq_tenant_payment_accounts_mp_user_id",
        ),
    )

    op.create_table(
        "payment_preapprovals",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("scope", sa.String(length=24), nullable=False),
        sa.Column("reference_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column(
            "provider",
            sa.String(length=30),
            server_default=sa.text("'mercadopago'"),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(length=64), nullable=False),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column("checkout_url", sa.Text(), nullable=True),
        sa.Column(
            "amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column(
            "frequency_months",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
        sa.Column("payer_email", sa.String(length=255), nullable=True),
        sa.Column(
            "external_reference",
            sa.String(length=100),
            nullable=False,
        ),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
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
            "scope IN ('CLIENT_PLAN', 'PLATFORM_BILLING')",
            name="ck_payment_preapprovals_scope",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'AUTHORIZED', 'PAUSED', 'CANCELLED')",
            name="ck_payment_preapprovals_status",
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_payment_preapprovals_amount",
        ),
        sa.CheckConstraint(
            "frequency_months BETWEEN 1 AND 12",
            name="ck_payment_preapprovals_frequency",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_payment_preapprovals_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_payment_preapprovals_created_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_payment_preapprovals"),
        sa.UniqueConstraint(
            "external_id",
            name="uq_payment_preapprovals_external_id",
        ),
    )
    op.create_index(
        "ix_payment_preapprovals_tenant_id",
        "payment_preapprovals",
        ["tenant_id"],
    )
    op.create_index(
        "ix_payment_preapprovals_reference_id",
        "payment_preapprovals",
        ["reference_id"],
    )

    op.create_table(
        "platform_payment_charges",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            server_default=sa.text("gen_random_uuid()"),
            nullable=False,
        ),
        sa.Column("tenant_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "provider",
            sa.String(length=30),
            server_default=sa.text("'mercadopago'"),
            nullable=False,
        ),
        sa.Column(
            "kind",
            sa.String(length=10),
            server_default=sa.text("'PIX'"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            server_default=sa.text("'PENDING'"),
            nullable=False,
        ),
        sa.Column(
            "amount",
            sa.Numeric(precision=12, scale=2),
            nullable=False,
        ),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column(
            "external_reference",
            sa.String(length=64),
            nullable=False,
        ),
        sa.Column("external_id", sa.String(length=64), nullable=True),
        sa.Column("pix_payload", sa.Text(), nullable=True),
        sa.Column("checkout_url", sa.Text(), nullable=True),
        sa.Column(
            "expires_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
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
            "kind IN ('PIX')",
            name="ck_platform_payment_charges_kind",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PAID', 'EXPIRED', 'CANCELLED', 'FAILED')",
            name="ck_platform_payment_charges_status",
        ),
        sa.CheckConstraint(
            "amount > 0",
            name="ck_platform_payment_charges_amount",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name="fk_platform_payment_charges_tenant_id_tenants",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_platform_payment_charges_created_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_platform_payment_charges"),
        sa.UniqueConstraint(
            "external_reference",
            name="uq_platform_payment_charges_external_reference",
        ),
        sa.UniqueConstraint(
            "external_id",
            name="uq_platform_payment_charges_external_id",
        ),
    )
    op.create_index(
        "ix_platform_payment_charges_tenant_id",
        "platform_payment_charges",
        ["tenant_id"],
    )

    for table in (
        "tenant_payment_accounts",
        "payment_preapprovals",
        "platform_payment_charges",
    ):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {table}_tenant_isolation ON {table} "
            "USING (tenant_id = "
            "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid) "
            "WITH CHECK (tenant_id = "
            "NULLIF(current_setting('app.current_tenant_id', true), '')::uuid)"
        )

    # Funções SECURITY DEFINER estreitas para o webhook sem JWT resolver o
    # tenant (retornam apenas o UUID do tenant, nunca tokens/dados).
    op.execute(
        """
        CREATE FUNCTION public.resolve_tenant_id_by_mercadopago_user(
            p_mp_user_id text
        )
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT tenant_id
            FROM public.tenant_payment_accounts
            WHERE mp_user_id = p_mp_user_id
              AND provider = 'mercadopago'
              AND status = 'CONNECTED'
            LIMIT 1
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.resolve_tenant_id_by_mercadopago_preapproval(
            p_external_id text
        )
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT tenant_id
            FROM public.payment_preapprovals
            WHERE external_id = p_external_id
              AND provider = 'mercadopago'
            LIMIT 1
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION public.resolve_tenant_id_by_platform_charge(
            p_external_reference text
        )
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT tenant_id
            FROM public.platform_payment_charges
            WHERE external_reference = p_external_reference
              AND provider = 'mercadopago'
            LIMIT 1
        $$
        """
    )

    op.execute(
        sa.text(
            f"GRANT SELECT ON TABLE public.tenant_payment_accounts, "
            f"public.payment_preapprovals, public.platform_payment_charges "
            f"TO {system_ident}"
        )
    )
    for signature in _FUNCTIONS:
        op.execute(sa.text(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC"))
        op.execute(sa.text(f"GRANT EXECUTE ON FUNCTION {signature} TO {app_ident}"))
        op.execute(sa.text(f"ALTER FUNCTION {signature} OWNER TO {system_ident}"))


def downgrade() -> None:
    for signature in reversed(_FUNCTIONS):
        op.execute(f"DROP FUNCTION IF EXISTS {signature}")

    for table in (
        "platform_payment_charges",
        "payment_preapprovals",
        "tenant_payment_accounts",
    ):
        op.execute(f"DROP POLICY IF EXISTS {table}_tenant_isolation ON {table}")
        op.drop_table(table)

    op.drop_index(
        "uq_tenant_payments_provider_external_id",
        table_name="tenant_payments",
    )
    op.drop_column("tenant_payments", "external_id")
    op.drop_column("tenant_payments", "provider")

    op.drop_index(
        "uq_payment_intents_provider_external_id",
        table_name="payment_intents",
    )
    op.drop_column("payment_intents", "external_id")
