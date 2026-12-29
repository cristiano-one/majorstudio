"""Valida migrations Alembic (upgrade e downgrade) em um banco isolado."""

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import asyncpg
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import make_url

API_DIR = Path(__file__).resolve().parents[2]
MIGRATION_DB_NAME = "major_migrations_test"

pytestmark = pytest.mark.integration


async def _connect(owner_url: str, *, database: str) -> asyncpg.Connection:
    url = make_url(owner_url)
    return await asyncpg.connect(
        host=url.host,
        port=url.port,
        user=url.username,
        password=url.password,
        database=database,
    )


async def _create_database(owner_url: str) -> None:
    connection = await _connect(owner_url, database="postgres")
    try:
        await connection.execute(
            "DROP DATABASE IF EXISTS major_migrations_test WITH (FORCE)"
        )
        await connection.execute("CREATE DATABASE major_migrations_test")
    finally:
        await connection.close()


async def _drop_database(owner_url: str) -> None:
    connection = await _connect(owner_url, database="postgres")
    try:
        await connection.execute(
            "DROP DATABASE IF EXISTS major_migrations_test WITH (FORCE)"
        )
    finally:
        await connection.close()


async def _schema(owner_url: str) -> tuple[set[str], set[str], set[str]]:
    connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
    try:
        tables = await connection.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        enums = await connection.fetch("SELECT typname FROM pg_type WHERE typtype = 'e'")
        functions = await connection.fetch(
            "SELECT proname FROM pg_proc WHERE proname = 'resolve_tenant_id_by_slug'"
        )
        return (
            {row["tablename"] for row in tables},
            {row["typname"] for row in enums},
            {row["proname"] for row in functions},
        )
    finally:
        await connection.close()


def test_migrations_upgrade_and_downgrade(database_urls) -> None:
    owner_url = database_urls["owner"]
    asyncio.run(_create_database(owner_url))

    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )

    expected_tables = {
        "tenants",
        "users",
        "services",
        "packages",
        "package_items",
        "subscription_plans",
        "subscription_plan_items",
        "clients",
        "client_score_events",
        "lgpd_consents",
        "medical_records",
        "medical_record_attachments",
        "audit_logs",
        "appointments",
    }
    expected_enums = {
        "user_role",
        "tax_regime",
        "commission_base",
        "billing_cycle",
        "client_score_rating",
        "appointment_status",
    }

    try:
        command.upgrade(config, "head")
        tables, enums, functions = asyncio.run(_schema(owner_url))
        assert expected_tables <= tables
        assert expected_enums <= enums
        assert "resolve_tenant_id_by_slug" in functions

        command.downgrade(config, "base")
        tables, enums, functions = asyncio.run(_schema(owner_url))
        assert expected_tables.isdisjoint(tables)
        assert expected_enums.isdisjoint(enums)
        assert "resolve_tenant_id_by_slug" not in functions

        command.upgrade(config, "head")
        tables, _, functions = asyncio.run(_schema(owner_url))
        assert expected_tables <= tables
        assert "resolve_tenant_id_by_slug" in functions
    finally:
        asyncio.run(_drop_database(owner_url))


def test_whatsapp_consent_migration_default_false_and_downgrade(
    database_urls,
) -> None:
    owner_url = database_urls["owner"]
    asyncio.run(_create_database(owner_url))
    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )
    tenant_id = uuid4()
    old_default_id = uuid4()
    old_opted_out_id = uuid4()
    new_default_id = uuid4()
    after_downgrade_id = uuid4()
    consent_columns = [
        "whatsapp_opt_in_at",
        "whatsapp_opt_out_at",
        "whatsapp_consent_source",
        "whatsapp_consent_terms_version",
    ]

    async def seed_before_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            await connection.execute(
                "INSERT INTO tenants (id, name, slug) VALUES ($1, $2, $3)",
                tenant_id,
                "Tenant Consent",
                f"consent-{tenant_id.hex[:8]}",
            )
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                old_default_id,
                tenant_id,
                "Cliente Legado",
                "11999999991",
            )
            await connection.execute(
                "INSERT INTO clients "
                "(id, tenant_id, full_name, phone, whatsapp_opt_in) "
                "VALUES ($1, $2, $3, $4, false)",
                old_opted_out_id,
                tenant_id,
                "Cliente OptOut Legado",
                "11999999992",
            )
        finally:
            await connection.close()

    async def assert_after_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            columns = await connection.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'clients' "
                "AND column_name = ANY($1::text[])",
                consent_columns,
            )
            old_default = await connection.fetchval(
                "SELECT whatsapp_opt_in FROM clients WHERE id = $1",
                old_default_id,
            )
            old_opted_out = await connection.fetchval(
                "SELECT whatsapp_opt_in FROM clients WHERE id = $1",
                old_opted_out_id,
            )
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                new_default_id,
                tenant_id,
                "Cliente Novo",
                "11999999993",
            )
            new_default = await connection.fetchval(
                "SELECT whatsapp_opt_in FROM clients WHERE id = $1",
                new_default_id,
            )
        finally:
            await connection.close()
        assert len(columns) == 4
        assert old_default is True
        assert old_opted_out is False
        assert new_default is False

    async def assert_after_downgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            columns = await connection.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'clients' "
                "AND column_name = ANY($1::text[])",
                consent_columns,
            )
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                after_downgrade_id,
                tenant_id,
                "Cliente Após Downgrade",
                "11999999994",
            )
            restored_default = await connection.fetchval(
                "SELECT whatsapp_opt_in FROM clients WHERE id = $1",
                after_downgrade_id,
            )
        finally:
            await connection.close()
        assert columns == []
        assert restored_default is True

    try:
        command.upgrade(config, "0047_whatsapp_window_templates")
        asyncio.run(seed_before_upgrade())
        command.upgrade(config, "head")
        asyncio.run(assert_after_upgrade())
        command.downgrade(config, "0047_whatsapp_window_templates")
        asyncio.run(assert_after_downgrade())
    finally:
        asyncio.run(_drop_database(owner_url))


def test_whatsapp_window_migration_backfills_last_inbound(database_urls) -> None:
    owner_url = database_urls["owner"]
    asyncio.run(_create_database(owner_url))
    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )
    tenant_id = uuid4()
    conversation_id = uuid4()
    empty_conversation_id = uuid4()
    old_inbound = datetime(2026, 1, 1, 10, 0, tzinfo=UTC)
    new_inbound = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    outbound = datetime(2026, 1, 1, 13, 0, tzinfo=UTC)

    async def seed() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            await connection.execute(
                "INSERT INTO tenants (id, name, slug) VALUES ($1, $2, $3)",
                tenant_id,
                "Tenant Migração",
                f"migracao-{tenant_id.hex[:8]}",
            )
            await connection.execute(
                "INSERT INTO ai_conversations (id, tenant_id, phone) "
                "VALUES ($1, $2, $3)",
                conversation_id,
                tenant_id,
                "11999999999",
            )
            await connection.execute(
                "INSERT INTO ai_conversations (id, tenant_id, phone) "
                "VALUES ($1, $2, $3)",
                empty_conversation_id,
                tenant_id,
                "11888888888",
            )
            for direction, created_at in (
                ("INBOUND", old_inbound),
                ("INBOUND", new_inbound),
                ("OUTBOUND", outbound),
            ):
                await connection.execute(
                    "INSERT INTO ai_messages "
                    "(id, tenant_id, conversation_id, direction, content, created_at) "
                    "VALUES ($1, $2, $3, $4::message_direction, $5, $6)",
                    uuid4(),
                    tenant_id,
                    conversation_id,
                    direction,
                    "mensagem",
                    created_at,
                )
        finally:
            await connection.close()

    async def assert_backfill() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            filled = await connection.fetchval(
                "SELECT last_inbound_at FROM ai_conversations WHERE id = $1",
                conversation_id,
            )
            empty = await connection.fetchval(
                "SELECT last_inbound_at FROM ai_conversations WHERE id = $1",
                empty_conversation_id,
            )
            columns = await connection.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'automation_rules' "
                "AND column_name LIKE 'meta_template%'"
            )
        finally:
            await connection.close()
        assert filled is not None
        assert filled.astimezone(UTC) == new_inbound
        assert empty is None
        assert {
            str(row["column_name"]) for row in columns
        } == {
            "meta_template_name",
            "meta_template_language",
            "meta_template_params",
        }

    try:
        command.upgrade(config, "0046_cash_register_sessions")
        asyncio.run(seed())
        command.upgrade(config, "head")
        asyncio.run(assert_backfill())
    finally:
        asyncio.run(_drop_database(owner_url))
