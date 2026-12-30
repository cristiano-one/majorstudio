"""Console master: senha master, perfis de negócio e bloqueio clínico."""

import asyncio
from uuid import uuid4

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, UserRole
from sqlalchemy import select

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

SYSTEM_LOGIN = "/api/v1/system/login"
SYSTEM_TENANTS = "/api/v1/system/tenants"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
CLIENTS = "/api/v1/clients"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _system(token: str) -> dict[str, str]:
    return {"X-System-Token": token}


async def _tenant_login(auth_client, user) -> str:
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


async def _system_token(auth_client, password: str = "master-test-123"):
    response = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": password},
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


async def test_system_admin_requires_master_password(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")

    wrong = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "senha-errada"},
    )
    assert wrong.status_code == 401

    token = await _system_token(auth_client)
    no_header = await auth_client.get(SYSTEM_TENANTS)
    assert no_header.status_code == 401

    listed = await auth_client.get(
        SYSTEM_TENANTS,
        headers=_system(token),
    )
    assert listed.status_code == 200
    assert any(
        item["id"] == str(tenant_users.tenant_id) for item in listed.json()
    )

    logout = await auth_client.post(
        "/api/v1/system/logout",
        headers=_system(token),
    )
    assert logout.status_code == 204

    expired = await auth_client.get(
        SYSTEM_TENANTS,
        headers=_system(token),
    )
    assert expired.status_code == 401


async def test_profile_controls_medical_records(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    system_token = await _system_token(auth_client)
    owner = tenant_users.users[UserRole.OWNER]
    owner_token = await _tenant_login(auth_client, owner)

    me = await auth_client.get(ME, headers=_auth(owner_token))
    assert me.status_code == 200
    assert me.json()["business_profile"] == "AESTHETICS"

    changed = await auth_client.patch(
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/profile",
        headers={
            **_system(system_token),
            **system_step_up_header(
                "tenant.profile",
                tenant_users.tenant_id,
            ),
        },
        json={"business_profile": "SALON"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["business_profile"] == "SALON"

    me_salon = await auth_client.get(ME, headers=_auth(owner_token))
    assert me_salon.json()["business_profile"] == "SALON"

    client = await auth_client.post(
        CLIENTS,
        headers=_auth(owner_token),
        json={
            "full_name": f"Cliente Salão {uuid4().hex[:5]}",
            "phone": f"119{uuid4().int % 10**8:08d}",
        },
    )
    assert client.status_code == 201
    client_id = client.json()["id"]

    blocked = await auth_client.post(
        f"{CLIENTS}/{client_id}/records",
        headers=_auth(owner_token),
        json={"title": "Anamnese", "notes": "Teste"},
    )
    assert blocked.status_code == 403

    listing = await auth_client.get(
        f"{CLIENTS}/{client_id}/records",
        headers=_auth(owner_token),
    )
    assert listing.status_code == 200
    assert listing.json() == []

    back = await auth_client.patch(
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/profile",
        headers={
            **_system(system_token),
            **system_step_up_header(
                "tenant.profile",
                tenant_users.tenant_id,
            ),
        },
        json={"business_profile": "AESTHETICS"},
    )
    assert back.status_code == 200

    allowed = await auth_client.post(
        f"{CLIENTS}/{client_id}/records",
        headers=_auth(owner_token),
        json={"title": "Anamnese", "notes": "Teste"},
    )
    assert allowed.status_code == 201, allowed.text


async def test_system_admin_is_disabled_without_password(
    auth_client,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "")
    response = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "qualquer"},
    )
    assert response.status_code == 503


async def test_master_login_rate_limit_ignores_spoofed_forwarded_for(
    auth_client,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    monkeypatch.setattr(settings, "trusted_proxies", "")

    for index in range(10):
        response = await auth_client.post(
            SYSTEM_LOGIN,
            headers={"X-Forwarded-For": f"203.0.113.{index + 1}"},
            json={"password": "senha-errada"},
        )
        assert response.status_code == 401

    blocked = await auth_client.post(
        SYSTEM_LOGIN,
        headers={"X-Forwarded-For": "203.0.113.250"},
        json={"password": "master-test-123"},
    )
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After") is not None


async def test_master_login_attempt_limit_is_atomic_under_concurrency(
    auth_client,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")

    responses = await asyncio.gather(
        *[
            auth_client.post(
                SYSTEM_LOGIN,
                json={"password": f"senha-errada-{index}"},
            )
            for index in range(15)
        ]
    )
    statuses = [response.status_code for response in responses]

    assert statuses.count(401) == 10
    assert statuses.count(429) == 5


async def test_master_password_rotation_invalidates_console_sessions(
    auth_client,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    token = await _system_token(auth_client)

    monkeypatch.setattr(settings, "system_admin_password", "nova-master-456")
    old = await auth_client.get(SYSTEM_TENANTS, headers=_system(token))
    assert old.status_code == 401

    new_token = await _system_token(auth_client, "nova-master-456")
    listed = await auth_client.get(SYSTEM_TENANTS, headers=_system(new_token))
    assert listed.status_code == 200

    monkeypatch.setattr(settings, "system_admin_password", "")
    cleared = await auth_client.get(SYSTEM_TENANTS, headers=_system(new_token))
    assert cleared.status_code == 401


@pytest.mark.parametrize(
    ("method", "suffix", "payload"),
    [
        ("patch", "/profile", {"business_profile": "SALON"}),
        (
            "patch",
            "/billing",
            {
                "plan_name": "Plano",
                "monthly_price": "10.00",
                "due_day": 5,
                "grace_days": 5,
                "paid_until": None,
            },
        ),
        (
            "post",
            "/billing/payments",
            {
                "amount": "10.00",
                "paid_at": "2026-01-05",
                "paid_until": "2026-02-05",
                "method": "PIX",
            },
        ),
        ("post", "/billing/block", {"reason": "Teste"}),
        ("post", "/billing/unblock", None),
        ("post", "/billing/cancel", None),
        ("post", "/billing/reactivate", None),
    ],
)
async def test_all_console_mutations_require_step_up_header(
    auth_client,
    tenant_users,
    monkeypatch,
    method: str,
    suffix: str,
    payload: dict[str, object] | None,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    system_token = await _system_token(auth_client)
    response = await auth_client.request(
        method,
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}{suffix}",
        headers=_system(system_token),
        json=payload,
    )
    assert response.status_code == 403, response.text
    assert response.json() == {
        "detail": "Token de autorização inválido ou expirado"
    }


async def test_step_up_token_is_single_use_and_bound_to_action_and_tenant(
    auth_client,
    tenant_users,
    database_urls,
    test_redis,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    system_token = await _system_token(auth_client)
    tenant_id = tenant_users.tenant_id
    url = f"{SYSTEM_TENANTS}/{tenant_id}/profile"

    listed = await auth_client.get(SYSTEM_TENANTS, headers=_system(system_token))
    assert listed.status_code == 200

    wrong_action = await auth_client.patch(
        url,
        headers={
            **_system(system_token),
            **system_step_up_header("tenant.billing", tenant_id),
        },
        json={"business_profile": "SALON"},
    )
    assert wrong_action.status_code == 403
    assert wrong_action.json() == {
        "detail": "Token de autorização inválido ou expirado"
    }

    wrong_tenant = await auth_client.patch(
        url,
        headers={
            **_system(system_token),
            **system_step_up_header("tenant.profile", uuid4()),
        },
        json={"business_profile": "SALON"},
    )
    assert wrong_tenant.status_code == 403
    assert wrong_tenant.json() == {
        "detail": "Token de autorização inválido ou expirado"
    }

    no_session = await auth_client.patch(
        url,
        headers=system_step_up_header("tenant.profile", tenant_id),
        json={"business_profile": "SALON"},
    )
    assert no_session.status_code == 401

    step_up_headers = system_step_up_header("tenant.profile", tenant_id)
    token = str(step_up_headers["X-System-Step-Up-Token"])
    allowed = await auth_client.patch(
        url,
        headers={**_system(system_token), **step_up_headers},
        json={"business_profile": "SALON"},
    )
    assert allowed.status_code == 200, allowed.text
    assert allowed.json()["business_profile"] == "SALON"

    replay = await auth_client.patch(
        url,
        headers={**_system(system_token), **step_up_headers},
        json={"business_profile": "AESTHETICS"},
    )
    assert replay.status_code == 403
    assert replay.json() == {
        "detail": "Token de autorização inválido ou expirado"
    }

    listed_after = await auth_client.get(SYSTEM_TENANTS, headers=_system(system_token))
    assert listed_after.status_code == 200
    row = next(
        item
        for item in listed_after.json()
        if item["id"] == str(tenant_id)
    )
    assert row["business_profile"] == "SALON"

    keys = [str(key) for key in await test_redis.keys("system:step_up:*")]
    assert keys
    assert all(key.startswith("system:step_up:") for key in keys)
    assert token not in keys
    for key in keys:
        assert await test_redis.get(key) == "1"

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            audits = (
                await session.scalars(
                    select(AuditLog).where(
                        AuditLog.tenant_id == tenant_id,
                        AuditLog.action == "system.tenant.profile",
                    )
                )
            ).all()
    finally:
        await engine.dispose()
    assert audits
    for audit in audits:
        assert token not in str(audit.details)
        assert token not in str(audit.resource_id)
