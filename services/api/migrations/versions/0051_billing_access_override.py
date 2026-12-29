"""Liberação manual temporária de acesso para tenants bloqueados.

Revision ID: 0051_billing_access_override
Revises: 0050_auth_inactive_tenant_lookup
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0051_billing_access_override"
down_revision: str | None = "0050_auth_inactive_tenant_lookup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenant_billing",
        sa.Column("access_override_until", sa.Date(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("tenant_billing", "access_override_until")
