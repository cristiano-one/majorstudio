"""Sanitização de CSV/XLSX contra injeção de fórmula e caracteres ilegais."""

from io import BytesIO

import pytest
from app.api.schemas.tenants import TenantCreateRequest
from app.modules.billing.dashboard_export import (
    _write_text,
    sanitize_formula_text,
)
from app.modules.finance.csv_safety import sanitize_spreadsheet_text
from app.modules.finance.service import _csv_safe as finance_csv_safe
from app.modules.payroll.service import _csv_safe as payroll_csv_safe
from openpyxl import Workbook, load_workbook
from pydantic import ValidationError

pytestmark = [pytest.mark.security]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("=SUM(A1)", "'=SUM(A1)"),
        ("+1+1", "'+1+1"),
        ("-2+3", "'-2+3"),
        ("@cmd", "'@cmd"),
        ("  =SUM(A1)", "'  =SUM(A1)"),
        ("\t=cmd", "'\t=cmd"),
        ("\r=cmd", "'\r=cmd"),
        ("\n=cmd", "'\n=cmd"),
        ("\x01=cmd", "'=cmd"),
        ("\x0b@cmd", "'@cmd"),
        ("\x1f=cmd", "'=cmd"),
        ("\x01Clínica", "Clínica"),
        ("\x7f=cmd", "'=cmd"),
        ("\x85=cmd", "'=cmd"),
        ("normal", "normal"),
        ("", ""),
        (None, ""),
        ("texto\x00\x08\x0b\x0c\x0e\x1f fim", "texto fim"),
    ],
)
def test_sanitize_spreadsheet_text_handles_formula_and_controls(
    raw: str | None,
    expected: str,
) -> None:
    assert sanitize_spreadsheet_text(raw) == expected
    assert sanitize_formula_text(raw) == expected
    assert finance_csv_safe(raw or "") == expected
    assert payroll_csv_safe(raw or "") == expected


def test_write_text_stores_literal_string_without_illegal_characters() -> None:
    workbook = Workbook()
    sheet = workbook.active
    _write_text(sheet, 1, 1, "\x01=SUM(1,2) Clínica")
    cell = sheet.cell(row=1, column=1)
    assert cell.value == "'=SUM(1,2) Clínica"
    assert cell.data_type == "s"

    stream = BytesIO()
    workbook.save(stream)
    loaded = load_workbook(BytesIO(stream.getvalue()))
    loaded_cell = loaded.active.cell(row=1, column=1)
    assert loaded_cell.value == "'=SUM(1,2) Clínica"
    assert loaded_cell.data_type == "s"


def test_tenant_create_rejects_control_characters_in_name() -> None:
    with pytest.raises(ValidationError, match="controle"):
        TenantCreateRequest(
            name="Clínica\x01Maliciosa",
            slug="clinica-maliciosa",
            tax_regime="COMPLETE",
            owner_full_name="Owner Teste",
            owner_email="owner@example.com",
            owner_password="senha-forte-123",
        )

    valid = TenantCreateRequest(
        name="  Clínica Válida  ",
        slug="clinica-valida",
        tax_regime="COMPLETE",
        owner_full_name="  Owner Válido  ",
        owner_email="owner@example.com",
        owner_password="senha-forte-123",
    )
    assert valid.name == "Clínica Válida"
    assert valid.owner_full_name == "Owner Válido"
