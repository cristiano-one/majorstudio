"""Regressões do Agente 6: folha/caixa, CSV de repasse e estoque concorrente."""

import asyncio
import csv
import io
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.api.schemas.inventory import StockMovementCreateRequest
from app.db.rls import set_tenant_context
from app.db.session import create_session_factory
from app.models import (
    InventoryItem,
    StockMovement,
    StockMovementType,
    UserRole,
)
from app.modules.inventory.service import (
    InventoryValidationError,
    add_movement,
    update_movement,
)
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
LOGIN = "/api/v1/auth/login"
PAYROLL = "/api/v1/payroll"
PARTNERS = "/api/v1/payroll/partners"
USERS = "/api/v1/users"
SETTINGS = "/api/v1/tenants/settings"
ACCOUNTS = "/api/v1/finance/accounts"
CASH_SESSIONS = "/api/v1/finance/cash-sessions"
ENTRIES = "/api/v1/finance/entries"
INVENTORY = "/api/v1/inventory"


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


async def _account(
    auth_client,
    token: str,
    *,
    account_type: str = "CASH",
) -> dict:
    response = await auth_client.post(
        ACCOUNTS,
        headers=_auth(token),
        json={
            "name": f"Conta Folha Ag6 {uuid4().hex[:6]}",
            "type": account_type,
            "initial_balance": "0.00",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _payroll(
    auth_client,
    token: str,
    *,
    user_id: object,
    kind: str,
    amount: str,
    status: str = "PAID",
    account_id: object | None = None,
    cash_date: object | None = None,
) -> object:
    payload: dict[str, object] = {
        "user_id": str(user_id),
        "kind": kind,
        "description": "Verba Ag6",
        "amount": amount,
        "competence_date": TODAY.isoformat(),
        "status": status,
    }
    if account_id is not None:
        payload["account_id"] = str(account_id)
    if cash_date is not None:
        payload["cash_date"] = cash_date.isoformat()
    return await auth_client.post(
        PAYROLL,
        headers=_auth(token),
        json=payload,
    )


async def test_payroll_cash_register_controls_and_closed_session_guard(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    enabled = await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={"cash_register_enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    cash_account = await _account(auth_client, token)

    without_session = await _payroll(
        auth_client,
        token,
        user_id=collaborator.user_id,
        kind="SALARY",
        amount="100.00",
        account_id=cash_account["id"],
        cash_date=TODAY,
    )
    assert without_session.status_code == 409, without_session.text

    opened = await auth_client.post(
        CASH_SESSIONS,
        headers=_auth(token),
        json={"account_id": cash_account["id"], "opening_amount": "0.00"},
    )
    assert opened.status_code == 201, opened.text
    session_id = opened.json()["id"]

    paid = await _payroll(
        auth_client,
        token,
        user_id=collaborator.user_id,
        kind="SALARY",
        amount="100.00",
        account_id=cash_account["id"],
        cash_date=TODAY,
    )
    assert paid.status_code == 201, paid.text
    paid_body = paid.json()
    assert paid_body["financial_entry_id"] is not None

    entries = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={"cash_session_id": session_id},
    )
    assert entries.status_code == 200, entries.text
    linked_entry = next(
        row
        for row in entries.json()
        if row["id"] == paid_body["financial_entry_id"]
    )
    assert linked_entry["cash_session_id"] == session_id
    assert linked_entry["category"] == "PAYROLL"
    assert linked_entry["amount"] == "100.00"

    closed = await auth_client.post(
        f"{CASH_SESSIONS}/{session_id}/close",
        headers=_auth(token),
        json={"counted_amount": "0.00"},
    )
    assert closed.status_code == 200, closed.text

    update_closed = await auth_client.patch(
        f"{PAYROLL}/{paid_body['id']}",
        headers=_auth(token),
        json={"amount": "120.00"},
    )
    assert update_closed.status_code == 409
    delete_closed = await auth_client.delete(
        f"{PAYROLL}/{paid_body['id']}",
        headers=_auth(token),
    )
    assert delete_closed.status_code == 409

    listed = await auth_client.get(
        PAYROLL,
        headers=_auth(token),
        params={"from_date": TODAY.isoformat(), "to_date": TODAY.isoformat()},
    )
    assert listed.status_code == 200, listed.text
    assert any(row["id"] == paid_body["id"] for row in listed.json())

    inactive_account = await _account(auth_client, token, account_type="BANK")
    disabled = await auth_client.patch(
        f"{ACCOUNTS}/{inactive_account['id']}",
        headers=_auth(token),
        json={"is_active": False},
    )
    assert disabled.status_code == 200
    inactive_payroll = await _payroll(
        auth_client,
        token,
        user_id=collaborator.user_id,
        kind="ADVANCE",
        amount="50.00",
        account_id=inactive_account["id"],
        cash_date=TODAY,
    )
    assert inactive_payroll.status_code == 422
    assert "inativa" in inactive_payroll.json()["detail"].lower()


async def test_payroll_listing_limits_and_partner_csv_sanitization(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    suffix = uuid4().hex[:6]
    created = await auth_client.post(
        USERS,
        headers=_auth(token),
        json={
            "full_name": f"Parceiro Ag6 {suffix}",
            "email": f"parceiro-ag6-{suffix}@example.com",
            "password": "senha-forte-123",
            "role": "COLLABORATOR",
            "employment_type": "PARTNER",
            "commission_percentage": "30.00",
            "commission_base": "GROSS",
        },
    )
    assert created.status_code == 201, created.text
    partner_id = created.json()["id"]
    malicious_name = "\t=HYPERLINK(\"http://evil.example\",\"x\")"
    renamed = await auth_client.patch(
        f"{USERS}/{partner_id}",
        headers=_auth(token),
        json={"full_name": malicious_name},
    )
    assert renamed.status_code == 200, renamed.text

    exported = await auth_client.get(
        f"{PARTNERS}/{partner_id}/statement.csv",
        headers=_auth(token),
        params={"from_date": TODAY.isoformat(), "to_date": TODAY.isoformat()},
    )
    assert exported.status_code == 200, exported.text
    parsed = list(csv.reader(io.StringIO(exported.text)))
    name_row = next(row for row in parsed if row[:1] == ["nome"])
    assert name_row[1] == f"'{malicious_name.strip()}"
    assert not any(
        cell.lstrip().startswith(("=", "+", "-", "@"))
        for row in parsed
        for cell in row
    )

    too_long = await auth_client.get(
        PAYROLL,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": (TODAY + timedelta(days=367)).isoformat(),
        },
    )
    assert too_long.status_code == 422
    invalid_limit = await auth_client.get(
        PAYROLL,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": TODAY.isoformat(),
            "limit": 201,
        },
    )
    assert invalid_limit.status_code == 422


async def test_inventory_concurrent_outflows_cannot_overdraw(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    created = await auth_client.post(
        INVENTORY,
        headers=_auth(token),
        json={
            "name": f"Insumo Ag6 {uuid4().hex[:6]}",
            "unit": "ml",
            "quantity": "5.000",
            "min_quantity": "0.000",
            "unit_cost": "1.00",
        },
    )
    assert created.status_code == 201, created.text
    item_id = UUID(created.json()["id"])

    factory = create_session_factory(app_engine)
    body = StockMovementCreateRequest(
        kind=StockMovementType.OUT,
        quantity=Decimal("4.000"),
        reason="Saída concorrente",
    )
    async with factory() as s1, factory() as s2:
        await set_tenant_context(s1, tenant_users.tenant_id)
        await set_tenant_context(s2, tenant_users.tenant_id)
        item1 = await s1.get(InventoryItem, item_id)
        item2 = await s2.get(InventoryItem, item_id)
        assert item1 is not None and item2 is not None
        assert item1.quantity == Decimal("5.000")
        results = await asyncio.gather(
            add_movement(
                s1,
                item=item1,
                actor_id=tenant_users.users[UserRole.OWNER].user_id,
                body=body,
            ),
            add_movement(
                s2,
                item=item2,
                actor_id=tenant_users.users[UserRole.OWNER].user_id,
                body=body,
            ),
            return_exceptions=True,
        )
        await s1.rollback()
        await s2.rollback()

    successes = [item for item in results if not isinstance(item, Exception)]
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(successes) == 1, results
    assert len(errors) == 1
    assert isinstance(errors[0], InventoryValidationError)

    listed = await auth_client.get(INVENTORY, headers=_auth(token))
    assert listed.status_code == 200
    stored = next(row for row in listed.json() if row["id"] == str(item_id))
    assert stored["quantity"] == "1.000"
    movements = await auth_client.get(
        f"{INVENTORY}/{item_id}/movements",
        headers=_auth(token),
    )
    assert movements.status_code == 200
    assert len(movements.json()) == 1
    assert movements.json()[0]["quantity"] == "4.000"


async def test_inventory_update_movement_locks_item_before_balance(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    created = await auth_client.post(
        INVENTORY,
        headers=_auth(token),
        json={
            "name": f"Insumo Ag6 {uuid4().hex[:6]}",
            "unit": "ml",
            "quantity": "5.000",
            "min_quantity": "0.000",
            "unit_cost": "1.00",
        },
    )
    assert created.status_code == 201, created.text
    item_id = UUID(created.json()["id"])
    out = await auth_client.post(
        f"{INVENTORY}/{item_id}/movements",
        headers=_auth(token),
        json={"kind": "OUT", "quantity": "3.000", "reason": "Saída inicial"},
    )
    assert out.status_code == 201, out.text
    movement_id = UUID(out.json()["id"])

    factory = create_session_factory(app_engine)
    async with factory() as session:
        await set_tenant_context(session, tenant_users.tenant_id)
        stale_item = await session.get(InventoryItem, item_id)
        stale_movement = await session.get(StockMovement, movement_id)
        assert stale_item is not None and stale_movement is not None
        assert stale_item.quantity == Decimal("2.000")

        entry = await auth_client.post(
            f"{INVENTORY}/{item_id}/movements",
            headers=_auth(token),
            json={"kind": "IN", "quantity": "20.000", "reason": "Compra"},
        )
        assert entry.status_code == 201, entry.text

        updated = await update_movement(
            session,
            item=stale_item,
            movement=stale_movement,
            body=StockMovementCreateRequest(
                kind=StockMovementType.OUT,
                quantity=Decimal("4.000"),
                reason="Saída corrigida",
            ),
        )
        assert updated.quantity == Decimal("4.000")
        await session.rollback()

    async with factory() as check:
        await set_tenant_context(check, tenant_users.tenant_id)
        stored = await check.scalar(
            select(InventoryItem).where(InventoryItem.id == item_id)
        )
        assert stored is not None
        assert stored.quantity == Decimal("21.000")
        await check.rollback()
