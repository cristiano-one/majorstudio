"""Restringe privilégios da role de sistema ao necessário para console/workers.

Revision ID: 0056_restrict_system_role
Revises: 0055_tenant_scoped_composite_fks
Create Date: 2026-12-30

A role `major_system` é usada pelo console master e pela enumeração de
tenants dos workers. Ela precisa de BYPASSRLS, mas não deve manter DML amplo
em todas as tabelas. Esta migration revoga os grants amplos (inclusive
default privileges para tabelas futuras) e concede apenas as tabelas usadas
por essas rotas: tenants, tenant_billing, tenant_payments e audit_logs.
"""

import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0056_restrict_system_role"
down_revision: str | None = "0055_tenant_scoped_composite_fks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ROLE_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _system_role() -> str:
    value = os.environ.get("POSTGRES_SYSTEM_USER", "major_system").strip()
    if not value or not _ROLE_RE.fullmatch(value):
        return "major_system"
    return value


def _role_exists(role: str) -> bool:
    bind = op.get_bind()
    return bool(
        bind.execute(
            sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"),
            {"role": role},
        ).scalar()
    )


def upgrade() -> None:
    role = _system_role()
    if not _role_exists(role):
        return
    quoted = f'"{role}"'
    op.execute(
        sa.text(
            f"REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public "
            f"FROM {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public "
            f"FROM {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"REVOKE ALL ON TABLES FROM {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"REVOKE ALL ON SEQUENCES FROM {quoted}"
        )
    )
    op.execute(sa.text(f"GRANT USAGE ON SCHEMA public TO {quoted}"))
    op.execute(
        sa.text(f"GRANT SELECT, UPDATE ON TABLE public.tenants TO {quoted}")
    )
    op.execute(
        sa.text(
            f"GRANT SELECT, INSERT, UPDATE, DELETE "
            f"ON TABLE public.tenant_billing TO {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"GRANT SELECT, INSERT ON TABLE public.tenant_payments TO {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"GRANT SELECT, INSERT ON TABLE public.audit_logs TO {quoted}"
        )
    )


def downgrade() -> None:
    role = _system_role()
    if not _role_exists(role):
        return
    quoted = f'"{role}"'
    op.execute(
        sa.text(
            f"GRANT SELECT, INSERT, UPDATE, DELETE "
            f"ON ALL TABLES IN SCHEMA public TO {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {quoted}"
        )
    )
    op.execute(
        sa.text(
            f"ALTER DEFAULT PRIVILEGES IN SCHEMA public "
            f"GRANT USAGE, SELECT ON SEQUENCES TO {quoted}"
        )
    )
