"""Abertura e fechamento de caixa: regras, integração e Zero-Leak."""

from datetime import datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from app.db.rls import set_tenant_context
from app.models import AuditLog, UserRole
from sqlalchemy import select, text

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
APPT_DAY = TODAY + timedelta(days=1)
LOGIN = "/api/v1/auth/login"
SETTINGS = "/api/v1/tenants/settings"
ACCOUNTS = "/api/v1/finance/accounts"
ENTRIES = "/api/v1/finance/entries"
SESSIONS = "/api/v1/finance/cash-sessions"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
SALES = "/api/v1/sales"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _login(auth_client, user) -> str:
    response = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": user.tenant_slug,
            "email": user.email,
            "password": user.password,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


async def _enable_cash_register(
    auth_client,
    token: str,
    enabled: bool = True,
):
    return await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={"cash_register_enabled": enabled},
    )


async def _create_account(
    auth_client,
    token: str,
    *,
    name: str = "Caixa",
    account_type: str = "CASH",
) -> dict:
    response = await auth_client.post(
        ACCOUNTS,
        headers=_auth(token),
        json={
            "name": f"{name} {uuid4().hex[:6]}",
            "type": account_type,
            "initial_balance": "0.00",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_entry(
    auth_client,
    token: str,
    *,
    account_id: str,
    entry_type: str,
    category: str,
    amount: str,
    status: str = "PAID",
):
    return await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={
            "account_id": account_id,
            "type": entry_type,
            "category": category,
            "description": "Movimento de caixa",
            "amount": amount,
            "competence_date": TODAY.isoformat(),
            "cash_date": TODAY.isoformat() if status == "PAID" else None,
            "status": status,
        },
    )


async def _open_session(
    auth_client,
    token: str,
    account_id: str,
    *,
    opening_amount: str = "100.00",
    notes: str | None = None,
):
    return await auth_client.post(
        SESSIONS,
        headers=_auth(token),
        json={
            "account_id": account_id,
            "opening_amount": opening_amount,
            "notes": notes,
        },
    )


async def test_feature_flag_blocks_and_enables_cash_sessions(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    account = await _create_account(auth_client, token)

    initial = await auth_client.get(SETTINGS, headers=_auth(token))
    assert initial.status_code == 200
    assert initial.json()["cash_register_enabled"] is False

    blocked = await _open_session(auth_client, token, account["id"])
    assert blocked.status_code == 409

    enabled = await _enable_cash_register(auth_client, token)
    assert enabled.status_code == 200, enabled.text
    assert enabled.json()["cash_register_enabled"] is True

    listed = await auth_client.get(SESSIONS, headers=_auth(token))
    assert listed.status_code == 200, listed.text
    assert listed.json() == []


async def test_open_and_close_cash_session_flow(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    assert (await _enable_cash_register(auth_client, token)).status_code == 200
    cash_account = await _create_account(auth_client, token)
    bank_account = await _create_account(
        auth_client,
        token,
        name="Banco",
        account_type="BANK",
    )

    wrong_type = await _open_session(auth_client, token, bank_account["id"])
    assert wrong_type.status_code == 422

    opened = await _open_session(
        auth_client,
        token,
        cash_account["id"],
        opening_amount="100.00",
        notes="Fundo de troca",
    )
    assert opened.status_code == 201, opened.text
    session = opened.json()
    assert session["status"] == "OPEN"
    assert session["account_id"] == cash_account["id"]
    assert session["account_name"] == cash_account["name"]
    assert session["opened_by"] == str(owner.user_id)
    assert session["opening_amount"] == "100.00"
    assert session["inflows"] == "0.00"
    assert session["outflows"] == "0.00"
    assert session["expected_amount"] == "100.00"
    assert session["counted_amount"] is None
    assert session["difference_amount"] is None
    assert session["closed_at"] is None
    assert session["notes"] == "Fundo de troca"

    duplicated = await _open_session(
        auth_client,
        token,
        cash_account["id"],
        opening_amount="50.00",
    )
    assert duplicated.status_code == 409

    income = await _create_entry(
        auth_client,
        token,
        account_id=cash_account["id"],
        entry_type="INCOME",
        category="SERVICE",
        amount="250.50",
    )
    assert income.status_code == 201, income.text
    assert income.json()["cash_session_id"] == session["id"]

    expense = await _create_entry(
        auth_client,
        token,
        account_id=cash_account["id"],
        entry_type="EXPENSE",
        category="SUPPLIES",
        amount="40.25",
    )
    assert expense.status_code == 201, expense.text
    assert expense.json()["cash_session_id"] == session["id"]

    pending = await _create_entry(
        auth_client,
        token,
        account_id=cash_account["id"],
        entry_type="INCOME",
        category="SERVICE",
        amount="99.00",
        status="PENDING",
    )
    assert pending.status_code == 201, pending.text
    assert pending.json()["cash_session_id"] is None

    bank_entry = await _create_entry(
        auth_client,
        token,
        account_id=bank_account["id"],
        entry_type="INCOME",
        category="SERVICE",
        amount="500.00",
    )
    assert bank_entry.status_code == 201, bank_entry.text
    assert bank_entry.json()["cash_session_id"] is None

    open_list = await auth_client.get(
        SESSIONS,
        headers=_auth(token),
        params={"status": "OPEN"},
    )
    assert open_list.status_code == 200, open_list.text
    assert len(open_list.json()) == 1
    live = open_list.json()[0]
    assert live["inflows"] == "250.50"
    assert live["outflows"] == "40.25"
    assert live["expected_amount"] == "310.25"

    linked_entries = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={"cash_session_id": session["id"]},
    )
    assert linked_entries.status_code == 200, linked_entries.text
    assert {item["id"] for item in linked_entries.json()} == {
        income.json()["id"],
        expense.json()["id"],
    }

    closed = await auth_client.post(
        f"{SESSIONS}/{session['id']}/close",
        headers=_auth(token),
        json={"counted_amount": "300.00", "notes": "Faltou troco"},
    )
    assert closed.status_code == 200, closed.text
    closed_body = closed.json()
    assert closed_body["status"] == "CLOSED"
    assert closed_body["expected_amount"] == "310.25"
    assert closed_body["counted_amount"] == "300.00"
    assert closed_body["difference_amount"] == "-10.25"
    assert closed_body["closed_by"] == str(owner.user_id)
    assert closed_body["closed_at"] is not None
    assert closed_body["closing_notes"] == "Faltou troco"

    duplicate_close = await auth_client.post(
        f"{SESSIONS}/{session['id']}/close",
        headers=_auth(token),
        json={"counted_amount": "310.25"},
    )
    assert duplicate_close.status_code == 409

    # Lançamentos vinculados a um caixa fechado são imutáveis.
    patch_closed = await auth_client.patch(
        f"{ENTRIES}/{income.json()['id']}",
        headers=_auth(token),
        json={"description": "Alterado"},
    )
    assert patch_closed.status_code == 409
    delete_closed = await auth_client.delete(
        f"{ENTRIES}/{expense.json()['id']}",
        headers=_auth(token),
    )
    assert delete_closed.status_code == 409

    history = await auth_client.get(
        SESSIONS,
        headers=_auth(token),
        params={"status": "CLOSED"},
    )
    assert history.status_code == 200
    assert [item["id"] for item in history.json()] == [session["id"]]
    assert history.json()[0]["expected_amount"] == "310.25"
    assert history.json()[0]["difference_amount"] == "-10.25"

    reopened = await _open_session(
        auth_client,
        token,
        cash_account["id"],
        opening_amount="50.00",
    )
    assert reopened.status_code == 201, reopened.text
    closed_sobra = await auth_client.post(
        f"{SESSIONS}/{reopened.json()['id']}/close",
        headers=_auth(token),
        json={"counted_amount": "60.00"},
    )
    assert closed_sobra.status_code == 200, closed_sobra.text
    assert closed_sobra.json()["expected_amount"] == "50.00"
    assert closed_sobra.json()["difference_amount"] == "10.00"


async def test_cash_session_rbac_disable_guard_and_cross_tenant(
    auth_client,
    tenant_users,
    auth_user,
    app_session,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    admin = tenant_users.users[UserRole.ADMIN]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    owner_token = await _login(auth_client, owner)
    admin_token = await _login(auth_client, admin)
    collaborator_token = await _login(auth_client, collaborator)
    assert (await _enable_cash_register(auth_client, owner_token)).status_code == 200
    account = await _create_account(auth_client, owner_token)

    for method, url, payload in (
        ("get", SESSIONS, None),
        ("post", SESSIONS, {"account_id": account["id"], "opening_amount": "0.00"}),
    ):
        response = await getattr(auth_client, method)(
            url,
            headers=_auth(collaborator_token),
            **({"json": payload} if payload is not None else {}),
        )
        assert response.status_code == 403

    opened = await _open_session(
        auth_client,
        admin_token,
        account["id"],
        opening_amount="100.00",
    )
    assert opened.status_code == 201, opened.text
    session_id = opened.json()["id"]

    collaborator_close = await auth_client.post(
        f"{SESSIONS}/{session_id}/close",
        headers=_auth(collaborator_token),
        json={"counted_amount": "100.00"},
    )
    assert collaborator_close.status_code == 403

    disable_open = await _enable_cash_register(auth_client, owner_token, False)
    assert disable_open.status_code == 422
    still_enabled = await auth_client.get(SETTINGS, headers=_auth(owner_token))
    assert still_enabled.json()["cash_register_enabled"] is True

    closed = await auth_client.post(
        f"{SESSIONS}/{session_id}/close",
        headers=_auth(admin_token),
        json={"counted_amount": "100.00"},
    )
    assert closed.status_code == 200, closed.text

    disabled = await _enable_cash_register(auth_client, owner_token, False)
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["cash_register_enabled"] is False
    after_disable = await _open_session(
        auth_client,
        owner_token,
        account["id"],
        opening_amount="10.00",
    )
    assert after_disable.status_code == 409

    # Sem o controle ativo, o comportamento anterior é preservado.
    normal_entry = await _create_entry(
        auth_client,
        owner_token,
        account_id=account["id"],
        entry_type="INCOME",
        category="SERVICE",
        amount="30.00",
    )
    assert normal_entry.status_code == 201, normal_entry.text
    assert normal_entry.json()["cash_session_id"] is None

    # Outro tenant não enxerga nem fecha a sessão deste tenant.
    other_token = await _login(auth_client, auth_user)
    other_list = await auth_client.get(SESSIONS, headers=_auth(other_token))
    assert other_list.status_code == 200
    assert other_list.json() == []
    other_close = await auth_client.post(
        f"{SESSIONS}/{session_id}/close",
        headers=_auth(other_token),
        json={"counted_amount": "0.00"},
    )
    assert other_close.status_code == 404

    # Auditoria das ações sensíveis registrada no tenant correto.
    await set_tenant_context(app_session, tenant_users.tenant_id)
    actions = (
        await app_session.scalars(
            select(AuditLog.action).where(
                AuditLog.resource_id == session_id,
            )
        )
    ).all()
    assert "finance.cash_session.open" in actions
    assert "finance.cash_session.close" in actions
    await app_session.rollback()

    # RLS habilitada e forçada na nova tabela.
    row = (
        await app_session.execute(
            text(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
                "WHERE relname = 'cash_register_sessions'"
            )
        )
    ).one()
    assert row == (True, True)
    await app_session.rollback()


async def test_cash_account_requires_open_session_for_sale_close(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    assert (await _enable_cash_register(auth_client, token)).status_code == 200
    cash_account = await _create_account(auth_client, token)
    bank_account = await _create_account(
        auth_client,
        token,
        name="Banco",
        account_type="BANK",
    )

    pending = await _create_entry(
        auth_client,
        token,
        account_id=cash_account["id"],
        entry_type="EXPENSE",
        category="SUPPLIES",
        amount="15.00",
        status="PENDING",
    )
    assert pending.status_code == 201
    assert pending.json()["cash_session_id"] is None
    pay_without_open = await auth_client.patch(
        f"{ENTRIES}/{pending.json()['id']}",
        headers=_auth(token),
        json={"status": "PAID", "cash_date": TODAY.isoformat()},
    )
    assert pay_without_open.status_code == 409

    opened = await _open_session(
        auth_client,
        token,
        cash_account["id"],
        opening_amount="10.00",
    )
    assert opened.status_code == 201, opened.text
    paid = await auth_client.patch(
        f"{ENTRIES}/{pending.json()['id']}",
        headers=_auth(token),
        json={"status": "PAID", "cash_date": TODAY.isoformat()},
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["cash_session_id"] == opened.json()["id"]

    # Comanda: bloqueia caixa físico sem sessão aberta e libera banco.
    suffix = uuid4().hex[:6]
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço Caixa {suffix}",
            "duration_minutes": 60,
            "buffer_minutes": 0,
            "price": "80.00",
            "cost": "10.00",
        },
    )
    assert service.status_code == 201, service.text
    client = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente Caixa {suffix}",
            "phone": f"119{uuid4().int % 10**8:08d}",
        },
    )
    assert client.status_code == 201, client.text

    async def appointment_at(hour: int) -> dict:
        response = await auth_client.post(
            APPOINTMENTS,
            headers=_auth(token),
            json={
                "client_id": client.json()["id"],
                "service_id": service.json()["id"],
                "collaborator_id": str(collaborator.user_id),
                "starts_at": datetime.combine(
                    APPT_DAY,
                    time(hour),
                    tzinfo=TZ,
                ).isoformat(),
            },
        )
        assert response.status_code == 201, response.text
        return response.json()

    appointment = await appointment_at(10)
    sale = await auth_client.post(
        f"{SALES}/from-appointment/{appointment['id']}",
        headers=_auth(token),
    )
    assert sale.status_code == 200, sale.text

    other_cash = await _create_account(
        auth_client,
        token,
        name="Caixa 2",
        account_type="CASH",
    )
    blocked_cash = await auth_client.post(
        f"{SALES}/{sale.json()['id']}/close",
        headers=_auth(token),
        json={
            "payment_method": "CASH",
            "account_id": other_cash["id"],
        },
    )
    assert blocked_cash.status_code == 409

    opened_other = await _open_session(
        auth_client,
        token,
        other_cash["id"],
        opening_amount="0.00",
    )
    assert opened_other.status_code == 201, opened_other.text

    closed_sale = await auth_client.post(
        f"{SALES}/{sale.json()['id']}/close",
        headers=_auth(token),
        json={
            "payment_method": "CASH",
            "account_id": other_cash["id"],
        },
    )
    assert closed_sale.status_code == 200, closed_sale.text
    entry_id = closed_sale.json()["financial_entry_id"]

    entries = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={"cash_session_id": opened_other.json()["id"]},
    )
    assert entries.status_code == 200, entries.text
    assert [item["id"] for item in entries.json()] == [entry_id]

    summary = await auth_client.get(
        SESSIONS,
        headers=_auth(token),
        params={"status": "OPEN", "account_id": other_cash["id"]},
    )
    assert summary.status_code == 200, summary.text
    assert summary.json()[0]["inflows"] == "80.00"
    assert summary.json()[0]["expected_amount"] == "80.00"

    # Comanda recebida em conta bancária não exige sessão de caixa.
    appointment_bank = await appointment_at(11)
    sale_bank = await auth_client.post(
        f"{SALES}/from-appointment/{appointment_bank['id']}",
        headers=_auth(token),
    )
    assert sale_bank.status_code == 200, sale_bank.text
    closed_bank = await auth_client.post(
        f"{SALES}/{sale_bank.json()['id']}/close",
        headers=_auth(token),
        json={
            "payment_method": "PIX",
            "account_id": bank_account["id"],
        },
    )
    assert closed_bank.status_code == 200, closed_bank.text
    bank_entries = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={"account_id": bank_account["id"]},
    )
    assert bank_entries.status_code == 200
    bank_sale_entry = next(
        item
        for item in bank_entries.json()
        if item["id"] == closed_bank.json()["financial_entry_id"]
    )
    assert bank_sale_entry["cash_session_id"] is None
