"""Permite telefone nulo em conversas WEB do chat público.

Revision ID: 0044_ai_phone_nullable
Revises: 0043_appointment_client_name
Create Date: 2026-12-20

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0044_ai_phone_nullable"
down_revision: str | None = "0043_appointment_client_name"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column(
        "ai_conversations",
        "phone",
        existing_type=sa.String(length=20),
        nullable=True,
    )


def downgrade() -> None:
    # Conversas WEB não têm telefone; remove antes de restaurar NOT NULL.
    # Desabilita RLS temporariamente para funcionar também com role owner
    # sujeito a FORCE RLS (o policy é preservado e reativado em seguida).
    op.execute("ALTER TABLE ai_conversations DISABLE ROW LEVEL SECURITY")
    op.execute("DELETE FROM ai_conversations WHERE phone IS NULL")
    op.execute("ALTER TABLE ai_conversations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_conversations FORCE ROW LEVEL SECURITY")
    op.alter_column(
        "ai_conversations",
        "phone",
        existing_type=sa.String(length=20),
        nullable=False,
    )
