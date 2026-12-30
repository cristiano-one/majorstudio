"""Corrige opt-in legado de WhatsApp sem evidência de consentimento.

Revision ID: 0053_whatsapp_opt_in_legacy_fix
Revises: 0052_billing_contract_fields
Create Date: 2026-12-29

A migration 0036 criou ``clients.whatsapp_opt_in`` com default ``true`` e a
0048 passou a preservar valores já gravados. Clientes legados ficaram com
``whatsapp_opt_in = true`` sem qualquer registro de consentimento explícito
(``whatsapp_opt_in_at``, ``whatsapp_consent_source`` ou
``whatsapp_consent_terms_version``). Esta migration corrige esses registros
para ``false`` (opt-out por padrão) e reafirma o default seguro para novos
clientes.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0053_whatsapp_opt_in_legacy_fix"
down_revision: str | None = "0052_billing_contract_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "clients",
        "whatsapp_opt_in",
        server_default=sa.text("false"),
    )
    # Só preserva opt-in quando existe alguma evidência registrada. Registros
    # legados herdados do default true de 0036 têm todos os campos nulos e
    # voltam a nascer sem consentimento até o cliente optar explicitamente.
    op.execute(
        "UPDATE clients SET whatsapp_opt_in = false "
        "WHERE whatsapp_opt_in IS TRUE "
        "AND whatsapp_opt_in_at IS NULL "
        "AND whatsapp_consent_source IS NULL "
        "AND whatsapp_consent_terms_version IS NULL"
    )


def downgrade() -> None:
    # Dados de consentimento não podem ser reconstruídos com segurança; o
    # default seguro permanece inalterado ao voltar para a revisão anterior.
    pass
