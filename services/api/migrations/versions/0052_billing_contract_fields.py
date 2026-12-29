"""Campos de contrato e fechamento no billing SaaS dos tenants.

Revision ID: 0052_billing_contract_fields
Revises: 0051_billing_access_override
Create Date: 2026-12-29

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0052_billing_contract_fields"
down_revision: str | None = "0051_billing_access_override"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenant_billing",
        sa.Column("closing_day", sa.Integer(), nullable=True),
    )
    op.add_column(
        "tenant_billing",
        sa.Column("contract_started_on", sa.Date(), nullable=True),
    )
    op.add_column(
        "tenant_billing",
        sa.Column("contract_ends_on", sa.Date(), nullable=True),
    )
    op.execute(
        "ALTER TABLE tenant_billing "
        "ADD CONSTRAINT ck_tenant_billing_closing_day "
        "CHECK (closing_day IS NULL OR closing_day BETWEEN 1 AND 31)"
    )
    op.execute(
        "ALTER TABLE tenant_billing "
        "ADD CONSTRAINT ck_tenant_billing_contract_dates "
        "CHECK (contract_started_on IS NULL OR contract_ends_on IS NULL "
        "OR contract_ends_on >= contract_started_on)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE tenant_billing "
        "DROP CONSTRAINT IF EXISTS ck_tenant_billing_contract_dates"
    )
    op.execute(
        "ALTER TABLE tenant_billing "
        "DROP CONSTRAINT IF EXISTS ck_tenant_billing_closing_day"
    )
    op.drop_column("tenant_billing", "contract_ends_on")
    op.drop_column("tenant_billing", "contract_started_on")
    op.drop_column("tenant_billing", "closing_day")
