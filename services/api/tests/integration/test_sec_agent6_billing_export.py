"""Regressões do Agente 6: XLSX/CSV do billing com caracteres de controle."""

import csv
import io
from uuid import uuid4

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import Tenant
from openpyxl import load_workbook

pytestmark = [pytest.mark.security, pytest.mark.integration]

SYSTEM_LOGIN = "/api/v1/system/login"
EXPORT = "/api/v1/system/billing/export"
_ILLEGAL = set(range(0x00, 0x08)) | {0x0B, 0x0C} | set(range(0x0E, 0x20))


def _system(token: str) -> dict[str, str]:
    return {"X-System-Token": token}


async def test_billing_export_sanitizes_control_chars_and_formulas(
    auth_client,
    database_urls,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    monkeypatch.setattr(
        settings,
        "migration_database_url",
        database_urls["owner"],
    )
    login = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "master-test-123"},
    )
    assert login.status_code == 200, login.text
    headers = _system(str(login.json()["token"]))

    suffix = uuid4().hex[:8]
    malicious_name = f"\x01=SUM(1,1) Clínica {suffix}"
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add(
                Tenant(
                    id=uuid4(),
                    name=malicious_name,
                    slug=f"ctrl-{suffix}",
                    is_active=True,
                )
            )
            await session.commit()
    finally:
        await engine.dispose()

    query = f"from=2018-01-01&to=2018-01-31&q={suffix}"
    xlsx = await auth_client.get(
        f"{EXPORT}?{query}&format=xlsx",
        headers=headers,
    )
    assert xlsx.status_code == 200, xlsx.text
    workbook = load_workbook(io.BytesIO(xlsx.content))
    expected_name = f"'=SUM(1,1) Clínica {suffix}"
    clinics_sheet = workbook["Clínicas"]
    clinic_names = [
        row[0].value for row in clinics_sheet.iter_rows(min_row=2)
    ]
    assert expected_name in clinic_names
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    assert cell.data_type != "f"
                    assert not cell.value.lstrip().startswith(
                        ("=", "+", "-", "@")
                    )
                    assert not any(
                        ord(char) in _ILLEGAL for char in cell.value
                    )

    csv_response = await auth_client.get(
        f"{EXPORT}?{query}&format=csv",
        headers=headers,
    )
    assert csv_response.status_code == 200, csv_response.text
    text = csv_response.content.decode("utf-8-sig")
    assert expected_name in text
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert any(expected_name in row for row in rows)
    for row in rows:
        for cell in row:
            assert not cell.lstrip().startswith(("=", "+", "-", "@"))
            assert not any(ord(char) in _ILLEGAL for char in cell)
