"""Janela de 24h do WhatsApp e templates aprovados nas automações.

Revision ID: 0047_whatsapp_window_templates
Revises: 0046_cash_register_sessions
Create Date: 2026-12-28

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0047_whatsapp_window_templates"
down_revision: str | None = "0046_cash_register_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "ai_conversations",
        sa.Column(
            "last_inbound_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.create_index(
        "ix_ai_conversations_last_inbound_at",
        "ai_conversations",
        ["last_inbound_at"],
    )

    # O backfill precisa enxergar todas as conversas/mensagens mesmo quando o
    # role de migrations estiver sujeito ao FORCE ROW LEVEL SECURITY.
    op.execute("ALTER TABLE ai_conversations DISABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_messages DISABLE ROW LEVEL SECURITY")
    op.execute(
        """
        UPDATE ai_conversations AS c
        SET last_inbound_at = inbound.max_created_at
        FROM (
            SELECT conversation_id, MAX(created_at) AS max_created_at
            FROM ai_messages
            WHERE direction::text = 'INBOUND'
            GROUP BY conversation_id
        ) AS inbound
        WHERE inbound.conversation_id = c.id
        """
    )
    op.execute("ALTER TABLE ai_messages ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_messages FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_conversations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_conversations FORCE ROW LEVEL SECURITY")

    op.add_column(
        "automation_rules",
        sa.Column(
            "meta_template_name",
            sa.String(length=128),
            nullable=True,
        ),
    )
    op.add_column(
        "automation_rules",
        sa.Column(
            "meta_template_language",
            sa.String(length=16),
            server_default=sa.text("'pt_BR'"),
            nullable=False,
        ),
    )
    op.add_column(
        "automation_rules",
        sa.Column(
            "meta_template_params",
            sa.String(length=500),
            nullable=True,
        ),
    )


def downgrade() -> None:
    op.drop_column("automation_rules", "meta_template_params")
    op.drop_column("automation_rules", "meta_template_language")
    op.drop_column("automation_rules", "meta_template_name")
    op.drop_index(
        "ix_ai_conversations_last_inbound_at",
        table_name="ai_conversations",
    )
    op.drop_column("ai_conversations", "last_inbound_at")
