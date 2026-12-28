"""Consentimento explícito de WhatsApp e registro de opt-out.

Revision ID: 0048_whatsapp_consent_optout
Revises: 0047_whatsapp_window_templates
Create Date: 2026-12-28

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0048_whatsapp_consent_optout"
down_revision: str | None = "0047_whatsapp_window_templates"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Novos clientes passam a nascer sem consentimento de WhatsApp; valores já
    # gravados para clientes antigos são preservados.
    op.alter_column(
        "clients",
        "whatsapp_opt_in",
        server_default=sa.text("false"),
    )
    op.add_column(
        "clients",
        sa.Column(
            "whatsapp_opt_in_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "clients",
        sa.Column(
            "whatsapp_opt_out_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "clients",
        sa.Column(
            "whatsapp_consent_source",
            sa.String(length=32),
            nullable=True,
        ),
    )
    op.add_column(
        "clients",
        sa.Column(
            "whatsapp_consent_terms_version",
            sa.String(length=50),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("clients", "whatsapp_consent_terms_version")
    op.drop_column("clients", "whatsapp_consent_source")
    op.drop_column("clients", "whatsapp_opt_out_at")
    op.drop_column("clients", "whatsapp_opt_in_at")
    op.alter_column(
        "clients",
        "whatsapp_opt_in",
        server_default=sa.text("true"),
    )
