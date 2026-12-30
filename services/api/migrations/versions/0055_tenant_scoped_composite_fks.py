"""Foreign keys compostas por tenant para impedir vínculos cross-tenant.

Revision ID: 0055_tenant_scoped_composite_fks
Revises: 0054_whatsapp_shared_waba_lookup
Create Date: 2026-12-29

As FKs originais referenciavam apenas ``id`` do registro pai. Como o
PostgreSQL verifica FKs sem aplicar a RLS da tabela referenciada, um tenant
podia inserir um registro apontando para o UUID de um registro de outro
tenant (e sofrer efeitos de ON DELETE). Cada FK tenant-scoped passa a ser
composta por ``(tenant_id, coluna)`` contra ``(tenant_id, id)`` do pai, com
índice único ``(tenant_id, id)`` nas tabelas pai.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0055_tenant_scoped_composite_fks"
down_revision: str | None = "0054_whatsapp_shared_waba_lookup"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tabelas pai que recebem índice único (tenant_id, id) para serem alvo de FK
# composta.
_PARENT_TABLES: tuple[str, ...] = (
    "users",
    "services",
    "packages",
    "subscription_plans",
    "clients",
    "medical_records",
    "appointments",
    "client_subscriptions",
    "financial_accounts",
    "financial_entries",
    "cash_register_sessions",
    "ai_conversations",
    "client_credits",
    "inventory_items",
    "sales",
    "automation_rules",
    "commission_rules",
)

# (tabela_filha, coluna, tabela_pai, constraint_original, ondelete)
_FOREIGN_KEYS: tuple[tuple[str, str, str, str, str], ...] = (
    # 0005_catalog
    (
        "package_items",
        "package_id",
        "packages",
        "fk_package_items_package_id_packages",
        "CASCADE",
    ),
    (
        "package_items",
        "service_id",
        "services",
        "fk_package_items_service_id_services",
        "RESTRICT",
    ),
    (
        "subscription_plan_items",
        "plan_id",
        "subscription_plans",
        "fk_subscription_plan_items_plan_id_subscription_plans",
        "CASCADE",
    ),
    (
        "subscription_plan_items",
        "service_id",
        "services",
        "fk_subscription_plan_items_service_id_services",
        "RESTRICT",
    ),
    # 0006_clients
    (
        "client_score_events",
        "client_id",
        "clients",
        "fk_client_score_events_client_id_clients",
        "CASCADE",
    ),
    (
        "client_score_events",
        "created_by",
        "users",
        "fk_client_score_events_created_by_users",
        "SET NULL",
    ),
    (
        "lgpd_consents",
        "client_id",
        "clients",
        "fk_lgpd_consents_client_id_clients",
        "CASCADE",
    ),
    (
        "medical_records",
        "client_id",
        "clients",
        "fk_medical_records_client_id_clients",
        "CASCADE",
    ),
    (
        "medical_records",
        "created_by",
        "users",
        "fk_medical_records_created_by_users",
        "SET NULL",
    ),
    (
        "medical_record_attachments",
        "record_id",
        "medical_records",
        "fk_medical_record_attachments_record_id_medical_records",
        "CASCADE",
    ),
    (
        "medical_record_attachments",
        "created_by",
        "users",
        "fk_medical_record_attachments_created_by_users",
        "SET NULL",
    ),
    # 0007_appointments
    (
        "appointments",
        "client_id",
        "clients",
        "fk_appointments_client_id_clients",
        "RESTRICT",
    ),
    (
        "appointments",
        "collaborator_id",
        "users",
        "fk_appointments_collaborator_id_users",
        "RESTRICT",
    ),
    (
        "appointments",
        "created_by",
        "users",
        "fk_appointments_created_by_users",
        "SET NULL",
    ),
    (
        "appointments",
        "service_id",
        "services",
        "fk_appointments_service_id_services",
        "RESTRICT",
    ),
    # 0008_subscriptions
    (
        "client_subscriptions",
        "client_id",
        "clients",
        "fk_client_subscriptions_client_id_clients",
        "CASCADE",
    ),
    (
        "client_subscriptions",
        "plan_id",
        "subscription_plans",
        "fk_client_subscriptions_plan_id_subscription_plans",
        "RESTRICT",
    ),
    (
        "subscription_usages",
        "appointment_id",
        "appointments",
        "fk_subscription_usages_appointment_id_appointments",
        "SET NULL",
    ),
    (
        "subscription_usages",
        "client_id",
        "clients",
        "fk_subscription_usages_client_id_clients",
        "CASCADE",
    ),
    (
        "subscription_usages",
        "service_id",
        "services",
        "fk_subscription_usages_service_id_services",
        "RESTRICT",
    ),
    (
        "subscription_usages",
        "subscription_id",
        "client_subscriptions",
        "fk_subscription_usages_subscription_id",
        "CASCADE",
    ),
    # 0009_appointment_subscription
    (
        "appointments",
        "subscription_id",
        "client_subscriptions",
        "fk_appointments_subscription_id_client_subscriptions",
        "SET NULL",
    ),
    # 0011_payment_intents
    (
        "payment_intents",
        "appointment_id",
        "appointments",
        "fk_payment_intents_appointment_id_appointments",
        "SET NULL",
    ),
    (
        "payment_intents",
        "client_id",
        "clients",
        "fk_payment_intents_client_id_clients",
        "CASCADE",
    ),
    (
        "payment_intents",
        "subscription_id",
        "client_subscriptions",
        "fk_payment_intents_subscription_id",
        "SET NULL",
    ),
    # 0012_finance
    (
        "financial_entries",
        "account_id",
        "financial_accounts",
        "fk_financial_entries_account_id",
        "RESTRICT",
    ),
    (
        "financial_entries",
        "appointment_id",
        "appointments",
        "fk_financial_entries_appointment_id",
        "SET NULL",
    ),
    (
        "financial_entries",
        "created_by",
        "users",
        "fk_financial_entries_created_by",
        "SET NULL",
    ),
    # 0013_ai_conversations
    (
        "ai_conversations",
        "client_id",
        "clients",
        "fk_ai_conversations_client_id_clients",
        "SET NULL",
    ),
    (
        "ai_messages",
        "conversation_id",
        "ai_conversations",
        "fk_ai_messages_conversation_id",
        "CASCADE",
    ),
    # 0014_birthday_credits
    (
        "client_credits",
        "client_id",
        "clients",
        "fk_client_credits_client_id_clients",
        "CASCADE",
    ),
    # 0015_inventory
    (
        "stock_movements",
        "created_by",
        "users",
        "fk_stock_movements_created_by_users",
        "SET NULL",
    ),
    (
        "stock_movements",
        "item_id",
        "inventory_items",
        "fk_stock_movements_item_id_inventory_items",
        "CASCADE",
    ),
    # 0017_payroll
    (
        "payroll_entries",
        "financial_entry_id",
        "financial_entries",
        "fk_payroll_entries_financial_entry_id_financial_entries",
        "SET NULL",
    ),
    (
        "payroll_entries",
        "user_id",
        "users",
        "fk_payroll_entries_user_id_users",
        "CASCADE",
    ),
    # 0018_tithe_delivery
    (
        "tithe_deliveries",
        "created_by",
        "users",
        "fk_tithe_deliveries_created_by_users",
        "SET NULL",
    ),
    # 0019_client_credit_usage
    (
        "client_credit_usages",
        "appointment_id",
        "appointments",
        "fk_client_credit_usages_appointment_id_appointments",
        "SET NULL",
    ),
    (
        "client_credit_usages",
        "client_id",
        "clients",
        "fk_client_credit_usages_client_id_clients",
        "CASCADE",
    ),
    (
        "client_credit_usages",
        "created_by",
        "users",
        "fk_client_credit_usages_created_by_users",
        "SET NULL",
    ),
    (
        "client_credit_usages",
        "credit_id",
        "client_credits",
        "fk_client_credit_usages_credit_id_client_credits",
        "CASCADE",
    ),
    # 0021_sales
    (
        "sales",
        "account_id",
        "financial_accounts",
        "fk_sales_account_id_financial_accounts",
        "SET NULL",
    ),
    (
        "sales",
        "appointment_id",
        "appointments",
        "fk_sales_appointment_id_appointments",
        "SET NULL",
    ),
    (
        "sales",
        "client_id",
        "clients",
        "fk_sales_client_id_clients",
        "RESTRICT",
    ),
    (
        "sales",
        "collaborator_id",
        "users",
        "fk_sales_collaborator_id_users",
        "SET NULL",
    ),
    (
        "sales",
        "created_by",
        "users",
        "fk_sales_created_by_users",
        "SET NULL",
    ),
    (
        "sales",
        "financial_entry_id",
        "financial_entries",
        "fk_sales_financial_entry_id_financial_entries",
        "SET NULL",
    ),
    (
        "sale_items",
        "inventory_item_id",
        "inventory_items",
        "fk_sale_items_inventory_item_id_inventory_items",
        "SET NULL",
    ),
    (
        "sale_items",
        "sale_id",
        "sales",
        "fk_sale_items_sale_id_sales",
        "CASCADE",
    ),
    (
        "sale_items",
        "service_id",
        "services",
        "fk_sale_items_service_id_services",
        "SET NULL",
    ),
    (
        "client_credit_usages",
        "sale_id",
        "sales",
        "fk_client_credit_usages_sale_id_sales",
        "SET NULL",
    ),
    # 0023_automations
    (
        "automation_runs",
        "appointment_id",
        "appointments",
        "fk_automation_runs_appointment_id_appointments",
        "SET NULL",
    ),
    (
        "automation_runs",
        "client_id",
        "clients",
        "fk_automation_runs_client_id_clients",
        "CASCADE",
    ),
    (
        "automation_runs",
        "rule_id",
        "automation_rules",
        "fk_automation_runs_rule_id_automation_rules",
        "CASCADE",
    ),
    # 0024_fiscal_partner
    (
        "fiscal_invoices",
        "sale_id",
        "sales",
        "fk_fiscal_invoices_sale_id_sales",
        "CASCADE",
    ),
    # 0025_whatsapp_tech_provider
    (
        "tenant_whatsapp_accounts",
        "connected_by",
        "users",
        "fk_tenant_whatsapp_accounts_connected_by_users",
        "SET NULL",
    ),
    # 0032_commissions
    (
        "commission_rules",
        "user_id",
        "users",
        "fk_commission_rules_user_id_users",
        "CASCADE",
    ),
    (
        "commission_rules",
        "service_id",
        "services",
        "fk_commission_rules_service_id_services",
        "CASCADE",
    ),
    (
        "commission_rules",
        "inventory_item_id",
        "inventory_items",
        "fk_commission_rules_inventory_item_id_inventory_items",
        "CASCADE",
    ),
    (
        "appointments",
        "commission_rule_id",
        "commission_rules",
        "fk_appointments_commission_rule_id_commission_rules",
        "SET NULL",
    ),
    (
        "sale_items",
        "commission_rule_id",
        "commission_rules",
        "fk_sale_items_commission_rule_id_commission_rules",
        "SET NULL",
    ),
    # 0046_cash_register_sessions
    (
        "cash_register_sessions",
        "account_id",
        "financial_accounts",
        "fk_cash_register_sessions_account_id_financial_accounts",
        "RESTRICT",
    ),
    (
        "cash_register_sessions",
        "opened_by",
        "users",
        "fk_cash_register_sessions_opened_by_users",
        "SET NULL",
    ),
    (
        "cash_register_sessions",
        "closed_by",
        "users",
        "fk_cash_register_sessions_closed_by_users",
        "SET NULL",
    ),
    (
        "financial_entries",
        "cash_session_id",
        "cash_register_sessions",
        "fk_financial_entries_cash_session_id_cash_register_sessions",
        "SET NULL",
    ),
)

# Colunas NOT NULL que não podem ser limpas automaticamente; a migration
# falha com erro de FK se houver vínculo cross-tenant nesses casos.
_NULLABLE_FK_COLUMNS: frozenset[tuple[str, str]] = frozenset(
    {
        ("client_score_events", "created_by"),
        ("medical_records", "created_by"),
        ("medical_record_attachments", "created_by"),
        ("appointments", "created_by"),
        ("appointments", "subscription_id"),
        ("appointments", "commission_rule_id"),
        ("subscription_usages", "appointment_id"),
        ("payment_intents", "appointment_id"),
        ("payment_intents", "subscription_id"),
        ("financial_entries", "appointment_id"),
        ("financial_entries", "created_by"),
        ("financial_entries", "cash_session_id"),
        ("ai_conversations", "client_id"),
        ("stock_movements", "created_by"),
        ("payroll_entries", "financial_entry_id"),
        ("tithe_deliveries", "created_by"),
        ("client_credit_usages", "appointment_id"),
        ("client_credit_usages", "created_by"),
        ("client_credit_usages", "sale_id"),
        ("sales", "account_id"),
        ("sales", "appointment_id"),
        ("sales", "collaborator_id"),
        ("sales", "created_by"),
        ("sales", "financial_entry_id"),
        ("sale_items", "inventory_item_id"),
        ("sale_items", "service_id"),
        ("sale_items", "commission_rule_id"),
        ("automation_runs", "appointment_id"),
        ("tenant_whatsapp_accounts", "connected_by"),
        ("commission_rules", "service_id"),
        ("commission_rules", "inventory_item_id"),
        ("cash_register_sessions", "opened_by"),
        ("cash_register_sessions", "closed_by"),
    }
)


def _unique_index_name(table: str) -> str:
    return f"uq_{table}_tenant_id_id"


def _composite_constraint_name(child: str, column: str) -> str:
    return f"fk_{child}_tenant_{column}"


def _ondelete_clause(ondelete: str, column: str) -> str:
    # PostgreSQL 15+ permite limitar o SET NULL à coluna da FK, evitando
    # tentar anular tenant_id (NOT NULL).
    if ondelete == "SET NULL":
        return f"ON DELETE SET NULL ({column})"
    return f"ON DELETE {ondelete}"


def upgrade() -> None:
    for parent in _PARENT_TABLES:
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS {_unique_index_name(parent)} "
            f"ON {parent} (tenant_id, id)"
        )

    for child, column, parent, old_name, ondelete in _FOREIGN_KEYS:
        if (child, column) in _NULLABLE_FK_COLUMNS:
            op.execute(
                f"UPDATE {child} AS c SET {column} = NULL "
                f"WHERE c.{column} IS NOT NULL AND NOT EXISTS ("
                f"SELECT 1 FROM {parent} AS p "
                f"WHERE p.id = c.{column} AND p.tenant_id = c.tenant_id)"
            )
        op.execute(f"ALTER TABLE {child} DROP CONSTRAINT {old_name}")
        op.execute(
            f"ALTER TABLE {child} ADD CONSTRAINT "
            f"{_composite_constraint_name(child, column)} "
            f"FOREIGN KEY (tenant_id, {column}) "
            f"REFERENCES {parent} (tenant_id, id) "
            f"{_ondelete_clause(ondelete, column)}"
        )


def downgrade() -> None:
    for child, column, parent, old_name, ondelete in reversed(_FOREIGN_KEYS):
        op.execute(
            f"ALTER TABLE {child} DROP CONSTRAINT "
            f"{_composite_constraint_name(child, column)}"
        )
        op.execute(
            f"ALTER TABLE {child} ADD CONSTRAINT {old_name} "
            f"FOREIGN KEY ({column}) REFERENCES {parent} (id) "
            f"ON DELETE {ondelete}"
        )

    for parent in reversed(_PARENT_TABLES):
        op.execute(f"DROP INDEX IF EXISTS {_unique_index_name(parent)}")
