"""Consulta segura de WABA compartilhada entre tenants.

Revision ID: 0054_whatsapp_shared_waba_lookup
Revises: 0053_whatsapp_opt_in_legacy_fix
Create Date: 2026-12-29

A tabela ``tenant_whatsapp_accounts`` tem RLS por tenant, mas o fluxo de
desconexão precisa saber se outro tenant ainda mantém uma conta CONECTADA na
mesma WABA antes de remover a inscrição do app na Meta (que vale para toda a
WABA). A função devolve apenas um booleano, sem expor token ou dados de outro
tenant.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0054_whatsapp_shared_waba_lookup"
down_revision: str | None = "0053_whatsapp_opt_in_legacy_fix"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION public.waba_has_other_connected_whatsapp_account(
            p_waba_id text,
            p_tenant_id uuid
        )
        RETURNS boolean
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT EXISTS (
                SELECT 1
                FROM public.tenant_whatsapp_accounts
                WHERE waba_id = p_waba_id
                  AND status = 'CONNECTED'
                  AND tenant_id <> p_tenant_id
            )
        $$
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION "
        "public.waba_has_other_connected_whatsapp_account(text, uuid) "
        "FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION "
        "public.waba_has_other_connected_whatsapp_account(text, uuid) "
        "TO major_app"
    )


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS "
        "public.waba_has_other_connected_whatsapp_account(text, uuid)"
    )
