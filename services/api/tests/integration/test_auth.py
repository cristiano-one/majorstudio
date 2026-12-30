"""Testes de autenticação, rotação e revogação de sessão (Zero-Leak)."""

import asyncio

import pytest
from app.core.auth.security import (
    TokenType,
    create_access_token,
    create_refresh_token,
    decode_token,
    refresh_key,
    refresh_reuse_key,
    revoked_at_key,
)
from app.core.auth.service import revoke_all_sessions
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import Tenant
from sqlalchemy import text

pytestmark = [pytest.mark.security, pytest.mark.integration]

LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
LOGOUT = "/api/v1/auth/logout"
ME = "/api/v1/auth/me"


def _login_payload(auth_user) -> dict[str, str]:
    return {
        "tenant_slug": auth_user.tenant_slug,
        "email": auth_user.email,
        "password": auth_user.password,
    }


async def _login(auth_client, auth_user) -> dict[str, str]:
    response = await auth_client.post(LOGIN, json=_login_payload(auth_user))
    assert response.status_code == 200
    return response.json()


async def test_login_returns_token_pair(auth_client, auth_user, test_redis) -> None:
    response = await auth_client.post(LOGIN, json=_login_payload(auth_user))

    assert response.status_code == 200
    data = response.json()
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == settings.jwt_access_token_expire_minutes * 60
    assert data["access_token"]
    assert data["refresh_token"]

    keys = await test_redis.keys("*")
    assert keys
    assert all(key.startswith(f"tenant:{auth_user.tenant_id}:") for key in keys)


async def test_login_response_has_only_public_fields(auth_client, auth_user) -> None:
    tokens = await _login(auth_client, auth_user)

    assert set(tokens) == {"access_token", "refresh_token", "token_type", "expires_in"}


async def test_login_with_wrong_password_returns_generic_401(
    auth_client,
    auth_user,
) -> None:
    payload = _login_payload(auth_user) | {"password": "senha-errada"}
    response = await auth_client.post(LOGIN, json=payload)

    assert response.status_code == 401
    assert response.json() == {"detail": "Credenciais inválidas"}


async def test_login_with_unknown_tenant_returns_generic_401(
    auth_client,
    auth_user,
) -> None:
    payload = _login_payload(auth_user) | {"tenant_slug": "tenant-inexistente"}
    response = await auth_client.post(LOGIN, json=payload)

    assert response.status_code == 401
    assert response.json() == {"detail": "Credenciais inválidas"}


async def test_login_does_not_cross_tenant(
    auth_client,
    auth_user,
    database_urls,
) -> None:
    other_slug = f"outra-clinica-{auth_user.tenant_slug[-8:]}"
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    async with factory() as session:
        session.add(Tenant(name="Outra Clínica", slug=other_slug))
        await session.commit()
    await engine.dispose()

    payload = _login_payload(auth_user) | {"tenant_slug": other_slug}
    response = await auth_client.post(LOGIN, json=payload)

    assert response.status_code == 401


async def test_me_returns_current_user(auth_client, auth_user) -> None:
    tokens = await _login(auth_client, auth_user)

    response = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == str(auth_user.user_id)
    assert data["tenant_id"] == str(auth_user.tenant_id)
    assert data["email"] == auth_user.email
    assert data["role"] == auth_user.role.value


async def test_me_without_token_returns_401(auth_client) -> None:
    response = await auth_client.get(ME)

    assert response.status_code == 401


async def test_logout_revokes_access_and_refresh(auth_client, auth_user) -> None:
    tokens = await _login(auth_client, auth_user)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    logout = await auth_client.post(
        LOGOUT,
        headers=headers,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 204

    me = await auth_client.get(ME, headers=headers)
    assert me.status_code == 401

    refresh = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refresh.status_code == 401


async def test_logout_invalidates_grace_pair(auth_client, auth_user) -> None:
    tokens = await _login(auth_client, auth_user)
    refreshed = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    pair = refreshed.json()

    logout = await auth_client.post(
        LOGOUT,
        headers={"Authorization": f"Bearer {pair['access_token']}"},
        json={"refresh_token": pair["refresh_token"]},
    )
    assert logout.status_code == 204

    reuse = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reuse.status_code == 401


async def test_refresh_reuse_within_grace_keeps_session(
    auth_client,
    auth_user,
) -> None:
    tokens = await _login(auth_client, auth_user)

    first = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert first.status_code == 200
    first_pair = first.json()

    second = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert second.status_code == 200
    assert second.json() == first_pair

    me = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {first_pair['access_token']}"},
    )
    assert me.status_code == 200


async def test_concurrent_refresh_does_not_revoke_session(
    auth_client,
    auth_user,
) -> None:
    tokens = await _login(auth_client, auth_user)

    responses = await asyncio.gather(
        auth_client.post(
            REFRESH,
            json={"refresh_token": tokens["refresh_token"]},
        ),
        auth_client.post(
            REFRESH,
            json={"refresh_token": tokens["refresh_token"]},
        ),
    )

    assert [response.status_code for response in responses] == [200, 200]
    first, second = (response.json() for response in responses)
    assert first == second

    me = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {first['access_token']}"},
    )
    assert me.status_code == 200


async def test_refresh_rotates_and_rejects_late_reuse(
    auth_client,
    auth_user,
    test_redis,
) -> None:
    tokens = await _login(auth_client, auth_user)

    refreshed = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    new_tokens = refreshed.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]

    # Simula o fim da janela de tolerância para reuso concorrente.
    payload = decode_token(tokens["refresh_token"], expected_type=TokenType.REFRESH)
    await test_redis.delete(refresh_reuse_key(payload.tenant_id, payload.jti))

    reuse = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert reuse.status_code == 401

    # O reuso fora da janela revoga todas as sessões, inclusive o par novo.
    me = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {new_tokens['access_token']}"},
    )
    assert me.status_code == 401

    refresh_new = await auth_client.post(
        REFRESH,
        json={"refresh_token": new_tokens["refresh_token"]},
    )
    assert refresh_new.status_code == 401


async def test_refresh_with_invalid_token_returns_401(auth_client) -> None:
    response = await auth_client.post(REFRESH, json={"refresh_token": "invalido"})

    assert response.status_code == 401


async def test_disabled_user_cannot_login(
    auth_client,
    auth_user,
    database_urls,
) -> None:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    async with factory() as session:
        await session.execute(
            text("UPDATE users SET is_active = false WHERE id = :user_id"),
            {"user_id": auth_user.user_id},
        )
        await session.commit()
    await engine.dispose()

    response = await auth_client.post(LOGIN, json=_login_payload(auth_user))

    assert response.status_code == 401


async def test_revocation_version_rejects_inflight_tokens(
    auth_client,
    auth_user,
    test_redis,
) -> None:
    await _login(auth_client, auth_user)
    await revoke_all_sessions(
        test_redis,
        tenant_id=auth_user.tenant_id,
        user_id=auth_user.user_id,
    )

    forged_access, _, _ = create_access_token(
        auth_user.user_id,
        auth_user.tenant_id,
        auth_user.role,
        auth_version=0,
    )
    denied = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {forged_access}"},
    )
    assert denied.status_code == 401

    forged_refresh, jti, _ = create_refresh_token(
        auth_user.user_id,
        auth_user.tenant_id,
        auth_user.role,
        auth_version=0,
    )
    await test_redis.set(
        refresh_key(auth_user.tenant_id, jti),
        str(auth_user.user_id),
        ex=60,
    )
    refused = await auth_client.post(
        REFRESH,
        json={"refresh_token": forged_refresh},
    )
    assert refused.status_code == 401

    fresh = await _login(auth_client, auth_user)
    assert (
        await auth_client.get(
            ME,
            headers={"Authorization": f"Bearer {fresh['access_token']}"},
        )
    ).status_code == 200


async def test_logout_with_stale_refresh_revokes_rotated_session(
    auth_client,
    auth_user,
) -> None:
    tokens = await _login(auth_client, auth_user)
    refreshed = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert refreshed.status_code == 200
    pair = refreshed.json()

    logout = await auth_client.post(
        LOGOUT,
        headers={"Authorization": f"Bearer {pair['access_token']}"},
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert logout.status_code == 204

    reuse = await auth_client.post(
        REFRESH,
        json={"refresh_token": pair["refresh_token"]},
    )
    assert reuse.status_code == 401
    me = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {pair['access_token']}"},
    )
    assert me.status_code == 401


async def test_revocation_rejects_tokens_issued_in_same_millisecond(
    auth_client,
    auth_user,
    test_redis,
) -> None:
    tokens = await _login(auth_client, auth_user)
    access_payload = decode_token(
        tokens["access_token"],
        expected_type=TokenType.ACCESS,
    )
    refresh_payload = decode_token(
        tokens["refresh_token"],
        expected_type=TokenType.REFRESH,
    )
    await test_redis.set(
        revoked_at_key(auth_user.tenant_id, auth_user.user_id),
        str(access_payload.issued_at_ms),
        ex=60,
    )

    denied_access = await auth_client.get(
        ME,
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )
    assert denied_access.status_code == 401

    await test_redis.set(
        revoked_at_key(auth_user.tenant_id, auth_user.user_id),
        str(refresh_payload.issued_at_ms),
        ex=60,
    )
    denied_refresh = await auth_client.post(
        REFRESH,
        json={"refresh_token": tokens["refresh_token"]},
    )
    assert denied_refresh.status_code == 401


async def test_login_rate_limit_locks_account_after_failures(
    auth_client,
    auth_user,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "auth_login_max_attempts", 2)
    monkeypatch.setattr(settings, "auth_login_ip_max_attempts", 100)

    wrong = _login_payload(auth_user) | {"password": "senha-errada"}
    for _ in range(2):
        response = await auth_client.post(LOGIN, json=wrong)
        assert response.status_code == 401

    blocked = await auth_client.post(LOGIN, json=_login_payload(auth_user))
    assert blocked.status_code == 429
    assert blocked.headers.get("Retry-After") is not None
    assert blocked.json() == {
        "detail": "Muitas solicitações. Tente novamente em instantes."
    }


async def test_successful_login_resets_rate_limit_counter(
    auth_client,
    auth_user,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "auth_login_max_attempts", 1)
    monkeypatch.setattr(settings, "auth_login_ip_max_attempts", 2)

    first = await auth_client.post(LOGIN, json=_login_payload(auth_user))
    assert first.status_code == 200
    second = await auth_client.post(LOGIN, json=_login_payload(auth_user))
    assert second.status_code == 200


async def test_login_rate_limit_by_ip_covers_unknown_tenants(
    auth_client,
    auth_user,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "auth_login_ip_max_attempts", 2)

    payload = _login_payload(auth_user) | {"tenant_slug": "slug-inexistente"}
    for _ in range(2):
        response = await auth_client.post(LOGIN, json=payload)
        assert response.status_code == 401

    blocked = await auth_client.post(LOGIN, json=payload)
    assert blocked.status_code == 429
