"""Segurança de configurações do tenant: RBAC OWNER, auditoria e corrida de caixa."""

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import (
    AuditLog,
    CashRegisterSession,
    CashSessionStatus,
    TenantSettings,
    UserRole,
)
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

LOGIN = "/api/v1/auth/login"
SETTINGS = "/api/v1/tenants/settings"
ACCOUNTS = "/api/v1/finance/accounts"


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


async def _audit_records(database_urls, tenant_id):
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    query = select(
        AuditLog.action,
        AuditLog.details,
        AuditLog.actor_user_id,
        AuditLog.actor_role,
        AuditLog.resource_id,
        AuditLog.resource_type,
    ).where(AuditLog.tenant_id == tenant_id)
    try:
        async with factory() as session:
            rows = (await session.execute(query)).all()
    finally:
        await engine.dispose()
    return list(rows)


async def test_admin_cannot_change_owner_only_tenant_settings(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])

    forbidden_payloads = (
        {"fiscal_enabled": True},
        {"fiscal_provider": "focus"},
        {"fiscal_municipality": "São Paulo"},
        {"fiscal_service_code": "123"},
        {"fiscal_email": "fiscal@example.com"},
        {"cash_register_enabled": True},
        {"enable_tithe_and_offering": True},
        {"tithe_percentage": "5.00"},
        {"offering_amount": "50.00"},
        {"default_commission_percentage": "30.00"},
        {"default_commission_base": "NET"},
        {"ai_fallback_model": "modelo-fallback"},
    )
    for payload in forbidden_payloads:
        response = await auth_client.patch(
            SETTINGS,
            headers=_auth(admin_token),
            json=payload,
        )
        assert response.status_code == 403, (payload, response.text)

    current = await auth_client.get(SETTINGS, headers=_auth(owner_token))
    assert current.status_code == 200
    data = current.json()
    assert data["fiscal_enabled"] is False
    assert data["fiscal_provider"] == "mock"
    assert data["fiscal_municipality"] is None
    assert data["fiscal_service_code"] is None
    assert data["fiscal_email"] is None
    assert data["cash_register_enabled"] is False
    assert data["enable_tithe_and_offering"] is False
    assert data["tithe_percentage"] == "10.00"
    assert data["offering_amount"] == "0.00"
    assert data["default_commission_percentage"] is None
    assert data["default_commission_base"] == "GROSS"
    assert data["ai_fallback_model"] is None

    allowed = await auth_client.patch(
        SETTINGS,
        headers=_auth(admin_token),
        json={
            "theme_primary_color": "#123456",
            "agent_name": "Agente Admin",
        },
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["theme_primary_color"] == "#123456"

    owner_update = await auth_client.patch(
        SETTINGS,
        headers=_auth(owner_token),
        json={
            "fiscal_enabled": True,
            "fiscal_provider": "focus",
            "cash_register_enabled": True,
            "enable_tithe_and_offering": True,
            "tithe_percentage": "5.00",
            "offering_amount": "50.00",
            "default_commission_percentage": "30.00",
            "default_commission_base": "NET",
            "ai_fallback_model": "modelo-fallback",
        },
    )
    assert owner_update.status_code == 200, owner_update.text
    updated = owner_update.json()
    assert updated["fiscal_enabled"] is True
    assert updated["fiscal_provider"] == "focus"
    assert updated["cash_register_enabled"] is True
    assert updated["tithe_percentage"] == "5.00"
    assert updated["offering_amount"] == "50.00"
    assert updated["default_commission_percentage"] == "30.00"
    assert updated["default_commission_base"] == "NET"
    assert updated["ai_fallback_model"] == "modelo-fallback"


async def test_tenant_settings_updates_are_audited_without_secrets(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    owner_token = await _login(auth_client, owner)
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])
    secret = "gsk_segredo_de_teste_0123456789"

    updated = await auth_client.patch(
        SETTINGS,
        headers=_auth(owner_token),
        json={
            "theme_primary_color": "#0ea5e9",
            "ai_api_key": secret,
        },
    )
    assert updated.status_code == 200, updated.text

    admin_update = await auth_client.patch(
        SETTINGS,
        headers=_auth(admin_token),
        json={"agent_name": "Bia Admin"},
    )
    assert admin_update.status_code == 200, admin_update.text

    rows = await _audit_records(database_urls, tenant_users.tenant_id)
    settings_rows = [
        row for row in rows if row.action == "tenant.settings.update"
    ]
    assert len(settings_rows) == 2
    owner_row = next(
        row for row in settings_rows if row.actor_role == UserRole.OWNER.value
    )
    assert owner_row.actor_user_id == owner.user_id
    assert owner_row.resource_type == "tenant_settings"
    assert owner_row.resource_id == str(tenant_users.tenant_id)
    details = dict(owner_row.details or {})
    changed_fields = list(details["changed_fields"])
    assert "theme_primary_color" in changed_fields
    assert "ai_api_key" in changed_fields
    serialized = json.dumps(details)
    assert secret not in serialized
    admin_row = next(
        row for row in settings_rows if row.actor_role == UserRole.ADMIN.value
    )
    assert list(dict(admin_row.details or {})["changed_fields"]) == [
        "agent_name"
    ]


async def test_cash_register_disable_waits_for_concurrent_open(
    auth_client,
    tenant_users,
    app_engine,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    enabled = await auth_client.patch(
        SETTINGS,
        headers=_auth(owner_token),
        json={"cash_register_enabled": True},
    )
    assert enabled.status_code == 200, enabled.text

    account = await auth_client.post(
        ACCOUNTS,
        headers=_auth(owner_token),
        json={
            "name": f"Caixa {uuid4().hex[:6]}",
            "type": "CASH",
            "initial_balance": "0.00",
        },
    )
    assert account.status_code == 201, account.text
    account_id = UUID(account.json()["id"])

    factory = create_session_factory(app_engine)
    async with factory() as blocker:
        await set_tenant_context(blocker, tenant_users.tenant_id)
        current = await blocker.get(TenantSettings, tenant_users.tenant_id)
        assert current is not None
        assert current.cash_register_enabled is True
        # O SELECT acima mantém ACCESS SHARE em tenant_settings até o commit,
        # simulando a leitura inicial de open_cash_session em andamento.
        task = asyncio.create_task(
            auth_client.patch(
                SETTINGS,
                headers=_auth(owner_token),
                json={"cash_register_enabled": False},
            )
        )
        await asyncio.sleep(0.3)
        assert not task.done(), (
            "PATCH deveria aguardar a transação concorrente de abertura de caixa"
        )
        blocker.add(
            CashRegisterSession(
                tenant_id=tenant_users.tenant_id,
                account_id=account_id,
                status=CashSessionStatus.OPEN,
                opening_amount=Decimal("0.00"),
                opened_at=datetime.now(UTC),
            )
        )
        await blocker.commit()

    response = await asyncio.wait_for(task, timeout=10)
    assert response.status_code == 422, response.text
    assert "Feche os caixas abertos" in response.json()["detail"]

    after = await auth_client.get(SETTINGS, headers=_auth(owner_token))
    assert after.status_code == 200
    assert after.json()["cash_register_enabled"] is True
