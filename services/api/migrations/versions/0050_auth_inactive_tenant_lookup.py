"""Resolve tenant por slug no login mesmo quando bloqueado/inativo.

Revision ID: 0050_auth_inactive_tenant_lookup
Revises: 0049_tenant_billing_access
Create Date: 2026-12-29

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0050_auth_inactive_tenant_lookup"
down_revision: str | None = "0049_tenant_billing_access"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # O login precisa distinguir "tenant bloqueado" (403 após credenciais
    # corretas) de "slug inexistente" (401 genérico). A função devolve apenas
    # o UUID, sem expor qualquer outro dado do tenant.
    op.execute(
        """
        CREATE FUNCTION public.resolve_tenant_id_by_slug_for_auth(p_slug text)
        RETURNS uuid
        LANGUAGE sql
        STABLE
        SECURITY DEFINER
        SET search_path = pg_catalog, public
        AS $$
            SELECT id
            FROM public.tenants
            WHERE slug = p_slug
            LIMIT 1
        $$
        """
    )
    op.execute(
        "REVOKE ALL ON FUNCTION "
        "public.resolve_tenant_id_by_slug_for_auth(text) FROM PUBLIC"
    )
    op.execute(
        "GRANT EXECUTE ON FUNCTION "
        "public.resolve_tenant_id_by_slug_for_auth(text) TO major_app"
    )


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION IF EXISTS "
        "public.resolve_tenant_id_by_slug_for_auth(text)"
    )
