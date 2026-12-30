"""Worker de créditos de aniversário percorrendo todos os tenants."""

from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, UserRole
from app.workers.birthday_credits import run_all
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
LOGIN = "/api/v1/auth/login"
CLIENTS = "/api/v1/clients"
SETTINGS = "/api/v1/tenants/settings"
CREDITS = "/api/v1/ai/birthday-credits"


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
    assert response.status_code == 200
    return response.json()["access_token"]


async def test_worker_creates_credits_for_all_tenants(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    settings_response = await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={"birthday_credit_amount": "20.00"},
    )
    assert settings_response.status_code == 200
    client = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Aniversariante Worker {uuid4().hex[:6]}",
            "phone": f"119{uuid4().int % 10**8:08d}",
            "birth_date": (TODAY + timedelta(days=1))
            .replace(year=1990)
            .isoformat(),
        },
    )
    assert client.status_code == 201, client.text

    monkeypatch.setattr(
        settings,
        "migration_database_url",
        database_urls["owner"],
    )
    monkeypatch.setattr(
        settings,
        "database_url",
        database_urls["app"],
    )

    result = await run_all()

    assert result.errors == 0
    assert result.tenants >= 1
    assert result.created >= 1

    credits = await auth_client.get(
        CREDITS,
        headers=_auth(token),
        params={"year": str(TODAY.year)},
    )
    assert credits.status_code == 200
    assert any(
        item["client_id"] == client.json()["id"]
        for item in credits.json()
    )

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as audit_session:
            audit = await audit_session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "system.birthday_credits.run",
                )
            )
            assert audit is not None
            assert audit.actor_user_id is None
            assert audit.actor_role == "SYSTEM"
            assert audit.resource_type == "client_credit"
            assert audit.ip_address is None
            details = dict(audit.details or {})
            assert details["created"] >= 1
            assert details["year"] == str(TODAY.year)
            assert details["source"] == "scheduler"
            assert "total_amount" in details
    finally:
        await engine.dispose()
