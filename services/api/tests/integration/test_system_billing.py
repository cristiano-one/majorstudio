"""Console master: billing SaaS, pagamentos e controle de acesso dos tenants."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import (
    AuditLog,
    Tenant,
    TenantBilling,
    TenantPayment,
    UserRole,
)
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

SYSTEM_LOGIN = "/api/v1/system/login"
SYSTEM_TENANTS = "/api/v1/system/tenants"
LOGIN = "/api/v1/auth/login"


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


async def _system_token(auth_client, password: str = "master-test-123") -> str:
    response = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": password},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _configure_system(monkeypatch, database_urls) -> None:
    _ = database_urls
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")


async def _tenant_login(auth_client, user) -> str:
    response = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": user.tenant_slug,
            "email": user.email,
            "password": user.password,
        },
    )
    assert response.status_code == 200, response.text
    return str(response.json()["access_token"])


async def _tenant_state(
    database_urls,
    tenant_id: UUID,
) -> tuple[bool, TenantBilling | None]:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            tenant = await session.get(Tenant, tenant_id)
            billing = await session.get(TenantBilling, tenant_id)
            assert tenant is not None
            return tenant.is_active, billing
    finally:
        await engine.dispose()


async def _billing_row_count(database_urls, tenant_id: UUID) -> int:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(TenantBilling)
                .where(TenantBilling.tenant_id == tenant_id)
            )
            return int(count or 0)
    finally:
        await engine.dispose()


async def _audit_actions(database_urls, tenant_id: UUID) -> list[AuditLog]:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            rows = (
                await session.scalars(
                    select(AuditLog)
                    .where(AuditLog.tenant_id == tenant_id)
                    .order_by(AuditLog.created_at)
                )
            ).all()
            return list(rows)
    finally:
        await engine.dispose()


async def _seed_billing_rows(
    database_urls,
    tenant_a: UUID,
    tenant_b: UUID,
) -> tuple[UUID, UUID]:
    payment_a = uuid4()
    payment_b = uuid4()
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add_all(
                [
                    TenantBilling(
                        tenant_id=tenant_a,
                        plan_name="Plano A",
                        monthly_price=Decimal("100.00"),
                        due_day=5,
                        grace_days=5,
                    ),
                    TenantBilling(
                        tenant_id=tenant_b,
                        plan_name="Plano B",
                        monthly_price=Decimal("200.00"),
                        due_day=10,
                        grace_days=7,
                    ),
                    TenantPayment(
                        id=payment_a,
                        tenant_id=tenant_a,
                        amount=Decimal("100.00"),
                        paid_at=date(2026, 1, 5),
                        method="PIX",
                    ),
                    TenantPayment(
                        id=payment_b,
                        tenant_id=tenant_b,
                        amount=Decimal("200.00"),
                        paid_at=date(2026, 1, 10),
                        method="BOLETO",
                    ),
                ]
            )
            await session.commit()
    finally:
        await engine.dispose()
    return payment_a, payment_b


async def test_billing_routes_require_system_token(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"

    assert (await auth_client.get(SYSTEM_TENANTS)).status_code == 401
    assert (
        await auth_client.patch(
            base,
            json={
                "plan_name": "X",
                "monthly_price": "10.00",
                "due_day": 5,
                "grace_days": 5,
                "paid_until": None,
            },
        )
    ).status_code == 401
    assert (
        await auth_client.post(
            f"{base}/payments",
            json={
                "amount": "10.00",
                "paid_at": "2026-01-05",
                "paid_until": "2026-02-05",
                "method": "PIX",
            },
        )
    ).status_code == 401
    assert (await auth_client.get(f"{base}/payments")).status_code == 401
    assert (
        await auth_client.post(f"{base}/block", json={"reason": "Teste"})
    ).status_code == 401
    assert (await auth_client.post(f"{base}/unblock")).status_code == 401
    assert (await auth_client.post(f"{base}/cancel")).status_code == 401
    assert (await auth_client.post(f"{base}/reactivate")).status_code == 401


async def test_list_tenants_returns_default_billing_without_writing(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)

    response = await auth_client.get(SYSTEM_TENANTS, headers=_system(token))
    assert response.status_code == 200, response.text
    item = next(
        row
        for row in response.json()
        if row["id"] == str(tenant_users.tenant_id)
    )
    assert item["billing"] == {
        "plan_name": "",
        "monthly_price": "0.00",
        "due_day": 5,
        "closing_day": None,
        "grace_days": 5,
        "paid_until": None,
        "access_override_until": None,
        "contract_started_on": None,
        "contract_ends_on": None,
        "status": "ACTIVE",
        "blocked_at": None,
        "blocked_reason": None,
    }
    assert await _billing_row_count(database_urls, tenant_users.tenant_id) == 0


async def test_update_billing_settings_and_audit(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    today = datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()
    paid_until = today + timedelta(days=20)

    response = await auth_client.patch(
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing",
        headers=_mutation(token, "tenant.billing", tenant_users.tenant_id),
        json={
            "plan_name": "Plano Pro",
            "monthly_price": "299.90",
            "due_day": 10,
            "grace_days": 7,
            "paid_until": paid_until.isoformat(),
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["billing"]["plan_name"] == "Plano Pro"
    assert data["billing"]["monthly_price"] == "299.90"
    assert data["billing"]["due_day"] == 10
    assert data["billing"]["grace_days"] == 7
    assert data["billing"]["paid_until"] == paid_until.isoformat()
    assert data["billing"]["status"] == "ACTIVE"
    assert data["is_active"] is True

    is_active, billing = await _tenant_state(
        database_urls,
        tenant_users.tenant_id,
    )
    assert is_active is True
    assert billing is not None
    assert billing.plan_name == "Plano Pro"
    assert billing.monthly_price == Decimal("299.90")
    assert billing.due_day == 10
    assert billing.grace_days == 7
    assert billing.paid_until == paid_until
    assert billing.status.value == "ACTIVE"

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    audit = next(a for a in audits if a.action == "system.billing.update")
    assert audit.actor_user_id is None
    assert audit.actor_role == "SYSTEM"
    assert audit.details is not None
    assert audit.details["source"] == "system_admin"

    # Data paga além da carência leva ao bloqueio automático do acesso.
    late = today - timedelta(days=10)
    late_response = await auth_client.patch(
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing",
        headers=_mutation(token, "tenant.billing", tenant_users.tenant_id),
        json={
            "plan_name": "Plano Pro",
            "monthly_price": "299.90",
            "due_day": 10,
            "grace_days": 7,
            "paid_until": late.isoformat(),
        },
    )
    assert late_response.status_code == 200, late_response.text
    assert late_response.json()["billing"]["status"] == "BLOCKED"
    assert late_response.json()["is_active"] is False
    late_active, late_billing = await _tenant_state(
        database_urls,
        tenant_users.tenant_id,
    )
    assert late_active is False
    assert late_billing is not None
    assert late_billing.status.value == "BLOCKED"


async def test_record_payment_updates_billing_history_and_audit(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    owner = tenant_users.users[UserRole.OWNER]
    owner_token = await _tenant_login(auth_client, owner)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"
    today = datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()
    first_paid_at = today - timedelta(days=10)
    first_paid_until = today + timedelta(days=20)
    second_paid_at = today
    second_paid_until = today + timedelta(days=50)

    first = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": first_paid_at.isoformat(),
            "paid_until": first_paid_until.isoformat(),
            "method": "PIX",
            "reference": "tx-001",
            "notes": "Mensalidade de janeiro",
        },
    )
    assert first.status_code == 201, first.text
    first_data = first.json()
    assert first_data["tenant_id"] == str(tenant_users.tenant_id)
    assert first_data["amount"] == "199.90"
    assert first_data["paid_at"] == first_paid_at.isoformat()
    assert first_data["method"] == "PIX"
    assert first_data["reference"] == "tx-001"
    assert first_data["notes"] == "Mensalidade de janeiro"
    assert first_data["period_start"] == first_paid_until.isoformat()
    assert first_data["period_end"] == first_paid_until.isoformat()
    assert first_data["created_at"] is not None

    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.paid_until == first_paid_until
    assert billing.monthly_price == Decimal("0.00")
    assert billing.status.value == "ACTIVE"
    assert billing.blocked_at is None
    assert billing.blocked_reason is None

    second = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": second_paid_at.isoformat(),
            "paid_until": second_paid_until.isoformat(),
            "method": "BOLETO",
        },
    )
    assert second.status_code == 201, second.text
    second_data = second.json()
    assert second_data["period_start"] == (
        first_paid_until + timedelta(days=1)
    ).isoformat()
    assert second_data["period_end"] == second_paid_until.isoformat()

    retroactive = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": today.isoformat(),
            "paid_until": (first_paid_until - timedelta(days=1)).isoformat(),
            "method": "PIX",
        },
    )
    assert retroactive.status_code == 422
    assert "retroceder" in retroactive.json()["detail"]

    inverse_dates = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": (today + timedelta(days=30)).isoformat(),
            "paid_until": today.isoformat(),
            "method": "PIX",
        },
    )
    assert inverse_dates.status_code == 422
    assert "anterior" in inverse_dates.json()["detail"]

    history = await auth_client.get(f"{base}/payments", headers=_system(token))
    assert history.status_code == 200, history.text
    payments = history.json()
    assert [item["id"] for item in payments] == [
        second_data["id"],
        first_data["id"],
    ]
    assert all(item["amount"] == "199.90" for item in payments)

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    payment_audits = [
        a for a in audits if a.action == "system.billing.payment_recorded"
    ]
    assert len(payment_audits) == 2
    assert all(
        a.actor_role == "SYSTEM"
        and a.details is not None
        and a.details["source"] == "system_admin"
        and a.details["amount"] == "199.90"
        for a in payment_audits
    )

    # Tenant volta a ficar ativo do ponto de vista da autenticação do tenant.
    me = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {owner_token}"},
    )
    assert me.status_code == 200, me.text


async def test_historical_payment_does_not_activate_expired_coverage(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"

    paid = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "99.90",
            "paid_at": "2020-01-05",
            "paid_until": "2020-02-05",
            "method": "PIX",
        },
    )
    assert paid.status_code == 201, paid.text
    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status.value == "BLOCKED"
    assert billing.blocked_reason == "overdue"


async def test_billing_validations_and_not_found(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"
    missing = uuid4()

    invalid_price = await auth_client.patch(
        base,
        headers=_mutation(token, "tenant.billing", tenant_users.tenant_id),
        json={
            "plan_name": "X",
            "monthly_price": "-1.00",
            "due_day": 5,
            "grace_days": 5,
            "paid_until": None,
        },
    )
    assert invalid_price.status_code == 422

    invalid_due_day = await auth_client.patch(
        base,
        headers=_mutation(token, "tenant.billing", tenant_users.tenant_id),
        json={
            "plan_name": "X",
            "monthly_price": "10.00",
            "due_day": 32,
            "grace_days": 5,
            "paid_until": None,
        },
    )
    assert invalid_due_day.status_code == 422

    invalid_grace = await auth_client.patch(
        base,
        headers=_mutation(token, "tenant.billing", tenant_users.tenant_id),
        json={
            "plan_name": "X",
            "monthly_price": "10.00",
            "due_day": 5,
            "grace_days": 121,
            "paid_until": None,
        },
    )
    assert invalid_grace.status_code == 422

    zero_payment = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "0.00",
            "paid_at": "2026-01-05",
            "paid_until": "2026-02-05",
            "method": "PIX",
        },
    )
    assert zero_payment.status_code == 422

    invalid_method = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "10.00",
            "paid_at": "2026-01-05",
            "paid_until": "2026-02-05",
            "method": "CRYPTO",
        },
    )
    assert invalid_method.status_code == 422

    blank_reason = await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": "   "},
    )
    assert blank_reason.status_code == 422
    assert blank_reason.json()["detail"] == "Motivo do bloqueio é obrigatório"

    empty_reason = await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": ""},
    )
    assert empty_reason.status_code == 422

    for method, url, payload, action in (
        (
            "patch",
            f"{SYSTEM_TENANTS}/{missing}/billing",
            {
                "plan_name": "X",
                "monthly_price": "10.00",
                "due_day": 5,
                "grace_days": 5,
                "paid_until": None,
            },
            "tenant.billing",
        ),
        (
            "post",
            f"{SYSTEM_TENANTS}/{missing}/billing/payments",
            {
                "amount": "10.00",
                "paid_at": "2026-01-05",
                "paid_until": "2026-02-05",
                "method": "PIX",
            },
            "tenant.payment",
        ),
        (
            "get",
            f"{SYSTEM_TENANTS}/{missing}/billing/payments",
            None,
            None,
        ),
        (
            "post",
            f"{SYSTEM_TENANTS}/{missing}/billing/block",
            {"reason": "Teste"},
            "tenant.block",
        ),
        (
            "post",
            f"{SYSTEM_TENANTS}/{missing}/billing/unblock",
            None,
            "tenant.unblock",
        ),
        (
            "post",
            f"{SYSTEM_TENANTS}/{missing}/billing/cancel",
            None,
            "tenant.cancel",
        ),
        (
            "post",
            f"{SYSTEM_TENANTS}/{missing}/billing/reactivate",
            None,
            "tenant.reactivate",
        ),
    ):
        request_headers = (
            _system(token)
            if action is None
            else _mutation(token, action, missing)
        )
        response = await auth_client.request(
            method,
            url,
            headers=request_headers,
            json=payload,
        )
        assert response.status_code == 404, (method, url, response.text)
        assert response.json()["detail"] == "Empresa não encontrada"


async def test_block_and_unblock_tenant_with_audit(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"

    blocked = await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": "Inadimplência"},
    )
    assert blocked.status_code == 200, blocked.text
    blocked_data = blocked.json()
    assert blocked_data["is_active"] is False
    assert blocked_data["billing"]["status"] == "BLOCKED"
    assert blocked_data["billing"]["blocked_reason"] == "Inadimplência"
    assert blocked_data["billing"]["blocked_at"] is not None

    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status.value == "BLOCKED"
    assert billing.blocked_reason == "Inadimplência"
    assert billing.blocked_at is not None

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    audit = next(a for a in audits if a.action == "system.billing.blocked")
    assert audit.details is not None
    assert audit.details["source"] == "system_admin"
    assert audit.details["reason"] == "Inadimplência"

    unblocked = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(token, "tenant.unblock", tenant_users.tenant_id),
    )
    assert unblocked.status_code == 200, unblocked.text
    assert unblocked.json()["is_active"] is True
    assert unblocked.json()["billing"]["status"] == "ACTIVE"
    assert unblocked.json()["billing"]["blocked_reason"] is None
    assert unblocked.json()["billing"]["blocked_at"] is None

    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status.value == "ACTIVE"
    assert billing.blocked_at is None
    assert billing.blocked_reason is None

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    assert any(a.action == "system.billing.unblocked" for a in audits)

    # Registrar pagamento também desbloqueia o tenant.
    today = datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()
    paid_until = today + timedelta(days=30)
    await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": "Inadimplência"},
    )
    paid = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "99.90",
            "paid_at": today.isoformat(),
            "paid_until": paid_until.isoformat(),
            "method": "TRANSFER",
        },
    )
    assert paid.status_code == 201, paid.text
    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status.value == "ACTIVE"
    assert billing.blocked_at is None
    assert billing.blocked_reason is None
    assert billing.paid_until == paid_until


async def test_manual_override_unblock_and_cancel_rules(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"
    today = datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()
    override_until = today + timedelta(days=7)

    await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": "Inadimplência"},
    )
    past_override = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(token, "tenant.unblock", tenant_users.tenant_id),
        json={"access_override_until": (today - timedelta(days=1)).isoformat()},
    )
    assert past_override.status_code == 422
    assert "passado" in past_override.json()["detail"]

    unblocked = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(token, "tenant.unblock", tenant_users.tenant_id),
        json={"access_override_until": override_until.isoformat()},
    )
    assert unblocked.status_code == 200, unblocked.text
    assert (
        unblocked.json()["billing"]["access_override_until"]
        == override_until.isoformat()
    )
    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.access_override_until == override_until

    # Bloquear novamente limpa a liberação manual.
    await auth_client.post(
        f"{base}/block",
        headers=_mutation(token, "tenant.block", tenant_users.tenant_id),
        json={"reason": "Reincidência"},
    )
    _, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert billing is not None
    assert billing.access_override_until is None

    canceled = await auth_client.post(
        f"{base}/cancel",
        headers=_mutation(token, "tenant.cancel", tenant_users.tenant_id),
        json={"reason": "Encerramento"},
    )
    assert canceled.status_code == 200, canceled.text
    unblock_canceled = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(token, "tenant.unblock", tenant_users.tenant_id),
    )
    assert unblock_canceled.status_code == 422
    payment_canceled = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(token, "tenant.payment", tenant_users.tenant_id),
        json={
            "amount": "99.90",
            "paid_at": today.isoformat(),
            "paid_until": override_until.isoformat(),
            "method": "PIX",
        },
    )
    assert payment_canceled.status_code == 422
    assert "cancelado" in payment_canceled.json()["detail"]

    reactivated = await auth_client.post(
        f"{base}/reactivate",
        headers=_mutation(token, "tenant.reactivate", tenant_users.tenant_id),
        json={"access_override_until": override_until.isoformat()},
    )
    assert reactivated.status_code == 200, reactivated.text
    assert (
        reactivated.json()["billing"]["access_override_until"]
        == override_until.isoformat()
    )
    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status.value == "ACTIVE"
    assert billing.access_override_until == override_until


async def test_cancel_and_reactivate_tenant_with_audit(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/billing"

    canceled = await auth_client.post(
        f"{base}/cancel",
        headers=_mutation(token, "tenant.cancel", tenant_users.tenant_id),
        json={"reason": "Encerramento solicitado"},
    )
    assert canceled.status_code == 200, canceled.text
    canceled_data = canceled.json()
    assert canceled_data["is_active"] is False
    assert canceled_data["billing"]["status"] == "CANCELED"
    assert canceled_data["billing"]["blocked_reason"] == "Encerramento solicitado"
    assert canceled_data["billing"]["blocked_at"] is not None

    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status.value == "CANCELED"

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    audit = next(a for a in audits if a.action == "system.billing.canceled")
    assert audit.details is not None
    assert audit.details["source"] == "system_admin"

    reactivated = await auth_client.post(
        f"{base}/reactivate",
        headers=_mutation(token, "tenant.reactivate", tenant_users.tenant_id),
    )
    assert reactivated.status_code == 200, reactivated.text
    assert reactivated.json()["is_active"] is True
    assert reactivated.json()["billing"]["status"] == "ACTIVE"
    assert reactivated.json()["billing"]["blocked_reason"] is None
    assert reactivated.json()["billing"]["blocked_at"] is None

    active, billing = await _tenant_state(database_urls, tenant_users.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status.value == "ACTIVE"

    audits = await _audit_actions(database_urls, tenant_users.tenant_id)
    assert any(a.action == "system.billing.reactivated" for a in audits)

    # Cancelamento sem corpo é aceito e mantém motivo vazio.
    canceled_no_body = await auth_client.post(
        f"{base}/cancel",
        headers=_mutation(token, "tenant.cancel", tenant_users.tenant_id),
    )
    assert canceled_no_body.status_code == 200, canceled_no_body.text
    assert canceled_no_body.json()["billing"]["status"] == "CANCELED"
    assert canceled_no_body.json()["billing"]["blocked_reason"] is None


async def test_billing_tables_rls_isolate_tenants(
    app_session: AsyncSession,
    seeded,
    database_urls,
) -> None:
    payment_a, payment_b = await _seed_billing_rows(
        database_urls,
        seeded.tenant_a,
        seeded.tenant_b,
    )

    await set_tenant_context(app_session, seeded.tenant_a)
    billing_rows = (
        await app_session.scalars(select(TenantBilling))
    ).all()
    assert [row.tenant_id for row in billing_rows] == [seeded.tenant_a]

    payment_rows = (
        await app_session.scalars(select(TenantPayment))
    ).all()
    assert [row.id for row in payment_rows] == [payment_a]

    explicit_other_billing = await app_session.get(
        TenantBilling,
        seeded.tenant_b,
    )
    assert explicit_other_billing is None
    explicit_other_payment = await app_session.scalar(
        select(TenantPayment).where(TenantPayment.id == payment_b)
    )
    assert explicit_other_payment is None
    await app_session.rollback()

    await set_tenant_context(app_session, seeded.tenant_a)
    updated = await app_session.execute(
        text(
            "UPDATE tenant_billing SET plan_name = :plan_name "
            "WHERE tenant_id = :tenant_id"
        ),
        {"plan_name": "Hack", "tenant_id": seeded.tenant_b},
    )
    deleted = await app_session.execute(
        text("DELETE FROM tenant_payments WHERE tenant_id = :tenant_id"),
        {"tenant_id": seeded.tenant_b},
    )
    assert updated.rowcount == 0
    assert deleted.rowcount == 0
    await app_session.rollback()

    await set_tenant_context(app_session, seeded.tenant_a)
    with pytest.raises(DBAPIError):
        await app_session.execute(
            text("INSERT INTO tenant_billing (tenant_id) VALUES (:tenant_id)"),
            {"tenant_id": seeded.tenant_b},
        )
    await app_session.rollback()

    await set_tenant_context(app_session, seeded.tenant_a)
    with pytest.raises(DBAPIError):
        await app_session.execute(
            text(
                "INSERT INTO tenant_payments "
                "(tenant_id, amount, paid_at, method) "
                "VALUES (:tenant_id, 10.00, CURRENT_DATE, 'PIX')"
            ),
            {"tenant_id": seeded.tenant_b},
        )
    await app_session.rollback()

    await set_tenant_context(app_session, seeded.tenant_a)
    with pytest.raises(DBAPIError):
        await app_session.execute(
            text(
                "UPDATE tenant_billing SET tenant_id = :tenant_b "
                "WHERE tenant_id = :tenant_a"
            ),
            {"tenant_a": seeded.tenant_a, "tenant_b": seeded.tenant_b},
        )
    await app_session.rollback()

    assert (await app_session.scalars(select(TenantBilling))).all() == []
    assert (await app_session.scalars(select(TenantPayment))).all() == []
    await app_session.rollback()

    await app_session.execute(
        text("SELECT set_config('app.current_tenant_id', 'not-a-uuid', true)")
    )
    with pytest.raises(DBAPIError):
        await app_session.execute(select(TenantBilling))
    with pytest.raises(DBAPIError):
        await app_session.execute(select(TenantPayment))
    await app_session.rollback()
