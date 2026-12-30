"""Valida migrations Alembic (upgrade e downgrade) em um banco isolado."""

import asyncio
from datetime import UTC, date, datetime
from decimal import Decimal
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
        "tenant_billing",
        "tenant_payments",
    }
    expected_enums = {
        "user_role",
        "tax_regime",
        "commission_base",
        "billing_cycle",
        "client_score_rating",
        "appointment_status",
        "tenant_billing_status",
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
        # 0053 corrige o valor legado sem evidência de consentimento.
        assert old_default is False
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


def test_tenant_billing_migration_backfills_and_enforces_rls(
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

    async def seed_before_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            await connection.execute(
                "INSERT INTO tenants (id, name, slug, is_active) "
                "VALUES ($1, $2, $3, false)",
                tenant_id,
                "Tenant Billing",
                f"billing-{tenant_id.hex[:8]}",
            )
        finally:
            await connection.close()

    async def assert_after_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            row = await connection.fetchrow(
                "SELECT plan_name, monthly_price, due_day, grace_days, "
                "status::text AS status "
                "FROM tenant_billing WHERE tenant_id = $1",
                tenant_id,
            )
            rls = await connection.fetch(
                "SELECT relname, relrowsecurity, relforcerowsecurity "
                "FROM pg_class "
                "WHERE relname = ANY($1::text[]) ORDER BY relname",
                ["tenant_billing", "tenant_payments"],
            )
            policies = await connection.fetch(
                "SELECT tablename, policyname FROM pg_policies "
                "WHERE schemaname = 'public' "
                "AND tablename = ANY($1::text[])",
                ["tenant_billing", "tenant_payments"],
            )
            indexes = await connection.fetch(
                "SELECT indexname FROM pg_indexes "
                "WHERE schemaname = 'public' AND tablename = 'tenant_payments'"
            )
            auth_fn = await connection.fetchrow(
                "SELECT prosecdef, proconfig, "
                "public.resolve_tenant_id_by_slug_for_auth($1) AS resolved_id "
                "FROM pg_proc "
                "WHERE proname = 'resolve_tenant_id_by_slug_for_auth'",
                f"billing-{tenant_id.hex[:8]}",
            )
            public_exec = await connection.fetchval(
                "SELECT EXISTS ("
                "  SELECT 1 FROM pg_proc p, "
                "  aclexplode(COALESCE(p.proacl, "
                "    acldefault('f', p.proowner))) a "
                "  WHERE p.proname = 'resolve_tenant_id_by_slug_for_auth' "
                "  AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
                ")"
            )
            app_exec = await connection.fetchval(
                "SELECT has_function_privilege("
                "'major_app', "
                "'public.resolve_tenant_id_by_slug_for_auth(text)', "
                "'EXECUTE')"
            )
            override_column = await connection.fetchval(
                "SELECT count(*) FROM information_schema.columns "
                "WHERE table_name = 'tenant_billing' "
                "AND column_name = 'access_override_until'"
            )
        finally:
            await connection.close()
        assert row is not None
        assert row["plan_name"] == ""
        assert str(row["monthly_price"]) == "0.00"
        assert row["due_day"] == 5
        assert row["grace_days"] == 5
        assert row["status"] == "ACTIVE"
        assert [
            (r["relname"], r["relrowsecurity"], r["relforcerowsecurity"])
            for r in rls
        ] == [
            ("tenant_billing", True, True),
            ("tenant_payments", True, True),
        ]
        policy_names = {str(p["policyname"]) for p in policies}
        assert policy_names == {
            "tenant_billing_tenant_isolation",
            "tenant_payments_tenant_isolation",
        }
        index_names = {str(i["indexname"]) for i in indexes}
        assert "ix_tenant_payments_tenant_paid_at" in index_names
        assert auth_fn is not None
        assert auth_fn["prosecdef"] is True
        assert auth_fn["resolved_id"] == tenant_id
        assert any(
            "search_path=pg_catalog, public" in str(item)
            for item in (auth_fn["proconfig"] or [])
        )
        assert public_exec is False
        assert app_exec is True
        assert override_column == 1

    async def assert_after_downgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            tables = await connection.fetch(
                "SELECT tablename FROM pg_tables "
                "WHERE schemaname = 'public' "
                "AND tablename = ANY($1::text[])",
                ["tenant_billing", "tenant_payments"],
            )
            enum_count = await connection.fetchval(
                "SELECT count(*) FROM pg_type "
                "WHERE typname = 'tenant_billing_status'"
            )
            auth_fn_count = await connection.fetchval(
                "SELECT count(*) FROM pg_proc "
                "WHERE proname = 'resolve_tenant_id_by_slug_for_auth'"
            )
        finally:
            await connection.close()
        assert [dict(t) for t in tables] == []
        assert enum_count == 0
        assert auth_fn_count == 0

    try:
        command.upgrade(config, "0048_whatsapp_consent_optout")
        asyncio.run(seed_before_upgrade())
        command.upgrade(config, "head")
        asyncio.run(assert_after_upgrade())
        command.downgrade(config, "0048_whatsapp_consent_optout")
        asyncio.run(assert_after_downgrade())
    finally:
        asyncio.run(_drop_database(owner_url))


def test_billing_contract_fields_migration_upgrade_and_downgrade(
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
    expected_columns = {
        "closing_day": ("integer", "YES"),
        "contract_started_on": ("date", "YES"),
        "contract_ends_on": ("date", "YES"),
    }
    expected_constraints = {
        "ck_tenant_billing_closing_day",
        "ck_tenant_billing_contract_dates",
    }

    async def seed_before_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            await connection.execute(
                "INSERT INTO tenants (id, name, slug) VALUES ($1, $2, $3)",
                tenant_id,
                "Tenant Contrato",
                f"contrato-{tenant_id.hex[:8]}",
            )
            await connection.execute(
                "INSERT INTO tenant_billing "
                "(tenant_id, plan_name, monthly_price, due_day, grace_days) "
                "VALUES ($1, $2, $3, $4, $5)",
                tenant_id,
                "Plano Contrato",
                Decimal("199.90"),
                10,
                7,
            )
        finally:
            await connection.close()

    async def assert_after_upgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            columns = await connection.fetch(
                "SELECT column_name, data_type, is_nullable "
                "FROM information_schema.columns "
                "WHERE table_name = 'tenant_billing' "
                "AND column_name = ANY($1::text[]) "
                "ORDER BY column_name",
                list(expected_columns),
            )
            constraints = await connection.fetch(
                "SELECT conname, pg_get_constraintdef(oid) AS definition "
                "FROM pg_constraint "
                "WHERE conrelid = 'public.tenant_billing'::regclass "
                "AND contype = 'c' AND conname = ANY($1::text[])",
                list(expected_constraints),
            )
            await connection.execute(
                "UPDATE tenant_billing SET closing_day = 10, "
                "contract_started_on = $2::date, contract_ends_on = $3::date "
                "WHERE tenant_id = $1",
                tenant_id,
                date(2026, 1, 1),
                date(2026, 12, 31),
            )
            saved = await connection.fetchrow(
                "SELECT closing_day, contract_started_on, contract_ends_on "
                "FROM tenant_billing WHERE tenant_id = $1",
                tenant_id,
            )
            invalid_closing_day = False
            try:
                await connection.execute(
                    "UPDATE tenant_billing SET closing_day = 32 "
                    "WHERE tenant_id = $1",
                    tenant_id,
                )
            except asyncpg.CheckViolationError:
                invalid_closing_day = True
            invalid_contract_dates = False
            try:
                await connection.execute(
                    "UPDATE tenant_billing SET contract_ends_on = $2::date "
                    "WHERE tenant_id = $1",
                    tenant_id,
                    date(2025, 12, 31),
                )
            except asyncpg.CheckViolationError:
                invalid_contract_dates = True
            cleared = await connection.fetchrow(
                "UPDATE tenant_billing SET closing_day = NULL, "
                "contract_started_on = NULL, contract_ends_on = NULL "
                "WHERE tenant_id = $1 "
                "RETURNING closing_day, contract_started_on, contract_ends_on",
                tenant_id,
            )
        finally:
            await connection.close()
        assert {
            str(row["column_name"]): (
                str(row["data_type"]),
                str(row["is_nullable"]),
            )
            for row in columns
        } == expected_columns
        definitions = {
            str(row["conname"]): str(row["definition"]) for row in constraints
        }
        assert set(definitions) == expected_constraints
        assert "closing_day" in definitions["ck_tenant_billing_closing_day"]
        assert "contract_ends_on" in definitions["ck_tenant_billing_contract_dates"]
        assert "contract_started_on" in definitions["ck_tenant_billing_contract_dates"]
        assert saved is not None
        assert saved["closing_day"] == 10
        assert saved["contract_started_on"] == date(2026, 1, 1)
        assert saved["contract_ends_on"] == date(2026, 12, 31)
        assert invalid_closing_day is True
        assert invalid_contract_dates is True
        assert cleared is not None
        assert cleared["closing_day"] is None
        assert cleared["contract_started_on"] is None
        assert cleared["contract_ends_on"] is None

    async def assert_after_downgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            columns = await connection.fetch(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'tenant_billing' "
                "AND column_name = ANY($1::text[])",
                list(expected_columns),
            )
            constraints = await connection.fetch(
                "SELECT conname FROM pg_constraint "
                "WHERE conrelid = 'public.tenant_billing'::regclass "
                "AND conname = ANY($1::text[])",
                list(expected_constraints),
            )
            row = await connection.fetchrow(
                "SELECT plan_name, monthly_price, due_day, grace_days "
                "FROM tenant_billing WHERE tenant_id = $1",
                tenant_id,
            )
        finally:
            await connection.close()
        assert [dict(item) for item in columns] == []
        assert [dict(item) for item in constraints] == []
        assert row is not None
        assert row["plan_name"] == "Plano Contrato"
        assert str(row["monthly_price"]) == "199.90"
        assert row["due_day"] == 10
        assert row["grace_days"] == 7

    try:
        command.upgrade(config, "0051_billing_access_override")
        asyncio.run(seed_before_upgrade())
        command.upgrade(config, "0052_billing_contract_fields")
        asyncio.run(assert_after_upgrade())
        command.downgrade(config, "0051_billing_access_override")
        asyncio.run(assert_after_downgrade())
        command.upgrade(config, "0052_billing_contract_fields")
        asyncio.run(assert_after_upgrade())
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


def test_whatsapp_opt_in_corrective_migration_resets_only_unverified_legacy(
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
    legacy_id = uuid4()
    verified_id = uuid4()
    opted_out_id = uuid4()

    async def seed() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            await connection.execute(
                "INSERT INTO tenants (id, name, slug) VALUES ($1, $2, $3)",
                tenant_id,
                "Tenant Opt-in",
                f"optin-{tenant_id.hex[:8]}",
            )
            await connection.execute(
                "INSERT INTO clients "
                "(id, tenant_id, full_name, phone, whatsapp_opt_in) "
                "VALUES ($1, $2, $3, $4, true)",
                legacy_id,
                tenant_id,
                "Legado Sem Evidência",
                "11999990001",
            )
            await connection.execute(
                "INSERT INTO clients "
                "(id, tenant_id, full_name, phone, whatsapp_opt_in, "
                "whatsapp_opt_in_at, whatsapp_consent_source, "
                "whatsapp_consent_terms_version) "
                "VALUES ($1, $2, $3, $4, true, now(), 'PANEL', 'v1')",
                verified_id,
                tenant_id,
                "Opt-in Com Evidência",
                "11999990002",
            )
            await connection.execute(
                "INSERT INTO clients "
                "(id, tenant_id, full_name, phone, whatsapp_opt_in) "
                "VALUES ($1, $2, $3, $4, false)",
                opted_out_id,
                tenant_id,
                "Opt-out",
                "11999990003",
            )
        finally:
            await connection.close()

    async def assert_corrected() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        new_id = uuid4()
        try:
            values = {
                str(row["id"]): bool(row["whatsapp_opt_in"])
                for row in await connection.fetch(
                    "SELECT id, whatsapp_opt_in FROM clients "
                    "WHERE id = ANY($1::uuid[])",
                    [legacy_id, verified_id, opted_out_id],
                )
            }
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                new_id,
                tenant_id,
                "Novo Cliente",
                f"119{uuid4().int % 10**8:08d}",
            )
            new_default = await connection.fetchval(
                "SELECT whatsapp_opt_in FROM clients WHERE id = $1",
                new_id,
            )
            column_default = await connection.fetchval(
                "SELECT column_default FROM information_schema.columns "
                "WHERE table_name = 'clients' "
                "AND column_name = 'whatsapp_opt_in'"
            )
        finally:
            await connection.close()
        assert values[str(legacy_id)] is False
        assert values[str(verified_id)] is True
        assert values[str(opted_out_id)] is False
        assert new_default is False
        assert "false" in str(column_default).lower()

    try:
        command.upgrade(config, "0052_billing_contract_fields")
        asyncio.run(seed())
        command.upgrade(config, "head")
        asyncio.run(assert_corrected())
        command.downgrade(config, "0052_billing_contract_fields")
        command.upgrade(config, "head")
        asyncio.run(assert_corrected())
    finally:
        asyncio.run(_drop_database(owner_url))


def test_restrict_system_role_privileges_migration(
    database_urls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_url = database_urls["owner"]
    role = "major_system_mig_test"
    monkeypatch.setenv("POSTGRES_SYSTEM_USER", role)
    asyncio.run(_create_database(owner_url))
    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )

    async def role_sql(sql: str) -> None:
        connection = await _connect(owner_url, database="postgres")
        try:
            await connection.execute(sql)
        finally:
            await connection.close()

    async def privileges() -> dict[str, bool]:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            row = await connection.fetchrow(
                """
                SELECT
                  has_table_privilege($1, 'public.tenants', 'SELECT') AS tenants_sel,
                  has_table_privilege($1, 'public.tenant_billing', 'UPDATE') AS billing_upd,
                  has_table_privilege($1, 'public.tenant_payments', 'INSERT') AS payments_ins,
                  has_table_privilege($1, 'public.audit_logs', 'INSERT') AS audit_ins,
                  has_table_privilege($1, 'public.audit_logs', 'UPDATE') AS audit_upd,
                  has_table_privilege($1, 'public.users', 'SELECT') AS users_sel,
                  has_table_privilege($1, 'public.clients', 'SELECT') AS clients_sel
                """,
                role,
            )
        finally:
            await connection.close()
        assert row is not None
        return {str(key): bool(value) for key, value in row.items()}

    try:
        asyncio.run(role_sql(f'DROP ROLE IF EXISTS "{role}"'))
        asyncio.run(role_sql(f'CREATE ROLE "{role}" LOGIN'))
        command.upgrade(config, "head")
        restricted = asyncio.run(privileges())
        assert restricted["tenants_sel"] is True
        # 0057 remove todo DML da role de sistema (somente SELECT nas 3
        # tabelas usadas pelas funções SECURITY DEFINER).
        assert restricted["billing_upd"] is False
        assert restricted["payments_ins"] is False
        assert restricted["audit_ins"] is False
        assert restricted["audit_upd"] is False
        assert restricted["users_sel"] is False
        assert restricted["clients_sel"] is False

        command.downgrade(config, "0055_tenant_scoped_composite_fks")
        broad = asyncio.run(privileges())
        assert broad["users_sel"] is True
        assert broad["clients_sel"] is True
        assert broad["audit_upd"] is True
    finally:
        asyncio.run(_drop_database(owner_url))
        asyncio.run(role_sql(f'DROP ROLE IF EXISTS "{role}"'))


def test_system_functions_migration_restricts_role_and_serves_console(
    database_urls,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    owner_url = database_urls["owner"]
    role = "major_system_mig_0057"
    function_names = [
        "system_list_tenants",
        "system_list_tenant_billing",
        "system_list_tenant_payments",
        "system_active_tenants_for_workers",
        "system_billing_due_tenant_ids",
    ]
    monkeypatch.setenv("POSTGRES_SYSTEM_USER", role)
    asyncio.run(_create_database(owner_url))
    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )

    async def role_sql(sql: str) -> None:
        connection = await _connect(owner_url, database="postgres")
        try:
            await connection.execute(sql)
        finally:
            await connection.close()

    suffix = uuid4().hex[:8]
    tenant_active = uuid4()
    tenant_past_due = uuid4()
    tenant_no_billing = uuid4()
    tenant_blocked = uuid4()
    tenant_inactive = uuid4()
    payment_a1 = uuid4()
    payment_a2 = uuid4()
    payment_b = uuid4()

    async def seed() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            for values in (
                (
                    tenant_active,
                    "Func Alpha",
                    f"func-alpha-{suffix}",
                    "MEI",
                    "SALON",
                    True,
                ),
                (
                    tenant_past_due,
                    "Func Beta",
                    f"func-beta-{suffix}",
                    "COMPLETE",
                    "AESTHETICS",
                    True,
                ),
                (
                    tenant_no_billing,
                    "Func Gamma",
                    f"func-gamma-{suffix}",
                    "COMPLETE",
                    "GENERAL",
                    True,
                ),
                (
                    tenant_blocked,
                    "Func Delta",
                    f"func-delta-{suffix}",
                    "COMPLETE",
                    "GENERAL",
                    True,
                ),
                (
                    tenant_inactive,
                    "Func Epsilon",
                    f"func-epsilon-{suffix}",
                    "COMPLETE",
                    "GENERAL",
                    False,
                ),
            ):
                await connection.execute(
                    "INSERT INTO tenants "
                    "(id, name, slug, tax_regime, business_profile, is_active) "
                    "VALUES ($1, $2, $3, $4::text::tax_regime, "
                    "$5::text::business_profile, $6)",
                    *values,
                )
            await connection.execute(
                "INSERT INTO tenant_billing "
                "(tenant_id, plan_name, monthly_price, due_day, grace_days, "
                "paid_until, closing_day, access_override_until, "
                "contract_started_on, contract_ends_on, status, "
                "blocked_at, blocked_reason) "
                "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, "
                "$11::text::tenant_billing_status, $12, $13)",
                tenant_active,
                "Plano Alpha",
                Decimal("199.90"),
                10,
                5,
                date(2030, 1, 10),
                15,
                date(2030, 1, 20),
                date(2025, 1, 1),
                date(2030, 12, 31),
                "ACTIVE",
                None,
                None,
            )
            await connection.execute(
                "INSERT INTO tenant_billing "
                "(tenant_id, plan_name, monthly_price, due_day, grace_days, "
                "paid_until, status) "
                "VALUES ($1, $2, $3, $4, $5, $6, "
                "$7::text::tenant_billing_status)",
                tenant_past_due,
                "Plano Beta",
                Decimal("0.00"),
                5,
                5,
                None,
                "PAST_DUE",
            )
            await connection.execute(
                "INSERT INTO tenant_billing "
                "(tenant_id, plan_name, monthly_price, due_day, grace_days, "
                "paid_until, status) "
                "VALUES ($1, $2, $3, $4, $5, $6, "
                "$7::text::tenant_billing_status)",
                tenant_blocked,
                "Plano Delta",
                Decimal("50.00"),
                5,
                5,
                date(2020, 1, 1),
                "BLOCKED",
            )
            await connection.execute(
                "INSERT INTO tenant_billing "
                "(tenant_id, plan_name, monthly_price, due_day, grace_days, "
                "paid_until, status) "
                "VALUES ($1, $2, $3, $4, $5, $6, "
                "$7::text::tenant_billing_status)",
                tenant_inactive,
                "Plano Epsilon",
                Decimal("80.00"),
                5,
                5,
                date(2030, 1, 1),
                "ACTIVE",
            )
            for values in (
                (
                    payment_a1,
                    tenant_active,
                    Decimal("199.90"),
                    date(2030, 1, 10),
                    "PIX",
                    "ref-alpha",
                    "mensalidade alpha",
                    date(2030, 1, 10),
                    date(2030, 2, 10),
                    datetime(2030, 1, 10, 10, 0, tzinfo=UTC),
                ),
                (
                    payment_a2,
                    tenant_active,
                    Decimal("100.00"),
                    date(2029, 12, 10),
                    "BOLETO",
                    "ref-alpha-old",
                    None,
                    date(2029, 12, 10),
                    date(2030, 1, 10),
                    datetime(2029, 12, 10, 10, 0, tzinfo=UTC),
                ),
                (
                    payment_b,
                    tenant_past_due,
                    Decimal("50.00"),
                    date(2030, 1, 5),
                    "CARD",
                    "ref-beta",
                    "mensalidade beta",
                    date(2030, 1, 5),
                    date(2030, 2, 5),
                    datetime(2030, 1, 5, 10, 0, tzinfo=UTC),
                ),
            ):
                await connection.execute(
                    "INSERT INTO tenant_payments "
                    "(id, tenant_id, amount, paid_at, method, reference, "
                    "notes, period_start, period_end, created_at) "
                    "VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
                    *values,
                )
        finally:
            await connection.close()

    async def role_and_privileges() -> tuple[dict[str, object], dict[str, bool]]:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            role_row = await connection.fetchrow(
                "SELECT rolcanlogin, rolpassword IS NULL AS password_null, "
                "rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, "
                "rolinherit FROM pg_authid WHERE rolname = $1",
                role,
            )
            assert role_row is not None
            privileges = await connection.fetchrow(
                """
                SELECT
                  has_table_privilege($1, 'public.tenants', 'SELECT')
                    AS tenants_sel,
                  has_table_privilege($1, 'public.tenants', 'UPDATE')
                    AS tenants_upd,
                  has_table_privilege($1, 'public.tenant_billing', 'SELECT')
                    AS billing_sel,
                  has_table_privilege($1, 'public.tenant_billing', 'INSERT')
                    AS billing_ins,
                  has_table_privilege($1, 'public.tenant_billing', 'UPDATE')
                    AS billing_upd,
                  has_table_privilege($1, 'public.tenant_billing', 'DELETE')
                    AS billing_del,
                  has_table_privilege($1, 'public.tenant_payments', 'SELECT')
                    AS payments_sel,
                  has_table_privilege($1, 'public.tenant_payments', 'INSERT')
                    AS payments_ins,
                  has_table_privilege($1, 'public.tenant_payments', 'UPDATE')
                    AS payments_upd,
                  has_table_privilege($1, 'public.tenant_payments', 'DELETE')
                    AS payments_del,
                  has_table_privilege($1, 'public.audit_logs', 'SELECT')
                    AS audit_sel,
                  has_table_privilege($1, 'public.audit_logs', 'INSERT')
                    AS audit_ins,
                  has_table_privilege($1, 'public.users', 'SELECT')
                    AS users_sel,
                  has_table_privilege($1, 'public.clients', 'SELECT')
                    AS clients_sel
                """,
                role,
            )
            assert privileges is not None
            return (
                dict(role_row),
                {str(key): bool(value) for key, value in privileges.items()},
            )
        finally:
            await connection.close()

    async def assert_after_upgrade() -> None:
        role_row, privileges = await role_and_privileges()
        assert role_row["rolcanlogin"] is False
        assert role_row["password_null"] is True
        assert role_row["rolsuper"] is False
        assert role_row["rolbypassrls"] is True
        assert role_row["rolcreatedb"] is False
        assert role_row["rolcreaterole"] is False
        assert role_row["rolinherit"] is False
        assert privileges["tenants_sel"] is True
        assert privileges["billing_sel"] is True
        assert privileges["payments_sel"] is True
        for key in (
            "tenants_upd",
            "billing_ins",
            "billing_upd",
            "billing_del",
            "payments_ins",
            "payments_upd",
            "payments_del",
            "audit_sel",
            "audit_ins",
            "users_sel",
            "clients_sel",
        ):
            assert privileges[key] is False, key

        owner_connection = await _connect(
            owner_url,
            database=MIGRATION_DB_NAME,
        )
        try:
            functions = await owner_connection.fetch(
                """
                SELECT p.proname, r.rolname AS owner, p.prosecdef,
                       p.proconfig
                FROM pg_proc AS p
                JOIN pg_roles AS r ON r.oid = p.proowner
                WHERE p.pronamespace = 'public'::regnamespace
                  AND p.proname = ANY($1::text[])
                """,
                function_names,
            )
            assert {str(row["proname"]) for row in functions} == set(
                function_names
            )
            for row in functions:
                assert row["owner"] == role
                assert row["prosecdef"] is True
                assert any(
                    "search_path=pg_catalog, public" in str(item)
                    for item in (row["proconfig"] or [])
                )
            public_exec = await owner_connection.fetch(
                """
                SELECT DISTINCT p.proname
                FROM pg_proc AS p,
                     aclexplode(
                       COALESCE(p.proacl, acldefault('f', p.proowner))
                     ) AS a
                WHERE p.pronamespace = 'public'::regnamespace
                  AND p.proname = ANY($1::text[])
                  AND a.grantee = 0
                  AND a.privilege_type = 'EXECUTE'
                """,
                function_names,
            )
            assert public_exec == []
            app_exec = await owner_connection.fetchrow(
                """
                SELECT
                  has_function_privilege(
                    'major_app', 'public.system_list_tenants()', 'EXECUTE'
                  ) AS list_tenants,
                  has_function_privilege(
                    'major_app', 'public.system_list_tenant_billing()',
                    'EXECUTE'
                  ) AS list_billing,
                  has_function_privilege(
                    'major_app', 'public.system_list_tenant_payments()',
                    'EXECUTE'
                  ) AS list_payments,
                  has_function_privilege(
                    'major_app',
                    'public.system_active_tenants_for_workers()',
                    'EXECUTE'
                  ) AS active_workers,
                  has_function_privilege(
                    'major_app',
                    'public.system_billing_due_tenant_ids()',
                    'EXECUTE'
                  ) AS billing_due
                """
            )
            assert app_exec is not None
            assert all(bool(value) for value in app_exec.values())
        finally:
            await owner_connection.close()

        app_connection = await _connect(
            database_urls["app"],
            database=MIGRATION_DB_NAME,
        )
        try:
            tenant_rows = await app_connection.fetch(
                "SELECT * FROM public.system_list_tenants()"
            )
            assert set(tenant_rows[0].keys()) == {
                "id",
                "name",
                "slug",
                "tax_regime",
                "business_profile",
                "is_active",
                "created_at",
            }
            assert [
                (row["name"], row["id"]) for row in tenant_rows
            ] == sorted((row["name"], row["id"]) for row in tenant_rows)
            tenants_by_id = {row["id"]: dict(row) for row in tenant_rows}
            active_tenant = tenants_by_id[tenant_active]
            assert active_tenant["name"] == "Func Alpha"
            assert active_tenant["slug"] == f"func-alpha-{suffix}"
            assert active_tenant["tax_regime"] == "MEI"
            assert active_tenant["business_profile"] == "SALON"
            assert active_tenant["is_active"] is True
            assert active_tenant["created_at"] is not None
            assert tenants_by_id[tenant_inactive]["is_active"] is False

            billing_rows = await app_connection.fetch(
                "SELECT * FROM public.system_list_tenant_billing()"
            )
            assert set(billing_rows[0].keys()) == {
                "tenant_id",
                "plan_name",
                "monthly_price",
                "due_day",
                "grace_days",
                "paid_until",
                "closing_day",
                "access_override_until",
                "contract_started_on",
                "contract_ends_on",
                "status",
                "blocked_at",
                "blocked_reason",
                "created_at",
                "updated_at",
            }
            assert [row["tenant_id"] for row in billing_rows] == sorted(
                row["tenant_id"] for row in billing_rows
            )
            billing_by_tenant = {
                row["tenant_id"]: dict(row) for row in billing_rows
            }
            active_billing = billing_by_tenant[tenant_active]
            assert active_billing["plan_name"] == "Plano Alpha"
            assert active_billing["monthly_price"] == Decimal("199.90")
            assert active_billing["due_day"] == 10
            assert active_billing["grace_days"] == 5
            assert active_billing["paid_until"] == date(2030, 1, 10)
            assert active_billing["closing_day"] == 15
            assert active_billing["access_override_until"] == date(
                2030,
                1,
                20,
            )
            assert active_billing["contract_started_on"] == date(2025, 1, 1)
            assert active_billing["contract_ends_on"] == date(2030, 12, 31)
            assert active_billing["status"] == "ACTIVE"
            assert active_billing["blocked_at"] is None
            assert active_billing["blocked_reason"] is None
            assert active_billing["created_at"] is not None
            assert active_billing["updated_at"] is not None

            payment_rows = await app_connection.fetch(
                "SELECT * FROM public.system_list_tenant_payments()"
            )
            assert set(payment_rows[0].keys()) == {
                "id",
                "tenant_id",
                "amount",
                "paid_at",
                "method",
                "reference",
                "notes",
                "period_start",
                "period_end",
                "created_at",
            }
            assert [
                (
                    row["tenant_id"],
                    row["paid_at"],
                    row["created_at"],
                    row["id"],
                )
                for row in payment_rows
            ] == sorted(
                (
                    row["tenant_id"],
                    row["paid_at"],
                    row["created_at"],
                    row["id"],
                )
                for row in payment_rows
            )
            payment_a = {
                row["id"]: dict(row) for row in payment_rows
            }[payment_a1]
            assert payment_a["tenant_id"] == tenant_active
            assert payment_a["amount"] == Decimal("199.90")
            assert payment_a["paid_at"] == date(2030, 1, 10)
            assert payment_a["method"] == "PIX"
            assert payment_a["reference"] == "ref-alpha"
            assert payment_a["notes"] == "mensalidade alpha"
            assert payment_a["period_start"] == date(2030, 1, 10)
            assert payment_a["period_end"] == date(2030, 2, 10)
            assert payment_a["created_at"] is not None

            worker_rows = await app_connection.fetch(
                "SELECT * FROM public.system_active_tenants_for_workers()"
            )
            assert set(worker_rows[0].keys()) == {"id", "slug"}
            assert [row["slug"] for row in worker_rows] == sorted(
                row["slug"] for row in worker_rows
            )
            assert {row["id"] for row in worker_rows} == {
                tenant_active,
                tenant_past_due,
                tenant_no_billing,
            }

            due_rows = await app_connection.fetch(
                "SELECT * FROM public.system_billing_due_tenant_ids()"
            )
            assert set(due_rows[0].keys()) == {"tenant_id"}
            due_ids = [row["tenant_id"] for row in due_rows]
            assert due_ids == sorted(due_ids)
            assert set(due_ids) == {tenant_active, tenant_inactive}
        finally:
            await app_connection.close()

        with pytest.raises(asyncpg.PostgresError):
            await asyncpg.connect(
                host=migration_url.host,
                port=migration_url.port,
                user=role,
                password="senha-legada",
                database=MIGRATION_DB_NAME,
            )

    async def assert_after_downgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            function_count = await connection.fetchval(
                """
                SELECT count(*) FROM pg_proc
                WHERE pronamespace = 'public'::regnamespace
                  AND proname = ANY($1::text[])
                """,
                function_names,
            )
        finally:
            await connection.close()
        assert function_count == 0
        _, privileges = await role_and_privileges()
        assert privileges["tenants_sel"] is True
        assert privileges["tenants_upd"] is True
        assert privileges["billing_ins"] is True
        assert privileges["billing_upd"] is True
        assert privileges["billing_del"] is True
        assert privileges["payments_ins"] is True
        assert privileges["audit_ins"] is True
        assert privileges["users_sel"] is False
        assert privileges["clients_sel"] is False

    try:
        asyncio.run(role_sql(f'DROP ROLE IF EXISTS "{role}"'))
        asyncio.run(role_sql(f'CREATE ROLE "{role}" LOGIN PASSWORD \'senha-legada\''))
        command.upgrade(config, "head")
        asyncio.run(seed())
        asyncio.run(assert_after_upgrade())
        command.downgrade(config, "0056_restrict_system_role")
        asyncio.run(assert_after_downgrade())
        command.upgrade(config, "head")
        asyncio.run(assert_after_upgrade())
    finally:
        asyncio.run(_drop_database(owner_url))
        asyncio.run(role_sql(f'DROP ROLE IF EXISTS "{role}"'))


def test_tenant_scoped_composite_fks_and_waba_function(database_urls) -> None:
    owner_url = database_urls["owner"]
    asyncio.run(_create_database(owner_url))
    migration_url = make_url(owner_url).set(database=MIGRATION_DB_NAME)
    config = Config(str(API_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(API_DIR / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        migration_url.render_as_string(hide_password=False),
    )
    tenant_a = uuid4()
    tenant_b = uuid4()
    client_b = uuid4()
    conversation_a = uuid4()

    async def seed_before_fix() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            for tenant_id, name in (
                (tenant_a, "Tenant FK A"),
                (tenant_b, "Tenant FK B"),
            ):
                await connection.execute(
                    "INSERT INTO tenants (id, name, slug) "
                    "VALUES ($1, $2, $3)",
                    tenant_id,
                    name,
                    f"fk-{tenant_id.hex[:8]}",
                )
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                client_b,
                tenant_b,
                "Cliente B",
                "11999990010",
            )
            # Vínculo cross-tenant em coluna nullable: deve ser limpo no upgrade.
            await connection.execute(
                "INSERT INTO ai_conversations (id, tenant_id, client_id, phone) "
                "VALUES ($1, $2, $3, $4)",
                conversation_a,
                tenant_a,
                client_b,
                "11999990011",
            )
        finally:
            await connection.close()

    async def assert_after_fix() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            indexes = {
                str(row["indexname"])
                for row in await connection.fetch(
                    "SELECT indexname FROM pg_indexes "
                    "WHERE schemaname = 'public' "
                    "AND indexname = ANY($1::text[])",
                    [
                        "uq_clients_tenant_id_id",
                        "uq_appointments_tenant_id_id",
                        "uq_financial_entries_tenant_id_id",
                        "uq_users_tenant_id_id",
                    ],
                )
            }
            constraints = {
                str(row["conname"])
                for row in await connection.fetch(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'public.lgpd_consents'::regclass"
                )
            }
            cleaned = await connection.fetchval(
                "SELECT client_id FROM ai_conversations WHERE id = $1",
                conversation_a,
            )
            cross_tenant_blocked = False
            try:
                await connection.execute(
                    "INSERT INTO lgpd_consents "
                    "(tenant_id, client_id, terms_version) "
                    "VALUES ($1, $2, $3)",
                    tenant_a,
                    client_b,
                    "v1",
                )
            except asyncpg.ForeignKeyViolationError:
                cross_tenant_blocked = True
            await connection.execute(
                "INSERT INTO lgpd_consents "
                "(id, tenant_id, client_id, terms_version) "
                "VALUES ($1, $2, $3, $4)",
                uuid4(),
                tenant_b,
                client_b,
                "v1",
            )
            delete_client_id = uuid4()
            conversation_b = uuid4()
            await connection.execute(
                "INSERT INTO clients (id, tenant_id, full_name, phone) "
                "VALUES ($1, $2, $3, $4)",
                delete_client_id,
                tenant_b,
                "Cliente Delete",
                f"119{uuid4().int % 10**8:08d}",
            )
            await connection.execute(
                "INSERT INTO ai_conversations (id, tenant_id, client_id, phone) "
                "VALUES ($1, $2, $3, $4)",
                conversation_b,
                tenant_b,
                delete_client_id,
                f"118{uuid4().int % 10**8:08d}",
            )
            # ON DELETE SET NULL deve anular apenas client_id, preservando tenant.
            await connection.execute(
                "DELETE FROM clients WHERE id = $1",
                delete_client_id,
            )
            after_delete = await connection.fetchrow(
                "SELECT tenant_id, client_id FROM ai_conversations WHERE id = $1",
                conversation_b,
            )
            waba_fn = await connection.fetchrow(
                "SELECT prosecdef FROM pg_proc "
                "WHERE proname = 'waba_has_other_connected_whatsapp_account'"
            )
            public_exec = await connection.fetchval(
                "SELECT EXISTS ("
                "  SELECT 1 FROM pg_proc p, "
                "  aclexplode(COALESCE(p.proacl, "
                "    acldefault('f', p.proowner))) a "
                "  WHERE p.proname = "
                "    'waba_has_other_connected_whatsapp_account' "
                "  AND a.grantee = 0 AND a.privilege_type = 'EXECUTE'"
                ")"
            )
            app_exec = await connection.fetchval(
                "SELECT has_function_privilege("
                "'major_app', "
                "'public.waba_has_other_connected_whatsapp_account(text, uuid)', "
                "'EXECUTE')"
            )
        finally:
            await connection.close()
        assert indexes == {
            "uq_clients_tenant_id_id",
            "uq_appointments_tenant_id_id",
            "uq_financial_entries_tenant_id_id",
            "uq_users_tenant_id_id",
        }
        assert "fk_lgpd_consents_tenant_client_id" in constraints
        assert "fk_lgpd_consents_client_id_clients" not in constraints
        assert cleaned is None
        assert cross_tenant_blocked is True
        assert after_delete is not None
        assert after_delete["tenant_id"] == tenant_b
        assert after_delete["client_id"] is None
        assert waba_fn is not None and waba_fn["prosecdef"] is True
        assert public_exec is False
        assert app_exec is True

    async def assert_after_downgrade() -> None:
        connection = await _connect(owner_url, database=MIGRATION_DB_NAME)
        try:
            constraints = {
                str(row["conname"])
                for row in await connection.fetch(
                    "SELECT conname FROM pg_constraint "
                    "WHERE conrelid = 'public.lgpd_consents'::regclass"
                )
            }
            unique_index = await connection.fetchval(
                "SELECT 1 FROM pg_indexes WHERE schemaname = 'public' "
                "AND indexname = 'uq_clients_tenant_id_id'"
            )
        finally:
            await connection.close()
        assert "fk_lgpd_consents_client_id_clients" in constraints
        assert "fk_lgpd_consents_tenant_client_id" not in constraints
        assert unique_index is None

    try:
        command.upgrade(config, "0054_whatsapp_shared_waba_lookup")
        asyncio.run(seed_before_fix())
        command.upgrade(config, "head")
        asyncio.run(assert_after_fix())
        command.downgrade(config, "0054_whatsapp_shared_waba_lookup")
        asyncio.run(assert_after_downgrade())
        command.upgrade(config, "head")
        asyncio.run(assert_after_fix())
    finally:
        asyncio.run(_drop_database(owner_url))
