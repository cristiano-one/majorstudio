"""Move o acesso cross-tenant do console/workers para funções restritas.

Revision ID: 0057_system_functions
Revises: 0056_restrict_system_role
Create Date: 2026-12-30

O runtime deixa de conectar com a role privilegiada ``major_system``: ela
passa a ser NOLOGIN, sem senha e com apenas USAGE no schema + SELECT nas
tabelas de tenants/billing. O console master e os workers enumeram dados
cross-tenant exclusivamente por funções SECURITY DEFINER estreitas, com
owner ``major_system`` (BYPASSRLS) e EXECUTE concedido apenas ao role da
aplicação (``major_app``, NOBYPASSRLS).
"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0057_system_functions"
down_revision: str | None = "0056_restrict_system_role"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_FUNCTION_SIGNATURES = (
    "public.system_list_tenants()",
    "public.system_list_tenant_billing()",
    "public.system_list_tenant_payments()",
    "public.system_active_tenants_for_workers()",
    "public.system_billing_due_tenant_ids()",
)

_SYSTEM_LIST_TENANTS_FN = """
CREATE FUNCTION public.system_list_tenants()
RETURNS TABLE (
    id uuid,
    name text,
    slug text,
    tax_regime text,
    business_profile text,
    is_active boolean,
    created_at timestamptz
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        t.id,
        t.name::text,
        t.slug::text,
        t.tax_regime::text,
        t.business_profile::text,
        t.is_active,
        t.created_at
    FROM public.tenants AS t
    ORDER BY t.name, t.id
$$
"""

_SYSTEM_LIST_TENANT_BILLING_FN = """
CREATE FUNCTION public.system_list_tenant_billing()
RETURNS TABLE (
    tenant_id uuid,
    plan_name text,
    monthly_price numeric,
    due_day integer,
    grace_days integer,
    paid_until date,
    closing_day integer,
    access_override_until date,
    contract_started_on date,
    contract_ends_on date,
    status text,
    blocked_at timestamptz,
    blocked_reason text,
    created_at timestamptz,
    updated_at timestamptz
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        b.tenant_id,
        b.plan_name::text,
        b.monthly_price,
        b.due_day,
        b.grace_days,
        b.paid_until,
        b.closing_day,
        b.access_override_until,
        b.contract_started_on,
        b.contract_ends_on,
        b.status::text,
        b.blocked_at,
        b.blocked_reason::text,
        b.created_at,
        b.updated_at
    FROM public.tenant_billing AS b
    ORDER BY b.tenant_id
$$
"""

_SYSTEM_LIST_TENANT_PAYMENTS_FN = """
CREATE FUNCTION public.system_list_tenant_payments()
RETURNS TABLE (
    id uuid,
    tenant_id uuid,
    amount numeric,
    paid_at date,
    method text,
    reference text,
    notes text,
    period_start date,
    period_end date,
    created_at timestamptz
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        p.id,
        p.tenant_id,
        p.amount,
        p.paid_at,
        p.method::text,
        p.reference::text,
        p.notes::text,
        p.period_start,
        p.period_end,
        p.created_at
    FROM public.tenant_payments AS p
    ORDER BY p.tenant_id, p.paid_at, p.created_at, p.id
$$
"""

_SYSTEM_ACTIVE_TENANTS_FOR_WORKERS_FN = """
CREATE FUNCTION public.system_active_tenants_for_workers()
RETURNS TABLE (
    id uuid,
    slug text
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        t.id,
        t.slug::text
    FROM public.tenants AS t
    LEFT JOIN public.tenant_billing AS b
        ON b.tenant_id = t.id
    WHERE t.is_active IS TRUE
      AND (
          b.tenant_id IS NULL
          OR b.status IN ('ACTIVE', 'PAST_DUE')
      )
    ORDER BY t.slug, t.id
$$
"""

_SYSTEM_BILLING_DUE_TENANT_IDS_FN = """
CREATE FUNCTION public.system_billing_due_tenant_ids()
RETURNS TABLE (
    tenant_id uuid
)
LANGUAGE sql
STABLE
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $$
    SELECT
        b.tenant_id
    FROM public.tenant_billing AS b
    WHERE b.paid_until IS NOT NULL
      AND b.status IN ('ACTIVE', 'PAST_DUE')
    ORDER BY b.tenant_id
$$
"""


def _identifier(env_name: str, default: str) -> str:
    """Lê um identificador de role do ambiente, com validação estrita."""
    value = os.environ.get(env_name, default).strip()
    if not value or not _IDENT_RE.fullmatch(value):
        return default
    return value


def _system_role() -> str:
    return _identifier("POSTGRES_SYSTEM_USER", "major_system")


def _app_role() -> str:
    return _identifier("POSTGRES_APP_USER", "major_app")


def _quote(role: str) -> str:
    # A role já foi validada por _IDENT_RE; aspas duplas preservam o nome.
    return f'"{role}"'


def _role_exists(role: str) -> bool:
    bind = op.get_bind()
    return bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
            {"role": role},
        ).scalar()
    )


def upgrade() -> None:
    system_role = _system_role()
    app_role = _app_role()
    system_ident = _quote(system_role)
    app_ident = _quote(app_role)
    role_options = (
        "NOLOGIN PASSWORD NULL NOSUPERUSER NOCREATEDB NOCREATEROLE "
        "NOINHERIT BYPASSRLS"
    )
    if _role_exists(system_role):
        op.execute(
            sa.text(
                f"ALTER ROLE {system_ident} WITH {role_options}"
            )
        )
    else:
        op.execute(
            sa.text(
                f"CREATE ROLE {system_ident} WITH {role_options}"
            )
        )

    # Remove privilégios amplos herdados de versões anteriores (0056 e init
    # antigo) e deixa apenas leitura das tabelas fonte das funções system_*.
    for statement in (
        f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public "
        f"FROM {system_ident}",
        f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public "
        f"FROM {system_ident}",
        f"REVOKE ALL PRIVILEGES ON ALL ROUTINES IN SCHEMA public "
        f"FROM {system_ident}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON TABLES FROM {system_ident}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON SEQUENCES FROM {system_ident}",
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE ALL ON FUNCTIONS FROM {system_ident}",
        f"REVOKE ALL ON SCHEMA public FROM {system_ident}",
    ):
        op.execute(sa.text(statement))
    op.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {system_ident}"))
    for table in ("tenants", "tenant_billing", "tenant_payments"):
        op.execute(
            sa.text(
                f"GRANT SELECT ON TABLE public.{table} TO {system_ident}"
            )
        )

    for function_sql in (
        _SYSTEM_LIST_TENANTS_FN,
        _SYSTEM_LIST_TENANT_BILLING_FN,
        _SYSTEM_LIST_TENANT_PAYMENTS_FN,
        _SYSTEM_ACTIVE_TENANTS_FOR_WORKERS_FN,
        _SYSTEM_BILLING_DUE_TENANT_IDS_FN,
    ):
        op.execute(function_sql)

    for signature in _FUNCTION_SIGNATURES:
        op.execute(
            sa.text(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        )
        op.execute(
            sa.text(f"GRANT EXECUTE ON FUNCTION {signature} TO {app_ident}")
        )
        op.execute(
            sa.text(f"ALTER FUNCTION {signature} OWNER TO {system_ident}")
        )


def downgrade() -> None:
    for signature in reversed(_FUNCTION_SIGNATURES):
        op.execute(sa.text(f"DROP FUNCTION IF EXISTS {signature}"))

    system_role = _system_role()
    if not _role_exists(system_role):
        return
    system_ident = _quote(system_role)
    # Restaura os grants da 0056 (a role permanece NOLOGIN/sem senha, pois a
    # senha antiga não é armazenada nem deve ser recriada pelo downgrade).
    for statement in (
        f"GRANT USAGE ON SCHEMA public TO {system_ident}",
        f"GRANT SELECT, UPDATE ON TABLE public.tenants TO {system_ident}",
        f"GRANT SELECT, INSERT, UPDATE, DELETE "
        f"ON TABLE public.tenant_billing TO {system_ident}",
        f"GRANT SELECT, INSERT ON TABLE public.tenant_payments TO {system_ident}",
        f"GRANT SELECT, INSERT ON TABLE public.audit_logs TO {system_ident}",
    ):
        op.execute(sa.text(statement))
