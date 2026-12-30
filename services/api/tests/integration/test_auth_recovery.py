"""Recuperação de senha e convite de colaborador por e-mail."""

from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, UserRole
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

LOGIN = "/api/v1/auth/login"
FORGOT = "/api/v1/auth/forgot-password"
RESET = "/api/v1/auth/reset-password"
ACCEPT = "/api/v1/auth/accept-invite"
USERS = "/api/v1/users"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _login(auth_client, *, slug: str, email: str, password: str):
    return await auth_client.post(
        LOGIN,
        json={"tenant_slug": slug, "email": email, "password": password},
    )


async def _owner_token(auth_client, tenant_users) -> str:
    owner = tenant_users.users[UserRole.OWNER]
    response = await _login(
        auth_client,
        slug=tenant_users.tenant_slug,
        email=owner.email,
        password=owner.password,
    )
    assert response.status_code == 200
    return response.json()["access_token"]


async def test_forgot_password_resets_and_revokes_old_password(
    auth_client,
    tenant_users,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    requested = await auth_client.post(
        FORGOT,
        json={"tenant_slug": tenant_users.tenant_slug, "email": owner.email},
    )
    assert requested.status_code == 202
    assert "Se o e-mail existir" in requested.json()["message"]

    keys = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:password_reset:*"
    )
    assert len(keys) == 1
    token = keys[0].rsplit(":", 1)[-1]

    reset = await auth_client.post(
        RESET,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": token,
            "new_password": "nova-senha-123",
        },
    )
    assert reset.status_code == 204, reset.text

    old = await _login(
        auth_client,
        slug=tenant_users.tenant_slug,
        email=owner.email,
        password=owner.password,
    )
    assert old.status_code == 401

    new = await _login(
        auth_client,
        slug=tenant_users.tenant_slug,
        email=owner.email,
        password="nova-senha-123",
    )
    assert new.status_code == 200

    reused = await auth_client.post(
        RESET,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": token,
            "new_password": "outra-senha-123",
        },
    )
    assert reused.status_code == 400

    unknown = await auth_client.post(
        FORGOT,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "email": f"nao-existe-{uuid4().hex[:6]}@example.com",
        },
    )
    assert unknown.status_code == 202


async def test_invite_creates_user_with_initial_password(
    auth_client,
    tenant_users,
    test_redis,
) -> None:
    token = await _owner_token(auth_client, tenant_users)
    email = f"convidado-{uuid4().hex[:8]}@example.com"
    invited = await auth_client.post(
        f"{USERS}/invite",
        headers=_auth(token),
        json={
            "full_name": "Convidado Teste",
            "email": email,
            "role": "COLLABORATOR",
            "commission_percentage": "35.00",
            "commission_base": "GROSS",
        },
    )
    assert invited.status_code == 201, invited.text

    keys = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:invite:*"
    )
    assert len(keys) == 1
    invite_token = keys[0].rsplit(":", 1)[-1]

    forgot = await auth_client.post(
        FORGOT,
        json={"tenant_slug": tenant_users.tenant_slug, "email": email},
    )
    assert forgot.status_code == 202
    reset_keys = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:password_reset:*"
    )
    assert len(reset_keys) == 1
    reset_token = reset_keys[0].rsplit(":", 1)[-1]

    accepted = await auth_client.post(
        ACCEPT,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": invite_token,
            "new_password": "convite-123",
        },
    )
    assert accepted.status_code == 204, accepted.text

    sibling_reset = await auth_client.post(
        RESET,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": reset_token,
            "new_password": "outra-senha-123",
        },
    )
    assert sibling_reset.status_code == 400

    login = await _login(
        auth_client,
        slug=tenant_users.tenant_slug,
        email=email,
        password="convite-123",
    )
    assert login.status_code == 200

    collaborator_token = await _login(
        auth_client,
        slug=tenant_users.tenant_slug,
        email=tenant_users.users[UserRole.COLLABORATOR].email,
        password=tenant_users.users[UserRole.COLLABORATOR].password,
    )
    forbidden = await auth_client.post(
        f"{USERS}/invite",
        headers=_auth(collaborator_token.json()["access_token"]),
        json={
            "full_name": "Sem Permissão",
            "email": f"negado-{uuid4().hex[:8]}@example.com",
            "role": "COLLABORATOR",
        },
    )
    assert forbidden.status_code == 403


async def _audit_rows(
    database_urls: dict[str, str],
    tenant_id: UUID,
    action: str,
) -> list[AuditLog]:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            rows = (
                await session.scalars(
                    select(AuditLog)
                    .where(
                        AuditLog.tenant_id == tenant_id,
                        AuditLog.action == action,
                    )
                    .order_by(AuditLog.created_at)
                )
            ).all()
            return list(rows)
    finally:
        await engine.dispose()


async def test_password_reset_is_audited_and_ignores_spoofed_forwarded_ip(
    auth_client,
    tenant_users,
    database_urls,
    test_redis,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "")
    owner = tenant_users.users[UserRole.OWNER]
    requested = await auth_client.post(
        FORGOT,
        headers={"X-Forwarded-For": "203.0.113.99"},
        json={"tenant_slug": tenant_users.tenant_slug, "email": owner.email},
    )
    assert requested.status_code == 202
    keys = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:password_reset:*"
    )
    token = keys[0].rsplit(":", 1)[-1]

    reset = await auth_client.post(
        RESET,
        headers={"X-Forwarded-For": "203.0.113.100"},
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": token,
            "new_password": "senha-auditada-123",
        },
    )
    assert reset.status_code == 204, reset.text

    audits = await _audit_rows(
        database_urls,
        tenant_users.tenant_id,
        "auth.password_reset",
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit.actor_user_id == owner.user_id
    assert audit.actor_role == "OWNER"
    assert audit.resource_type == "user"
    assert audit.resource_id == str(owner.user_id)
    assert audit.ip_address == "127.0.0.1"


async def test_invite_acceptance_is_audited(
    auth_client,
    tenant_users,
    database_urls,
    test_redis,
) -> None:
    owner_token = await _owner_token(auth_client, tenant_users)
    email = f"auditado-{uuid4().hex[:8]}@example.com"
    invited = await auth_client.post(
        f"{USERS}/invite",
        headers=_auth(owner_token),
        json={
            "full_name": "Convidado Auditado",
            "email": email,
            "role": "COLLABORATOR",
            "commission_percentage": "35.00",
            "commission_base": "GROSS",
        },
    )
    assert invited.status_code == 201, invited.text
    invited_id = UUID(invited.json()["id"])
    keys = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:invite:*"
    )
    invite_token = keys[0].rsplit(":", 1)[-1]

    accepted = await auth_client.post(
        ACCEPT,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": invite_token,
            "new_password": "convite-auditado-123",
        },
    )
    assert accepted.status_code == 204, accepted.text

    audits = await _audit_rows(
        database_urls,
        tenant_users.tenant_id,
        "auth.invite_accepted",
    )
    assert len(audits) == 1
    assert audits[0].actor_user_id == invited_id
    assert audits[0].actor_role == "COLLABORATOR"
    assert audits[0].resource_id == str(invited_id)
    assert audits[0].ip_address == "127.0.0.1"


async def test_forgot_password_and_reset_are_rate_limited(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    monkeypatch.setattr(settings, "auth_forgot_password_max_requests", 2)
    monkeypatch.setattr(settings, "auth_forgot_password_ip_max_requests", 100)
    forgot_payload = {
        "tenant_slug": tenant_users.tenant_slug,
        "email": owner.email,
    }
    for _ in range(2):
        response = await auth_client.post(FORGOT, json=forgot_payload)
        assert response.status_code == 202
    limited = await auth_client.post(FORGOT, json=forgot_payload)
    assert limited.status_code == 429
    assert limited.json() == {
        "detail": "Muitas solicitações. Tente novamente em instantes."
    }

    monkeypatch.setattr(settings, "auth_password_reset_max_attempts", 2)
    reset_payload = {
        "tenant_slug": tenant_users.tenant_slug,
        "token": "token-invalido-123",
        "new_password": "senha-nova-123",
    }
    for _ in range(2):
        response = await auth_client.post(RESET, json=reset_payload)
        assert response.status_code == 400
    limited_reset = await auth_client.post(RESET, json=reset_payload)
    assert limited_reset.status_code == 429


async def test_new_reset_token_invalidates_previous_one(
    auth_client,
    tenant_users,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    first = await auth_client.post(
        FORGOT,
        json={"tenant_slug": tenant_users.tenant_slug, "email": owner.email},
    )
    assert first.status_code == 202
    keys_first = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:password_reset:*"
    )
    assert len(keys_first) == 1
    first_token = keys_first[0].rsplit(":", 1)[-1]

    second = await auth_client.post(
        FORGOT,
        json={"tenant_slug": tenant_users.tenant_slug, "email": owner.email},
    )
    assert second.status_code == 202
    keys_second = await test_redis.keys(
        f"tenant:{tenant_users.tenant_id}:auth:password_reset:*"
    )
    assert len(keys_second) == 1
    second_token = keys_second[0].rsplit(":", 1)[-1]
    assert first_token != second_token

    old = await auth_client.post(
        RESET,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": first_token,
            "new_password": "senha-antiga-token",
        },
    )
    assert old.status_code == 400

    current = await auth_client.post(
        RESET,
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "token": second_token,
            "new_password": "senha-nova-token",
        },
    )
    assert current.status_code == 204
