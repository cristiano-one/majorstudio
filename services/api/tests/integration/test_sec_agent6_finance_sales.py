"""Regressões do Agente 6: concorrência, limites, auditoria e CSV financeiro."""

import asyncio
import csv
import io
from datetime import datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.api.schemas.clients import ClientCreditUsageCreateRequest
from app.api.schemas.finance import CashRegisterCloseRequest
from app.api.schemas.sales import SaleCloseRequest
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import (
    AuditLog,
    CashRegisterSession,
    CashSessionStatus,
    ClientCredit,
    ClientCreditUsage,
    FinancialCategory,
    FinancialEntry,
    FinancialEntryStatus,
    FinancialEntryType,
    Sale,
    SalePaymentMethod,
    SaleStatus,
    UserRole,
)
from app.modules.credits.service import ClientCreditValidationError, use_credit
from app.modules.finance.service import (
    CashRegisterConflictError,
    close_cash_session,
    delete_entry,
    update_entry,
)
from app.modules.sales.service import (
    SaleValidationError,
    cancel_sale,
    close_sale,
)
from sqlalchemy import func, select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
APPT_DAY = TODAY + timedelta(days=1)
LOGIN = "/api/v1/auth/login"
CLIENTS = "/api/v1/clients"
SERVICES = "/api/v1/services"
APPOINTMENTS = "/api/v1/appointments"
SALES = "/api/v1/sales"
ACCOUNTS = "/api/v1/finance/accounts"
CASH_SESSIONS = "/api/v1/finance/cash-sessions"
ENTRIES = "/api/v1/finance/entries"
EXPORT = "/api/v1/finance/export"
INVENTORY = "/api/v1/inventory"
SETTINGS = "/api/v1/tenants/settings"
RUN_CREDITS = "/api/v1/ai/birthday-credits/run"
USERS = "/api/v1/users"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _at(hour: int = 10) -> datetime:
    return datetime.combine(APPT_DAY, time(hour), tzinfo=TZ)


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
            "name": f"Conta Ag6 {uuid4().hex[:6]}",
            "type": account_type,
            "initial_balance": "0.00",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _appointment(
    auth_client,
    token: str,
    collaborator_id: object,
    *,
    hour: int = 10,
    price: str = "100.00",
) -> tuple[dict, dict]:
    suffix = uuid4().hex[:6]
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço Ag6 {suffix}",
            "duration_minutes": 60,
            "buffer_minutes": 0,
            "price": price,
            "cost": "20.00",
        },
    )
    assert service.status_code == 201, service.text
    client = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente Ag6 {suffix}",
            "phone": f"119{uuid4().int % 10**8:08d}",
        },
    )
    assert client.status_code == 201, client.text
    appointment = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client.json()["id"],
            "service_id": service.json()["id"],
            "collaborator_id": str(collaborator_id),
            "starts_at": _at(hour).isoformat(),
        },
    )
    assert appointment.status_code == 201, appointment.text
    return client.json(), appointment.json()


async def _sale(
    auth_client,
    token: str,
    collaborator_id: object,
) -> tuple[dict, dict]:
    _, appointment = await _appointment(
        auth_client,
        token,
        collaborator_id,
    )
    sale = await auth_client.post(
        f"{SALES}/from-appointment/{appointment['id']}",
        headers=_auth(token),
    )
    assert sale.status_code == 200, sale.text
    return appointment, sale.json()


async def _birthday_credit(
    auth_client,
    token: str,
    *,
    amount: str = "50.00",
) -> tuple[dict, dict]:
    settings = await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={"birthday_credit_amount": amount},
    )
    assert settings.status_code == 200, settings.text
    birth = (TODAY + timedelta(days=2)).replace(year=1994)
    client = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Crédito Ag6 {uuid4().hex[:6]}",
            "phone": f"119{uuid4().int % 10**8:08d}",
            "birth_date": birth.isoformat(),
        },
    )
    assert client.status_code == 201, client.text
    run = await auth_client.post(RUN_CREDITS, headers=_auth(token))
    assert run.status_code == 200, run.text
    credits = await auth_client.get(
        f"{CLIENTS}/{client.json()['id']}/credits",
        headers=_auth(token),
    )
    assert credits.status_code == 200, credits.text
    credit = next(
        item for item in credits.json() if item["reason"] == "BIRTHDAY"
    )
    return client.json(), credit


async def test_sale_close_concurrency_creates_single_entry_and_stock_out(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    account = await _account(auth_client, token, account_type="BANK")

    inventory = await auth_client.post(
        INVENTORY,
        headers=_auth(token),
        json={
            "name": f"Produto Ag6 {uuid4().hex[:6]}",
            "kind": "PRODUCT",
            "unit": "un",
            "quantity": "5",
            "min_quantity": "1",
            "unit_cost": "10.00",
            "sale_price": "35.00",
        },
    )
    assert inventory.status_code == 201, inventory.text
    _, sale = await _sale(auth_client, token, collaborator.user_id)
    item = await auth_client.post(
        f"{SALES}/{sale['id']}/items",
        headers=_auth(token),
        json={
            "category": "PRODUCT",
            "inventory_item_id": inventory.json()["id"],
            "description": "Produto estoque Ag6",
            "quantity": 2,
        },
    )
    assert item.status_code == 201, item.text

    factory = create_session_factory(app_engine)
    body = SaleCloseRequest(
        payment_method=SalePaymentMethod.PIX,
        account_id=UUID(account["id"]),
    )
    async with factory() as s1, factory() as s2:
        await set_tenant_context(s1, tenant_users.tenant_id)
        await set_tenant_context(s2, tenant_users.tenant_id)
        sale1 = await s1.get(Sale, UUID(sale["id"]))
        sale2 = await s2.get(Sale, UUID(sale["id"]))
        assert sale1 is not None and sale2 is not None
        assert sale1.status == SaleStatus.OPEN
        results = await asyncio.gather(
            close_sale(
                s1,
                sale=sale1,
                actor_id=owner.user_id,
                body=body,
                today=TODAY,
            ),
            close_sale(
                s2,
                sale=sale2,
                actor_id=owner.user_id,
                body=body,
                today=TODAY,
            ),
            return_exceptions=True,
        )
        await s1.rollback()
        await s2.rollback()

    successes = [item for item in results if not isinstance(item, Exception)]
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(successes) == 1, results
    assert len(errors) == 1
    assert isinstance(errors[0], SaleValidationError)

    entries = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": TODAY.isoformat(),
        },
    )
    assert entries.status_code == 200, entries.text
    sale_description = f"Comanda {UUID(sale['id']).hex[:8]}"
    matching = [
        entry
        for entry in entries.json()
        if entry["description"] == sale_description
    ]
    assert len(matching) == 1

    inventory_items = await auth_client.get(INVENTORY, headers=_auth(token))
    assert inventory_items.status_code == 200
    updated_inventory = next(
        row
        for row in inventory_items.json()
        if row["id"] == inventory.json()["id"]
    )
    assert updated_inventory["quantity"] == "3.000"
    movements = await auth_client.get(
        f"{INVENTORY}/{inventory.json()['id']}/movements",
        headers=_auth(token),
    )
    assert movements.status_code == 200
    assert len(movements.json()) == 1
    assert movements.json()[0]["kind"] == "OUT"
    assert movements.json()[0]["quantity"] == "2.000"


async def test_concurrent_credit_uses_cannot_exceed_balance(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    _, credit = await _birthday_credit(auth_client, token, amount="50.00")
    credit_id = UUID(credit["id"])

    factory = create_session_factory(app_engine)
    async with factory() as s1, factory() as s2:
        await set_tenant_context(s1, tenant_users.tenant_id)
        await set_tenant_context(s2, tenant_users.tenant_id)
        credit1 = await s1.get(ClientCredit, credit_id)
        credit2 = await s2.get(ClientCredit, credit_id)
        assert credit1 is not None and credit2 is not None
        body = ClientCreditUsageCreateRequest(
            amount=Decimal("40.00"),
            note="Uso concorrente",
        )
        results = await asyncio.gather(
            use_credit(
                s1,
                credit=credit1,
                actor_id=owner.user_id,
                body=body,
                today=TODAY,
            ),
            use_credit(
                s2,
                credit=credit2,
                actor_id=owner.user_id,
                body=body,
                today=TODAY,
            ),
            return_exceptions=True,
        )
        await s1.rollback()
        await s2.rollback()

    successes = [item for item in results if not isinstance(item, Exception)]
    errors = [item for item in results if isinstance(item, Exception)]
    assert len(successes) == 1, results
    assert len(errors) == 1
    assert isinstance(errors[0], ClientCreditValidationError)

    async with factory() as check:
        await set_tenant_context(check, tenant_users.tenant_id)
        stored = await check.get(ClientCredit, credit_id)
        assert stored is not None
        assert stored.used_amount == Decimal("40.00")
        total_used = await check.scalar(
            select(func.coalesce(func.sum(ClientCreditUsage.amount), 0)).where(
                ClientCreditUsage.credit_id == credit_id
            )
        )
        assert Decimal(str(total_used)) == Decimal("40.00")
        await check.rollback()


async def test_sale_cancel_refund_refreshes_credit_after_concurrent_use(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    client, credit = await _birthday_credit(
        auth_client,
        token,
        amount="50.00",
    )
    credit_id = UUID(credit["id"])
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço Crédito {uuid4().hex[:6]}",
            "duration_minutes": 60,
            "buffer_minutes": 0,
            "price": "100.00",
            "cost": "20.00",
        },
    )
    assert service.status_code == 201, service.text
    appointment = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client["id"],
            "service_id": service.json()["id"],
            "collaborator_id": str(collaborator.user_id),
            "starts_at": _at(11).isoformat(),
        },
    )
    assert appointment.status_code == 201, appointment.text
    sale_response = await auth_client.post(
        f"{SALES}/from-appointment/{appointment.json()['id']}",
        headers=_auth(token),
    )
    assert sale_response.status_code == 200, sale_response.text
    sale = sale_response.json()
    applied = await auth_client.post(
        f"{SALES}/{sale['id']}/credits",
        headers=_auth(token),
        json={"credit_id": credit["id"], "amount": "30.00"},
    )
    assert applied.status_code == 200, applied.text

    factory = create_session_factory(app_engine)
    async with factory() as s1, factory() as s2:
        await set_tenant_context(s1, tenant_users.tenant_id)
        stale_sale = await s1.get(Sale, UUID(sale["id"]))
        stale_credit = await s1.get(ClientCredit, credit_id)
        assert stale_sale is not None and stale_credit is not None
        assert stale_credit.used_amount == Decimal("30.00")

        await set_tenant_context(s2, tenant_users.tenant_id)
        credit2 = await s2.get(ClientCredit, credit_id)
        assert credit2 is not None
        await use_credit(
            s2,
            credit=credit2,
            actor_id=owner.user_id,
            body=ClientCreditUsageCreateRequest(amount=Decimal("20.00")),
            today=TODAY,
        )

        cancelled = await cancel_sale(s1, sale=stale_sale)
        assert cancelled.status == SaleStatus.CANCELLED
        await s1.rollback()
        await s2.rollback()

    async with factory() as check:
        await set_tenant_context(check, tenant_users.tenant_id)
        stored = await check.get(ClientCredit, credit_id)
        assert stored is not None
        assert stored.used_amount == Decimal("20.00")
        total_used = await check.scalar(
            select(func.coalesce(func.sum(ClientCreditUsage.amount), 0)).where(
                ClientCreditUsage.credit_id == credit_id
            )
        )
        assert Decimal(str(total_used)) == Decimal("20.00")
        await check.rollback()


async def test_closed_cash_session_blocks_stale_entry_update_and_delete(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    enabled = await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={"cash_register_enabled": True},
    )
    assert enabled.status_code == 200, enabled.text
    account = await _account(auth_client, token)
    opened = await auth_client.post(
        CASH_SESSIONS,
        headers=_auth(token),
        json={"account_id": account["id"], "opening_amount": "0.00"},
    )
    assert opened.status_code == 201, opened.text
    session_id = UUID(opened.json()["id"])

    entry_ids = []
    for description in ("Original 1", "Original 2"):
        created = await auth_client.post(
            ENTRIES,
            headers=_auth(token),
            json={
                "account_id": account["id"],
                "type": "INCOME",
                "category": "SERVICE",
                "description": description,
                "amount": "10.00",
                "competence_date": TODAY.isoformat(),
                "cash_date": TODAY.isoformat(),
                "status": "PAID",
            },
        )
        assert created.status_code == 201, created.text
        entry_ids.append(UUID(created.json()["id"]))

    factory = create_session_factory(app_engine)
    async with factory() as s1:
        await set_tenant_context(s1, tenant_users.tenant_id)
        stale_entry_a = await s1.get(FinancialEntry, entry_ids[0])
        stale_entry_b = await s1.get(FinancialEntry, entry_ids[1])
        stale_session = await s1.get(CashRegisterSession, session_id)
        assert stale_entry_a is not None and stale_entry_b is not None
        assert stale_session is not None
        assert stale_session.status == CashSessionStatus.OPEN

        async with factory() as closer:
            await set_tenant_context(closer, tenant_users.tenant_id)
            await close_cash_session(
                closer,
                session_id=session_id,
                actor_id=owner.user_id,
                body=CashRegisterCloseRequest(counted_amount=Decimal("20.00")),
            )
            await closer.rollback()

        with pytest.raises(CashRegisterConflictError):
            await update_entry(
                s1,
                entry=stale_entry_a,
                changes={"description": "Alterado após fechamento"},
            )
        with pytest.raises(CashRegisterConflictError):
            await delete_entry(s1, entry=stale_entry_b)
        await s1.rollback()

    listed = await auth_client.get(
        ENTRIES,
        headers=_auth(token),
        params={"cash_session_id": str(session_id)},
    )
    assert listed.status_code == 200, listed.text
    by_id = {UUID(row["id"]): row for row in listed.json()}
    assert set(by_id) == set(entry_ids)
    assert by_id[entry_ids[0]]["description"] == "Original 1"
    assert by_id[entry_ids[1]]["description"] == "Original 2"


async def test_inactive_accounts_rejected_in_entries_sale_and_deactivation(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    admin = tenant_users.users[UserRole.ADMIN]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    owner_token = await _login(auth_client, owner)
    admin_token = await _login(auth_client, admin)

    inactive = await _account(auth_client, owner_token, account_type="BANK")
    active = await _account(auth_client, owner_token, account_type="BANK")
    create_pending = await auth_client.post(
        ENTRIES,
        headers=_auth(admin_token),
        json={
            "account_id": active["id"],
            "type": "INCOME",
            "category": "SERVICE",
            "description": "Pendente ativo",
            "amount": "15.00",
            "competence_date": TODAY.isoformat(),
            "status": "PENDING",
        },
    )
    assert create_pending.status_code == 201, create_pending.text

    disabled = await auth_client.patch(
        f"{ACCOUNTS}/{inactive['id']}",
        headers=_auth(owner_token),
        json={"is_active": False},
    )
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["is_active"] is False

    create_inactive = await auth_client.post(
        ENTRIES,
        headers=_auth(admin_token),
        json={
            "account_id": inactive["id"],
            "type": "INCOME",
            "category": "SERVICE",
            "description": "Tentativa em conta inativa",
            "amount": "10.00",
            "competence_date": TODAY.isoformat(),
            "cash_date": TODAY.isoformat(),
            "status": "PAID",
        },
    )
    assert create_inactive.status_code == 422
    assert "inativa" in create_inactive.json()["detail"].lower()

    move_inactive = await auth_client.patch(
        f"{ENTRIES}/{create_pending.json()['id']}",
        headers=_auth(admin_token),
        json={"account_id": inactive["id"]},
    )
    assert move_inactive.status_code == 422

    debit_inactive = await auth_client.post(
        ENTRIES,
        headers=_auth(owner_token),
        json={
            "account_id": active["id"],
            "type": "INCOME",
            "category": "SERVICE",
            "description": "Pendente para pagar",
            "amount": "20.00",
            "competence_date": TODAY.isoformat(),
            "status": "PENDING",
        },
    )
    assert debit_inactive.status_code == 201, debit_inactive.text
    active_disabled = await auth_client.patch(
        f"{ACCOUNTS}/{active['id']}",
        headers=_auth(owner_token),
        json={"is_active": False},
    )
    assert active_disabled.status_code == 200
    pay_inactive = await auth_client.patch(
        f"{ENTRIES}/{debit_inactive.json()['id']}",
        headers=_auth(admin_token),
        json={"status": "PAID", "cash_date": TODAY.isoformat()},
    )
    assert pay_inactive.status_code == 422

    _, sale = await _sale(auth_client, owner_token, collaborator.user_id)
    close_inactive = await auth_client.post(
        f"{SALES}/{sale['id']}/close",
        headers=_auth(owner_token),
        json={
            "payment_method": "PIX",
            "account_id": inactive["id"],
        },
    )
    assert close_inactive.status_code == 422
    sale_after = await auth_client.get(
        f"{SALES}/{sale['id']}",
        headers=_auth(owner_token),
    )
    assert sale_after.json()["status"] == "OPEN"

    enabled = await auth_client.patch(
        SETTINGS,
        headers=_auth(owner_token),
        json={"cash_register_enabled": True},
    )
    assert enabled.status_code == 200
    cash_account = await _account(auth_client, owner_token)
    opened = await auth_client.post(
        CASH_SESSIONS,
        headers=_auth(owner_token),
        json={"account_id": cash_account["id"], "opening_amount": "0.00"},
    )
    assert opened.status_code == 201, opened.text
    block_disable = await auth_client.patch(
        f"{ACCOUNTS}/{cash_account['id']}",
        headers=_auth(owner_token),
        json={"is_active": False},
    )
    assert block_disable.status_code == 409
    accounts = await auth_client.get(ACCOUNTS, headers=_auth(owner_token))
    assert accounts.status_code == 200
    still_active = next(
        row for row in accounts.json() if row["id"] == cash_account["id"]
    )
    assert still_active["is_active"] is True
    closed = await auth_client.post(
        f"{CASH_SESSIONS}/{opened.json()['id']}/close",
        headers=_auth(owner_token),
        json={"counted_amount": "0.00"},
    )
    assert closed.status_code == 200, closed.text


async def test_finance_entry_validates_appointment_tenant(
    auth_client,
    tenant_users,
    auth_user,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    account = await _account(auth_client, token)

    other_token = await _login(auth_client, auth_user)
    other_collab = await auth_client.post(
        USERS,
        headers=_auth(other_token),
        json={
            "full_name": f"Colab B {uuid4().hex[:5]}",
            "email": f"colab-b-{uuid4().hex[:8]}@example.com",
            "password": "senha-forte-123",
            "role": "COLLABORATOR",
            "employment_type": "EMPLOYEE",
        },
    )
    assert other_collab.status_code == 201, other_collab.text
    _, other_appointment = await _appointment(
        auth_client,
        other_token,
        other_collab.json()["id"],
    )

    csrf_payload = {
        "account_id": account["id"],
        "type": "INCOME",
        "category": "SERVICE",
        "description": "Lançamento com agendamento",
        "amount": "10.00",
        "competence_date": TODAY.isoformat(),
        "cash_date": TODAY.isoformat(),
        "status": "PAID",
    }
    cross = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={**csrf_payload, "appointment_id": other_appointment["id"]},
    )
    assert cross.status_code == 422
    assert cross.json()["detail"] == "Agendamento não encontrado"

    missing = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={**csrf_payload, "appointment_id": str(uuid4())},
    )
    assert missing.status_code == 422
    assert missing.json()["detail"] == cross.json()["detail"]

    _, own_appointment = await _appointment(
        auth_client,
        token,
        collaborator.user_id,
    )
    own = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={**csrf_payload, "appointment_id": own_appointment["id"]},
    )
    assert own.status_code == 201, own.text
    assert own.json()["appointment_id"] == own_appointment["id"]

    cross_sale = await auth_client.post(
        f"{SALES}/from-appointment/{other_appointment['id']}",
        headers=_auth(token),
    )
    assert cross_sale.status_code == 404


async def test_sale_update_audit_and_listing_limits(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    _, sale = await _sale(auth_client, token, collaborator.user_id)
    notes = "Observação sensível de teste"
    updated = await auth_client.patch(
        f"{SALES}/{sale['id']}",
        headers=_auth(token),
        json={"discount": "10.00", "notes": notes},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["discount"] == "10.00"

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            logs = (
                await session.scalars(
                    select(AuditLog)
                    .where(
                        AuditLog.tenant_id == tenant_users.tenant_id,
                        AuditLog.action == "sale.update",
                    )
                    .order_by(AuditLog.created_at)
                )
            ).all()
    finally:
        await engine.dispose()
    assert len(logs) == 1
    log = logs[0]
    assert log.resource_type == "sale"
    assert log.resource_id == sale["id"]
    assert log.actor_user_id == owner.user_id
    assert log.actor_role == "OWNER"
    assert log.ip_address
    assert log.details is not None
    assert log.details["discount_before"] == "0.00"
    assert log.details["discount"] == "10.00"
    assert log.details["notes_changed"] is True
    assert "discount" in log.details["fields"]
    assert "notes" in log.details["fields"]
    assert notes not in str(log.details)

    too_long = await auth_client.get(
        SALES,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": (TODAY + timedelta(days=367)).isoformat(),
        },
    )
    assert too_long.status_code == 422
    invalid_limit = await auth_client.get(
        SALES,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": TODAY.isoformat(),
            "limit": 201,
        },
    )
    assert invalid_limit.status_code == 422


async def test_finance_csv_sanitizes_whitespace_and_control_formula(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    account = await _account(auth_client, token)
    payload = {
        "account_id": account["id"],
        "type": "INCOME",
        "category": "SERVICE",
        "description": "\t=HYPERLINK(\"http://evil.example\",\"x\")",
        "amount": "10.00",
        "competence_date": TODAY.isoformat(),
        "cash_date": TODAY.isoformat(),
        "status": "PAID",
    }
    created = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json=payload,
    )
    assert created.status_code == 201, created.text
    assert created.json()["description"].startswith("=HYPERLINK")

    pending = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={**payload, "description": "Temp", "status": "PENDING", "cash_date": None},
    )
    assert pending.status_code == 201, pending.text
    updated = await auth_client.patch(
        f"{ENTRIES}/{pending.json()['id']}",
        headers=_auth(token),
        json={"description": " \t+CMD|' /C calc'!A0"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["description"].startswith("+CMD")

    control = await auth_client.post(
        ENTRIES,
        headers=_auth(token),
        json={**payload, "description": "\x01=CTRL"},
    )
    assert control.status_code == 201, control.text

    factory = create_session_factory(app_engine)
    async with factory() as session:
        await set_tenant_context(session, tenant_users.tenant_id)
        session.add(
            FinancialEntry(
                tenant_id=tenant_users.tenant_id,
                account_id=UUID(account["id"]),
                type=FinancialEntryType.INCOME,
                category=FinancialCategory.SERVICE,
                description="\t=EVIL()",
                amount=Decimal("1.00"),
                competence_date=TODAY,
                cash_date=TODAY,
                status=FinancialEntryStatus.PAID,
                created_by=owner.user_id,
            )
        )
        await session.commit()
        await session.rollback()

    exported = await auth_client.get(
        EXPORT,
        headers=_auth(token),
        params={
            "from_date": TODAY.isoformat(),
            "to_date": TODAY.isoformat(),
        },
    )
    assert exported.status_code == 200, exported.text
    rows = list(csv.reader(io.StringIO(exported.text)))
    cells = [cell for row in rows for cell in row]
    assert any(
        cell == "'\t=EVIL()" for cell in cells
    )
    assert any(cell.startswith("'=HYPERLINK") for cell in cells)
    assert any(cell.startswith("'+CMD") for cell in cells)
    assert "'=CTRL" in cells
    assert not any(
        cell.lstrip().startswith(("=", "+", "-", "@"))
        for cell in cells
    )
    assert not any("\x01" in cell for cell in cells)
