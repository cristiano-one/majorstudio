"""Índices compostos para listagens do painel.

Revision ID: 0045_perf_indexes
Revises: 0044_ai_phone_nullable
Create Date: 2026-12-23

"""

from collections.abc import Sequence

from alembic import op

revision: str = "0045_perf_indexes"
down_revision: str | None = "0044_ai_phone_nullable"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_INDEXES: tuple[tuple[str, str, list[str]], ...] = (
    (
        "ix_appointments_tenant_starts_at",
        "appointments",
        ["tenant_id", "starts_at"],
    ),
    (
        "ix_appointments_tenant_collaborator_starts_at",
        "appointments",
        ["tenant_id", "collaborator_id", "starts_at"],
    ),
    (
        "ix_clients_tenant_full_name",
        "clients",
        ["tenant_id", "full_name"],
    ),
    (
        "ix_users_tenant_full_name",
        "users",
        ["tenant_id", "full_name"],
    ),
    (
        "ix_users_tenant_is_active",
        "users",
        ["tenant_id", "is_active"],
    ),
    (
        "ix_services_tenant_name",
        "services",
        ["tenant_id", "name"],
    ),
)


def upgrade() -> None:
    for name, table, columns in _INDEXES:
        op.create_index(name, table, columns, if_not_exists=True)


def downgrade() -> None:
    for name, table, _columns in reversed(_INDEXES):
        op.drop_index(name, table_name=table, if_exists=True)
