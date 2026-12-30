"""Dashboard de gestão do provedor: métricas, filtros, exportação e contrato."""

import csv
import io
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import (
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
)
from openpyxl import load_workbook

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

SYSTEM_LOGIN = "/api/v1/system/login"
DASHBOARD = "/api/v1/system/billing/dashboard"
EXPORT = "/api/v1/system/billing/export"
TENANTS = "/api/v1/system/tenants"


def _system(token: str) -> dict[str, str]:
    return {"X-System-Token": token}


def _mutation(
    token: str,
    action: str,
    tenant_id: UUID,
) -> dict[str, str]:
    return {
        **_system(token),
        **system_step_up_header(action, tenant_id),
    }


async def _configure_system(
    auth_client,
    database_urls,
    monkeypatch,
) -> str:
    _ = database_urls
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    response = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "master-test-123"},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _today() -> date:
    return datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()


def _month_start_shift(reference: date, months: int) -> date:
    total = reference.year * 12 + (reference.month - 1) + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


def _status_map(data: dict) -> dict[str, int]:
    return {
        item["status"]: item["count"]
        for item in data["status_distribution"]
    }


async def _seed_dashboard_dataset(
    database_urls,
    *,
    suffix: str,
) -> dict[str, UUID]:
    today = _today()
    ids = {
        "active": uuid4(),
        "past_due": uuid4(),
        "blocked": uuid4(),
        "canceled": uuid4(),
        "no_row": uuid4(),
        "unconfigured_row": uuid4(),
    }
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add_all(
                [
                    Tenant(
                        id=ids["active"],
                        name=f"Dashboard Ativa {suffix}",
                        slug=f"dash-ativa-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["past_due"],
                        name=f"Dashboard Atraso {suffix}",
                        slug=f"dash-atraso-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["blocked"],
                        name=f"Dashboard Bloqueada {suffix}",
                        slug=f"dash-bloqueada-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["canceled"],
                        name=f"Dashboard Cancelada {suffix}",
                        slug=f"dash-cancelada-{suffix}",
                        is_active=False,
                    ),
                    Tenant(
                        id=ids["no_row"],
                        name=f"Dashboard Sem Cobranca {suffix}",
                        slug=f"dash-sem-cobranca-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["unconfigured_row"],
                        name=f"Dashboard Sem Config {suffix}",
                        slug=f"dash-sem-config-{suffix}",
                        is_active=True,
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    TenantBilling(
                        tenant_id=ids["active"],
                        plan_name=f"Plano Ativa {suffix}",
                        monthly_price=Decimal("100.00"),
                        due_day=5,
                        closing_day=10,
                        grace_days=5,
                        paid_until=today + timedelta(days=10),
                        contract_started_on=today - timedelta(days=100),
                        contract_ends_on=today + timedelta(days=20),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["past_due"],
                        plan_name=f"Plano Atraso {suffix}",
                        monthly_price=Decimal("200.00"),
                        due_day=10,
                        closing_day=None,
                        grace_days=5,
                        paid_until=today - timedelta(days=2),
                        contract_started_on=today - timedelta(days=50),
                        contract_ends_on=today + timedelta(days=31),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["blocked"],
                        plan_name=f"Plano Bloqueado {suffix}",
                        monthly_price=Decimal("300.00"),
                        due_day=15,
                        closing_day=20,
                        grace_days=0,
                        paid_until=today - timedelta(days=10),
                        contract_started_on=today - timedelta(days=40),
                        contract_ends_on=today + timedelta(days=30),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["canceled"],
                        plan_name=f"Plano Cancelado {suffix}",
                        monthly_price=Decimal("400.00"),
                        due_day=1,
                        closing_day=2,
                        grace_days=3,
                        paid_until=today - timedelta(days=20),
                        contract_started_on=today - timedelta(days=200),
                        contract_ends_on=today + timedelta(days=5),
                        status=TenantBillingStatus.CANCELED,
                        blocked_at=datetime.now(UTC),
                        blocked_reason="Encerramento",
                    ),
                    TenantBilling(
                        tenant_id=ids["unconfigured_row"],
                        plan_name="",
                        monthly_price=Decimal("0.00"),
                        due_day=5,
                        closing_day=None,
                        grace_days=5,
                        paid_until=None,
                        contract_started_on=None,
                        contract_ends_on=None,
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["active"],
                        amount=Decimal("100.00"),
                        paid_at=date(2017, 3, 10),
                        method="PIX",
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["active"],
                        amount=Decimal("120.00"),
                        paid_at=date(2017, 4, 10),
                        method="PIX",
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["active"],
                        amount=Decimal("50.00"),
                        paid_at=today - timedelta(days=5),
                        method="CARD",
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["past_due"],
                        amount=Decimal("150.00"),
                        paid_at=date(2017, 3, 15),
                        method="BOLETO",
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["past_due"],
                        amount=Decimal("50.00"),
                        paid_at=date(2017, 3, 25),
                        method="BOLETO",
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["blocked"],
                        amount=Decimal("300.00"),
                        paid_at=date(2017, 4, 5),
                        method="TRANSFER",
                    ),
                ]
            )
            await session.commit()
    finally:
        await engine.dispose()
    return ids


async def test_dashboard_auth_default_period_and_query_validation(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _ = tenant_users
    assert (await auth_client.get(DASHBOARD)).status_code == 401
    assert (await auth_client.get(EXPORT)).status_code == 401
    assert (await auth_client.get(f"{EXPORT}?format=csv")).status_code == 401

    token = await _configure_system(auth_client, database_urls, monkeypatch)
    headers = _system(token)
    today = _today()

    response = await auth_client.get(DASHBOARD, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["period_to"] == today.isoformat()
    assert data["today"] == today.isoformat()
    expected_from = _month_start_shift(today, -11)
    assert data["period_from"] == expected_from.isoformat()
    assert data["summary"]["total_tenants"] >= 1
    assert [item["status"] for item in data["status_distribution"]] == [
        "ACTIVE",
        "PAST_DUE",
        "BLOCKED",
        "CANCELED",
        "UNCONFIGURED",
    ]
    assert len(data["monthly_series"]) == 12
    assert data["monthly_series"][0]["month"] == (
        f"{expected_from.year:04d}-{expected_from.month:02d}"
    )
    assert data["monthly_series"][-1]["month"] == (
        f"{today.year:04d}-{today.month:02d}"
    )
    assert data["generated_at"]

    custom = await auth_client.get(
        f"{DASHBOARD}?from=2024-01-15&to=2024-03-10",
        headers=headers,
    )
    assert custom.status_code == 200, custom.text
    assert custom.json()["period_from"] == "2024-01-15"
    assert custom.json()["period_to"] == "2024-03-10"
    assert [item["month"] for item in custom.json()["monthly_series"]] == [
        "2024-01",
        "2024-02",
        "2024-03",
    ]

    assert (
        await auth_client.get(
            f"{DASHBOARD}?from=2026-02-02&to=2026-02-01",
            headers=headers,
        )
    ).status_code == 422
    assert (
        await auth_client.get(
            f"{EXPORT}?from=2026-02-02&to=2026-02-01&format=csv",
            headers=headers,
        )
    ).status_code == 422
    assert (
        await auth_client.get(f"{DASHBOARD}?status=INVALID", headers=headers)
    ).status_code == 422
    assert (
        await auth_client.get(f"{EXPORT}?format=pdf", headers=headers)
    ).status_code == 422


async def test_dashboard_metrics_filters_and_details(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _ = tenant_users
    token = await _configure_system(auth_client, database_urls, monkeypatch)
    headers = _system(token)
    today = _today()
    suffix = uuid4().hex[:8]
    period = "from=2017-02-01&to=2017-04-30"

    baseline = (
        await auth_client.get(f"{DASHBOARD}?{period}", headers=headers)
    )
    assert baseline.status_code == 200, baseline.text
    base_data = baseline.json()
    assert base_data["summary"]["payments_count_in_period"] == 0
    assert base_data["top_clinics"] == []

    ids = await _seed_dashboard_dataset(database_urls, suffix=suffix)

    response = await auth_client.get(f"{DASHBOARD}?{period}", headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["period_from"] == "2017-02-01"
    assert data["period_to"] == "2017-04-30"

    base_summary = base_data["summary"]
    summary = data["summary"]
    assert summary["total_tenants"] == base_summary["total_tenants"] + 6
    assert summary["configured_tenants"] == base_summary["configured_tenants"] + 4
    assert (
        summary["unconfigured_tenants"]
        == base_summary["unconfigured_tenants"] + 2
    )
    assert summary["active_tenants"] == base_summary["active_tenants"] + 1
    assert summary["past_due_tenants"] == base_summary["past_due_tenants"] + 1
    assert summary["blocked_tenants"] == base_summary["blocked_tenants"] + 1
    assert summary["canceled_tenants"] == base_summary["canceled_tenants"] + 1
    assert summary["paying_tenants_in_period"] == 3
    assert summary["payments_count_in_period"] == 5
    assert summary["total_paid_in_period"] == "720.00"
    assert summary["average_ticket_in_period"] == "240.00"
    assert Decimal(summary["mrr"]) == Decimal(base_summary["mrr"]) + Decimal(
        "300.00"
    )
    assert Decimal(summary["overdue_amount"]) == Decimal(
        base_summary["overdue_amount"]
    ) + Decimal("500.00")
    assert (
        summary["contracts_ending_soon"]
        == base_summary["contracts_ending_soon"] + 2
    )

    base_status = _status_map(base_data)
    current_status = _status_map(data)
    deltas = {
        "ACTIVE": 1,
        "PAST_DUE": 1,
        "BLOCKED": 1,
        "CANCELED": 1,
        "UNCONFIGURED": 2,
    }
    assert [item["status"] for item in data["status_distribution"]] == [
        "ACTIVE",
        "PAST_DUE",
        "BLOCKED",
        "CANCELED",
        "UNCONFIGURED",
    ]
    for status_name, delta in deltas.items():
        assert current_status[status_name] == base_status[status_name] + delta

    assert data["monthly_series"] == [
        {
            "month": "2017-02",
            "paid_amount": "0.00",
            "payments_count": 0,
            "paying_tenants": 0,
        },
        {
            "month": "2017-03",
            "paid_amount": "300.00",
            "payments_count": 3,
            "paying_tenants": 2,
        },
        {
            "month": "2017-04",
            "paid_amount": "420.00",
            "payments_count": 2,
            "paying_tenants": 2,
        },
    ]
    assert data["payment_methods"] == [
        {"method": "TRANSFER", "amount": "300.00", "count": 1},
        {"method": "PIX", "amount": "220.00", "count": 2},
        {"method": "BOLETO", "amount": "200.00", "count": 2},
    ]
    assert [item["tenant_id"] for item in data["top_clinics"]] == [
        str(ids["blocked"]),
        str(ids["active"]),
        str(ids["past_due"]),
    ]
    assert data["top_clinics"][0] == {
        "tenant_id": str(ids["blocked"]),
        "name": f"Dashboard Bloqueada {suffix}",
        "slug": f"dash-bloqueada-{suffix}",
        "paid_amount": "300.00",
        "payments_count": 1,
    }

    rows = {row["tenant_id"]: row for row in data["clinics"]}
    active = rows[str(ids["active"])]
    assert active["status"] == "ACTIVE"
    assert active["stored_status"] == "ACTIVE"
    assert active["is_active"] is True
    assert active["plan_name"] == f"Plano Ativa {suffix}"
    assert active["monthly_price"] == "100.00"
    assert active["due_day"] == 5
    assert active["closing_day"] == 10
    assert active["grace_days"] == 5
    assert active["paid_until"] == (today + timedelta(days=10)).isoformat()
    assert active["contract_started_on"] == (
        today - timedelta(days=100)
    ).isoformat()
    assert active["contract_ends_on"] == (today + timedelta(days=20)).isoformat()
    assert active["last_payment_at"] == (
        today - timedelta(days=5)
    ).isoformat()
    assert active["last_payment_amount"] == "50.00"
    assert active["paid_in_period"] is True
    assert active["paid_amount_in_period"] == "220.00"
    assert active["payments_count_in_period"] == 2
    assert active["overdue_days"] == 0
    assert active["contract_ends_soon"] is True

    past_due = rows[str(ids["past_due"])]
    assert past_due["status"] == "PAST_DUE"
    assert past_due["stored_status"] == "ACTIVE"
    assert past_due["closing_day"] is None
    assert past_due["last_payment_at"] == "2017-03-25"
    assert past_due["last_payment_amount"] == "50.00"
    assert past_due["paid_in_period"] is True
    assert past_due["paid_amount_in_period"] == "200.00"
    assert past_due["payments_count_in_period"] == 2
    assert past_due["overdue_days"] == 2
    assert past_due["contract_ends_soon"] is False

    blocked = rows[str(ids["blocked"])]
    assert blocked["status"] == "BLOCKED"
    assert blocked["stored_status"] == "ACTIVE"
    assert blocked["paid_amount_in_period"] == "300.00"
    assert blocked["payments_count_in_period"] == 1
    assert blocked["overdue_days"] == 10
    assert blocked["contract_ends_soon"] is True

    canceled = rows[str(ids["canceled"])]
    assert canceled["status"] == "CANCELED"
    assert canceled["stored_status"] == "CANCELED"
    assert canceled["is_active"] is False
    assert canceled["blocked_reason"] == "Encerramento"
    assert canceled["blocked_at"] is not None
    assert canceled["paid_in_period"] is False
    assert canceled["paid_amount_in_period"] == "0.00"
    assert canceled["payments_count_in_period"] == 0
    assert canceled["last_payment_at"] is None
    assert canceled["last_payment_amount"] is None
    assert canceled["overdue_days"] == 20
    assert canceled["contract_ends_soon"] is True

    no_row = rows[str(ids["no_row"])]
    assert no_row["status"] == "UNCONFIGURED"
    assert no_row["stored_status"] == "ACTIVE"
    assert no_row["plan_name"] == ""
    assert no_row["monthly_price"] == "0.00"
    assert no_row["due_day"] == 5
    assert no_row["closing_day"] is None
    assert no_row["grace_days"] == 5
    assert no_row["paid_until"] is None
    assert no_row["access_override_until"] is None
    assert no_row["contract_started_on"] is None
    assert no_row["contract_ends_on"] is None
    assert no_row["blocked_at"] is None
    assert no_row["blocked_reason"] is None
    assert no_row["last_payment_at"] is None
    assert no_row["last_payment_amount"] is None
    assert no_row["paid_in_period"] is False
    assert no_row["paid_amount_in_period"] == "0.00"
    assert no_row["payments_count_in_period"] == 0
    assert no_row["overdue_days"] == 0
    assert no_row["contract_ends_soon"] is False

    unconfigured = rows[str(ids["unconfigured_row"])]
    assert unconfigured["status"] == "UNCONFIGURED"
    assert unconfigured["stored_status"] == "ACTIVE"

    ours_order = [
        row["name"]
        for row in data["clinics"]
        if row["tenant_id"] in {str(value) for value in ids.values()}
    ]
    assert ours_order == sorted(ours_order, key=str.casefold)

    filtered_status = await auth_client.get(
        f"{DASHBOARD}?{period}&status=CANCELED",
        headers=headers,
    )
    assert filtered_status.status_code == 200, filtered_status.text
    status_data = filtered_status.json()
    assert all(
        row["status"] == "CANCELED" for row in status_data["clinics"]
    )
    assert str(ids["canceled"]) in {
        row["tenant_id"] for row in status_data["clinics"]
    }
    assert str(ids["active"]) not in {
        row["tenant_id"] for row in status_data["clinics"]
    }
    assert status_data["summary"] == data["summary"]
    assert status_data["status_distribution"] == data["status_distribution"]
    assert status_data["monthly_series"] == data["monthly_series"]
    assert status_data["payment_methods"] == data["payment_methods"]
    assert status_data["top_clinics"] == data["top_clinics"]

    filtered_slug = await auth_client.get(
        f"{DASHBOARD}?{period}&q=DASH-ATIVA-{suffix.upper()}",
        headers=headers,
    )
    assert filtered_slug.status_code == 200, filtered_slug.text
    assert [row["tenant_id"] for row in filtered_slug.json()["clinics"]] == [
        str(ids["active"])
    ]

    filtered_plan = await auth_client.get(
        f"{DASHBOARD}?{period}&q=Plano%20Atraso%20{suffix}",
        headers=headers,
    )
    assert filtered_plan.status_code == 200, filtered_plan.text
    assert [row["tenant_id"] for row in filtered_plan.json()["clinics"]] == [
        str(ids["past_due"])
    ]

    filtered_contract = await auth_client.get(
        f"{DASHBOARD}?{period}&contract_ends_before="
        f"{(today + timedelta(days=20)).isoformat()}",
        headers=headers,
    )
    assert filtered_contract.status_code == 200, filtered_contract.text
    contract_ids = {
        row["tenant_id"] for row in filtered_contract.json()["clinics"]
    }
    assert str(ids["active"]) in contract_ids
    assert str(ids["canceled"]) in contract_ids
    assert str(ids["past_due"]) not in contract_ids
    assert str(ids["blocked"]) not in contract_ids


def _sheet_rows(sheet) -> tuple[list[str], dict[str, list]]:
    headers = [str(cell.value) for cell in sheet[1]]
    rows: dict[str, list] = {header: [] for header in headers}
    for row in sheet.iter_rows(min_row=2):
        if all(cell.value in (None, "") for cell in row):
            continue
        for index, header in enumerate(headers):
            rows[header].append(row[index].value)
    return headers, rows


async def _seed_export_dataset(
    database_urls,
    *,
    suffix: str,
    other_suffix: str,
) -> dict[str, UUID]:
    today = _today()
    ids = {
        "good": uuid4(),
        "formula": uuid4(),
        "other": uuid4(),
    }
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add_all(
                [
                    Tenant(
                        id=ids["good"],
                        name=f"Export Boa {suffix}",
                        slug=f"export-boa-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["formula"],
                        name=f"  =SUM(A1) {suffix}",
                        slug=f"export-formula-{suffix}",
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["other"],
                        name=f"Outra Export {other_suffix}",
                        slug=f"outra-export-{other_suffix}",
                        is_active=True,
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    TenantBilling(
                        tenant_id=ids["good"],
                        plan_name=f"Plano Export {suffix}",
                        monthly_price=Decimal("123.45"),
                        due_day=5,
                        closing_day=15,
                        grace_days=5,
                        paid_until=today + timedelta(days=10),
                        contract_started_on=today - timedelta(days=10),
                        contract_ends_on=today + timedelta(days=40),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["formula"],
                        plan_name=f"@cmd {suffix}",
                        monthly_price=Decimal("50.00"),
                        due_day=10,
                        closing_day=None,
                        grace_days=0,
                        paid_until=today + timedelta(days=10),
                        contract_started_on=None,
                        contract_ends_on=None,
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["other"],
                        plan_name=f"Plano Outro {other_suffix}",
                        monthly_price=Decimal("999.99"),
                        due_day=20,
                        grace_days=5,
                        paid_until=today + timedelta(days=10),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["good"],
                        amount=Decimal("123.45"),
                        paid_at=date(2018, 1, 15),
                        method="PIX",
                        reference=f"ref-ok-{suffix}",
                        notes="observacao normal",
                        period_start=date(2018, 1, 1),
                        period_end=date(2018, 1, 31),
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["formula"],
                        amount=Decimal("50.00"),
                        paid_at=date(2018, 1, 20),
                        method="CASH",
                        reference=f"+1+1 {suffix}",
                        notes="-2+3",
                        period_start=date(2018, 1, 1),
                        period_end=date(2018, 1, 31),
                    ),
                    TenantPayment(
                        id=uuid4(),
                        tenant_id=ids["other"],
                        amount=Decimal("999.99"),
                        paid_at=date(2018, 1, 18),
                        method="PIX",
                        reference=f"ref-other-{other_suffix}",
                    ),
                ]
            )
            await session.commit()
    finally:
        await engine.dispose()
    return ids


async def test_dashboard_export_xlsx_and_csv(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _ = tenant_users
    token = await _configure_system(auth_client, database_urls, monkeypatch)
    headers = _system(token)
    suffix = uuid4().hex[:8]
    other_suffix = uuid4().hex[:8]
    await _seed_export_dataset(
        database_urls,
        suffix=suffix,
        other_suffix=other_suffix,
    )

    query = (
        f"from=2018-01-01&to=2018-01-31&q={suffix}"
    )
    xlsx = await auth_client.get(f"{EXPORT}?{query}&format=xlsx", headers=headers)
    assert xlsx.status_code == 200, xlsx.text
    assert xlsx.headers["content-type"] == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    assert xlsx.headers["content-disposition"] == (
        'attachment; filename="major-clinicas-2018-01-01-2018-01-31.xlsx"'
    )

    workbook = load_workbook(io.BytesIO(xlsx.content))
    assert workbook.sheetnames == ["Resumo", "Clínicas", "Pagamentos"]
    for sheet_name in workbook.sheetnames:
        sheet = workbook[sheet_name]
        assert sheet.freeze_panes == "A2"
        assert sheet["A1"].font.bold is True

    clinics_sheet = workbook["Clínicas"]
    clinic_headers, clinic_rows = _sheet_rows(clinics_sheet)
    assert "Clínica" in clinic_headers
    assert "Motivo do bloqueio" in clinic_headers
    assert len(clinic_rows["Clínica"]) == 2
    assert set(clinic_rows["Clínica"]) == {
        f"Export Boa {suffix}",
        f"'  =SUM(A1) {suffix}",
    }
    assert set(clinic_rows["Plano"]) == {
        f"Plano Export {suffix}",
        f"'@cmd {suffix}",
    }
    good_index = clinic_rows["Clínica"].index(f"Export Boa {suffix}")
    formula_index = clinic_rows["Clínica"].index(f"'  =SUM(A1) {suffix}")
    assert clinic_rows["Valor mensal"][good_index] == "123.45"
    assert isinstance(clinic_rows["Valor mensal"][good_index], str)
    assert clinic_rows["Valor mensal"][formula_index] == "50.00"
    assert clinic_rows["Pago no período"][good_index] == "Sim"
    assert clinic_rows["Dia de fechamento"][good_index] == 15
    assert clinic_rows["Dia de fechamento"][formula_index] in (None, "")
    date_cell = clinics_sheet.cell(
        row=good_index + 2,
        column=clinic_headers.index("Pago até") + 1,
    )
    assert isinstance(date_cell.value, datetime)
    assert date_cell.number_format == "DD/MM/YYYY"
    contract_cell = clinics_sheet.cell(
        row=good_index + 2,
        column=clinic_headers.index("Contrato início") + 1,
    )
    assert isinstance(contract_cell.value, datetime)
    assert contract_cell.number_format == "DD/MM/YYYY"

    payments_sheet = workbook["Pagamentos"]
    payment_headers, payment_rows = _sheet_rows(payments_sheet)
    assert "CNPJ" not in payment_headers
    assert len(payment_rows["Clínica"]) == 2
    assert set(payment_rows["Clínica"]) == {
        f"Export Boa {suffix}",
        f"'  =SUM(A1) {suffix}",
    }
    assert set(payment_rows["Referência"]) == {
        f"ref-ok-{suffix}",
        f"'+1+1 {suffix}",
    }
    assert "'-2+3" in payment_rows["Observações"]
    assert "123.45" in payment_rows["Valor"]
    assert all(isinstance(value, str) for value in payment_rows["Valor"])
    paid_at_cell = payments_sheet.cell(
        row=2,
        column=payment_headers.index("Data do pagamento") + 1,
    )
    assert isinstance(paid_at_cell.value, datetime)
    assert paid_at_cell.number_format == "DD/MM/YYYY"

    summary_sheet = workbook["Resumo"]
    summary_values: dict[str, object] = {}
    for row in summary_sheet.iter_rows(min_row=2):
        key = row[0].value
        if key is not None:
            summary_values[str(key)] = row[1].value if len(row) > 1 else None
    assert summary_values["Data inicial"] == datetime(2018, 1, 1)
    assert summary_sheet.cell(
        row=2,
        column=2,
    ).number_format == "DD/MM/YYYY"
    assert summary_values["Busca (q)"] == suffix
    assert isinstance(summary_values["MRR"], str)
    assert isinstance(summary_values["Total pago no período"], str)
    assert isinstance(summary_values["Ticket médio no período"], str)

    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    stripped = cell.value.lstrip()
                    assert not stripped.startswith(("=", "+", "-", "@"))

    csv_response = await auth_client.get(
        f"{EXPORT}?{query}&format=csv",
        headers=headers,
    )
    assert csv_response.status_code == 200, csv_response.text
    assert csv_response.headers["content-type"].startswith(
        "text/csv; charset=utf-8"
    )
    assert csv_response.headers["content-disposition"] == (
        'attachment; filename="major-clinicas-2018-01-01-2018-01-31.csv"'
    )
    assert csv_response.content.startswith(b"\xef\xbb\xbf")
    csv_text = csv_response.content.decode("utf-8-sig")
    parsed_rows = list(csv.reader(io.StringIO(csv_text), delimiter=";"))
    first_column = [row[0] for row in parsed_rows if row]
    all_csv_cells = [cell for row in parsed_rows for cell in row]
    assert "[RESUMO]" in first_column
    assert "[CLINICAS]" in first_column
    assert "[PAGAMENTOS]" in first_column
    assert "Clínica" in all_csv_cells
    assert f"Export Boa {suffix}" in all_csv_cells
    assert f"'  =SUM(A1) {suffix}" in all_csv_cells
    assert f"'@cmd {suffix}" in all_csv_cells
    assert f"'+1+1 {suffix}" in all_csv_cells
    assert "'-2+3" in all_csv_cells
    assert "123.45" in all_csv_cells
    assert "50.00" in all_csv_cells
    clinics_start = next(
        index
        for index, row in enumerate(parsed_rows)
        if row[:1] == ["[CLINICAS]"]
    )
    payments_start = next(
        index
        for index, row in enumerate(parsed_rows)
        if row[:1] == ["[PAGAMENTOS]"]
    )
    clinics_cells = [
        cell
        for row in parsed_rows[clinics_start + 1 : payments_start]
        for cell in row
    ]
    payments_cells = [
        cell for row in parsed_rows[payments_start + 1 :] for cell in row
    ]
    assert f"Outra Export {other_suffix}" not in clinics_cells
    assert f"Outra Export {other_suffix}" not in payments_cells
    assert f"ref-other-{other_suffix}" not in payments_cells
    for cell in all_csv_cells:
        stripped = cell.lstrip()
        assert not stripped.startswith(("=", "+", "-", "@"))

    search_row = next(row for row in parsed_rows if row[:1] == ["Busca (q)"])
    assert search_row[1] == suffix

    unfiltered_csv = await auth_client.get(
        f"{EXPORT}?from=2018-01-01&to=2018-01-31&format=csv",
        headers=headers,
    )
    assert unfiltered_csv.status_code == 200, unfiltered_csv.text
    unfiltered_text = unfiltered_csv.content.decode("utf-8-sig")
    assert f"ref-other-{other_suffix}" in unfiltered_text
    assert f"Outra Export {other_suffix}" in unfiltered_text

    injected_q_csv = await auth_client.get(
        f"{EXPORT}?from=2018-01-01&to=2018-01-31"
        "&q=%3DSUM(1%2C1)&format=csv",
        headers=headers,
    )
    assert injected_q_csv.status_code == 200, injected_q_csv.text
    injected_rows = list(
        csv.reader(
            io.StringIO(injected_q_csv.content.decode("utf-8-sig")),
            delimiter=";",
        )
    )
    injected_search = next(
        row for row in injected_rows if row[:1] == ["Busca (q)"]
    )
    assert injected_search[1] == "'=SUM(1,1)"


async def test_update_billing_contract_fields_preserves_and_validates(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    token = await _configure_system(auth_client, database_urls, monkeypatch)
    tenant_id = tenant_users.tenant_id
    base_url = f"{TENANTS}/{tenant_id}/billing"
    today = _today()
    start = today - timedelta(days=30)
    end = today + timedelta(days=100)
    paid_until = today + timedelta(days=20)
    base_payload = {
        "plan_name": "Plano Contrato",
        "monthly_price": "199.90",
        "due_day": 10,
        "grace_days": 5,
        "paid_until": paid_until.isoformat(),
    }

    created = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={
            **base_payload,
            "closing_day": 15,
            "contract_started_on": start.isoformat(),
            "contract_ends_on": end.isoformat(),
        },
    )
    assert created.status_code == 200, created.text
    billing = created.json()["billing"]
    assert billing["closing_day"] == 15
    assert billing["contract_started_on"] == start.isoformat()
    assert billing["contract_ends_on"] == end.isoformat()

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(TenantBilling, tenant_id)
            assert row is not None
            assert row.closing_day == 15
            assert row.contract_started_on == start
            assert row.contract_ends_on == end
    finally:
        await engine.dispose()

    # Campos omitidos preservam o valor existente.
    preserved = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={**base_payload, "plan_name": "Plano Contrato 2"},
    )
    assert preserved.status_code == 200, preserved.text
    preserved_billing = preserved.json()["billing"]
    assert preserved_billing["plan_name"] == "Plano Contrato 2"
    assert preserved_billing["closing_day"] == 15
    assert preserved_billing["contract_started_on"] == start.isoformat()
    assert preserved_billing["contract_ends_on"] == end.isoformat()

    # Atualização parcial preservada e null explícito limpa o campo.
    partial = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={
            **base_payload,
            "closing_day": None,
            "contract_ends_on": None,
        },
    )
    assert partial.status_code == 200, partial.text
    partial_billing = partial.json()["billing"]
    assert partial_billing["closing_day"] is None
    assert partial_billing["contract_started_on"] == start.isoformat()
    assert partial_billing["contract_ends_on"] is None

    cleared = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={**base_payload, "contract_started_on": None},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["billing"]["contract_started_on"] is None
    assert cleared.json()["billing"]["contract_ends_on"] is None

    # Limites aceitos.
    edge = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={
            **base_payload,
            "closing_day": 31,
            "contract_started_on": start.isoformat(),
            "contract_ends_on": start.isoformat(),
        },
    )
    assert edge.status_code == 200, edge.text
    assert edge.json()["billing"]["closing_day"] == 31
    assert edge.json()["billing"]["contract_ends_on"] == start.isoformat()

    # Validações: dia de fechamento fora do intervalo e fim antes do início.
    for invalid_closing in (0, 32):
        invalid = await auth_client.patch(
            base_url,
            headers=_mutation(token, "tenant.billing", tenant_id),
            json={**base_payload, "closing_day": invalid_closing},
        )
        assert invalid.status_code == 422
    invalid_dates = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={
            **base_payload,
            "contract_started_on": start.isoformat(),
            "contract_ends_on": (start - timedelta(days=1)).isoformat(),
        },
    )
    assert invalid_dates.status_code == 422
    assert "anterior" in invalid_dates.json()["detail"]

    invalid_partial_end = await auth_client.patch(
        base_url,
        headers=_mutation(token, "tenant.billing", tenant_id),
        json={
            **base_payload,
            "contract_ends_on": (start - timedelta(days=1)).isoformat(),
        },
    )
    assert invalid_partial_end.status_code == 422

    # Falha de validação não deve persistir alterações.
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(TenantBilling, tenant_id)
            assert row is not None
            assert row.plan_name == "Plano Contrato"
            assert row.closing_day == 31
            assert row.contract_started_on == start
            assert row.contract_ends_on == start
            assert row.monthly_price == Decimal("199.90")
    finally:
        await engine.dispose()
