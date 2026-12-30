"""Regressões do sanitizador de PII (Agente 1 — infra/scripts/sanitize-db.py)."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

pytestmark = pytest.mark.security

REPO_ROOT = Path(__file__).resolve().parents[3]
SANITIZE_PATH = REPO_ROOT / "infra" / "scripts" / "sanitize-db.py"


def _load_sanitize() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sanitize_db", SANITIZE_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Tx:
    async def __aenter__(self) -> _Tx:
        return self

    async def __aexit__(self, *args: object) -> bool:
        return False


class _FakeConn:
    def __init__(
        self,
        module: ModuleType,
        *,
        role: tuple[bool, bool] = (False, True),
        affected: int = 2,
        failing_sql_substring: str | None = None,
        leaked_names: int = 0,
    ) -> None:
        self.module = module
        self.role = role
        self.affected = affected
        self.failing_sql_substring = failing_sql_substring
        self.leaked_names = leaked_names
        self.ops_done = 0
        self.total_ops = len(module._OPERATIONS)

    def transaction(self) -> _Tx:
        return _Tx()

    async def fetchrow(self, sql: str) -> dict[str, bool]:
        assert "pg_roles" in sql
        return {"rolsuper": self.role[0], "rolbypassrls": self.role[1]}

    async def fetchval(self, sql: str, *params: object) -> int:
        if self.ops_done < self.total_ops:
            return 2
        if sql == self.module._ORIGINAL_NAME_LEAK_SQL:
            return self.leaked_names
        if self.failing_sql_substring and self.failing_sql_substring in sql:
            return 1
        return 0

    async def execute(self, sql: str, *params: object) -> str:
        if sql == self.module._CAPTURE_ORIGINAL_CLIENT_NAMES_SQL:
            return "CREATE TABLE"
        self.ops_done += 1
        command = "DELETE" if sql.lstrip().upper().startswith("DELETE") else "UPDATE"
        return f"{command} {self.affected}"


def test_sanitizer_requires_migration_url_and_rejects_database_url_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_sanitize()
    monkeypatch.delenv("MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://major_app:x@db/major")
    with pytest.raises(SystemExit) as exc:
        module._dsn()
    assert exc.value.code == 2

    monkeypatch.setenv(
        "MIGRATION_DATABASE_URL",
        "postgresql+asyncpg://major:x@db/major",
    )
    assert module._dsn() == "postgresql://major:x@db/major"


def test_sanitizer_covers_fiscal_payload_and_free_text_columns() -> None:
    module = _load_sanitize()
    sql_by_table = {op.table: op.sql for op in module._OPERATIONS}
    assert "fiscal_invoices" in sql_by_table
    assert '{"redacted": true}' in sql_by_table["fiscal_invoices"]
    assert "notes = NULL" in sql_by_table["cash_register_sessions"]
    assert "closing_notes = NULL" in sql_by_table["cash_register_sessions"]
    assert "error = NULL" in sql_by_table["automation_runs"]
    assert "notes = NULL" in sql_by_table["tenant_payments"]
    assert "note = NULL" in sql_by_table["tithe_deliveries"]
    assert "note = NULL" in sql_by_table["client_credit_usages"]
    assert "supplier_name = NULL" in sql_by_table["stock_movements"]
    assert "supplier_tax_id = NULL" in sql_by_table["stock_movements"]
    assert "reason = NULL" in sql_by_table["stock_movements"]
    assert "blocked_reason = NULL" in sql_by_table["tenant_billing"]
    assert any("_ORIGINAL_NAME_LEAK_SQL" in name for name in vars(module))


def test_sanitizer_aborts_when_role_does_not_bypass_rls() -> None:
    module = _load_sanitize()
    conn = _FakeConn(module, role=(False, False))
    with pytest.raises(module.SanitizationError, match="RLS"):
        asyncio.run(module.sanitize(conn))


def test_sanitizer_aborts_on_partial_row_count() -> None:
    module = _load_sanitize()
    conn = _FakeConn(module, affected=0)
    with pytest.raises(module.SanitizationError, match="esperado afetar 2"):
        asyncio.run(module.sanitize(conn))


def test_sanitizer_aborts_when_verification_finds_residual_pii() -> None:
    module = _load_sanitize()
    conn = _FakeConn(module, failing_sql_substring="fiscal_invoices")
    with pytest.raises(module.SanitizationError, match="verificação falhou"):
        asyncio.run(module.sanitize(conn))


def test_sanitizer_aborts_when_original_client_name_remains() -> None:
    module = _load_sanitize()
    conn = _FakeConn(module, leaked_names=1)
    with pytest.raises(module.SanitizationError, match="nome"):
        asyncio.run(module.sanitize(conn))


def test_sanitizer_happy_path_completes_all_operations() -> None:
    module = _load_sanitize()
    conn = _FakeConn(module)
    asyncio.run(module.sanitize(conn))
    assert conn.ops_done == len(module._OPERATIONS)
