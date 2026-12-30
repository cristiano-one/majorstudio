"""Testes de colaboradores, comissões e revogação ao desativar."""

from decimal import Decimal
from uuid import uuid4

import pytest
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, CommissionBase, UserRole
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

USERS = "/api/v1/users"
ME_COMMISSION = "/api/v1/users/me/commission"
ME = "/api/v1/auth/me"
LOGIN = "/api/v1/auth/login"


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


def _new_user_payload(suffix: str, *, role: str = "COLLABORATOR") -> dict[str, object]:
    return {
        "full_name": f"Colaborador {suffix}",
        "email": f"colab-{suffix}@example.com",
        "password": "senha-forte-123",
        "role": role,
        "commission_percentage": "40.00",
        "commission_base": "GROSS",
    }


async def test_owner_can_create_collaborator(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    suffix = uuid4().hex[:8]

    response = await auth_client.post(
        USERS,
        headers=_auth(owner_token),
        json=_new_user_payload(suffix),
    )

    assert response.status_code == 201
    data = response.json()
    assert data["email"] == f"colab-{suffix}@example.com"
    assert data["role"] == UserRole.COLLABORATOR.value
    assert data["commission_base"] == CommissionBase.GROSS.value
    assert "hashed_password" not in data
    assert "password" not in data


async def test_admin_can_create_collaborator(auth_client, tenant_users) -> None:
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])
    suffix = uuid4().hex[:8]

    response = await auth_client.post(
        USERS,
        headers=_auth(admin_token),
        json=_new_user_payload(suffix),
    )

    assert response.status_code == 201


async def test_admin_cannot_create_admin(auth_client, tenant_users) -> None:
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])
    suffix = uuid4().hex[:8]

    response = await auth_client.post(
        USERS,
        headers=_auth(admin_token),
        json=_new_user_payload(suffix, role="ADMIN"),
    )

    assert response.status_code == 403


async def test_cannot_create_owner(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    suffix = uuid4().hex[:8]

    response = await auth_client.post(
        USERS,
        headers=_auth(owner_token),
        json=_new_user_payload(suffix, role="OWNER"),
    )

    assert response.status_code == 403


async def test_collaborator_cannot_list_users(auth_client, tenant_users) -> None:
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    response = await auth_client.get(USERS, headers=_auth(collab_token))

    assert response.status_code == 403


async def test_collaborator_reads_only_own_commission(
    auth_client,
    tenant_users,
) -> None:
    collab = tenant_users.users[UserRole.COLLABORATOR]
    collab_token = await _login(auth_client, collab)

    response = await auth_client.get(ME_COMMISSION, headers=_auth(collab_token))

    assert response.status_code == 200
    data = response.json()
    assert data["user_id"] == str(collab.user_id)
    assert data["commission_base"] == CommissionBase.GROSS.value
    assert Decimal(str(data["commission_percentage"])) == Decimal("40.00")


async def test_owner_can_update_commission(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    collab = tenant_users.users[UserRole.COLLABORATOR]

    response = await auth_client.patch(
        f"{USERS}/{collab.user_id}",
        headers=_auth(owner_token),
        json={"commission_percentage": "35.50"},
    )

    assert response.status_code == 200
    data = response.json()
    assert Decimal(str(data["commission_percentage"])) == Decimal("35.50")
    assert data["role"] == UserRole.COLLABORATOR.value


async def test_admin_cannot_modify_owner(auth_client, tenant_users) -> None:
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])
    owner = tenant_users.users[UserRole.OWNER]

    response = await auth_client.patch(
        f"{USERS}/{owner.user_id}",
        headers=_auth(admin_token),
        json={"full_name": "Hack"},
    )

    assert response.status_code == 403


async def test_cross_tenant_patch_returns_404(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    suffix = uuid4().hex[:8]

    signup = await auth_client.post(
        "/api/v1/tenants",
        json={
            "name": "Outra Clínica",
            "slug": f"outra-{suffix}",
            "tax_regime": "COMPLETE",
            "owner_full_name": "Outro Owner",
            "owner_email": f"outro-{suffix}@example.com",
            "owner_password": "senha-forte-123",
        },
    )
    assert signup.status_code == 201
    other_owner_id = signup.json()["owner"]["id"]

    response = await auth_client.patch(
        f"{USERS}/{other_owner_id}",
        headers=_auth(owner_token),
        json={"full_name": "Invasor"},
    )

    assert response.status_code == 404


async def test_deactivate_user_revokes_sessions(auth_client, tenant_users) -> None:
    collab = tenant_users.users[UserRole.COLLABORATOR]
    collab_token = await _login(auth_client, collab)
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    deactivated = await auth_client.patch(
        f"{USERS}/{collab.user_id}",
        headers=_auth(owner_token),
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    me = await auth_client.get(ME, headers=_auth(collab_token))
    assert me.status_code == 401


async def test_admin_cannot_update_peer_admin(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])
    suffix = uuid4().hex[:8]
    created = await auth_client.post(
        USERS,
        headers=_auth(owner_token),
        json=_new_user_payload(suffix, role="ADMIN"),
    )
    assert created.status_code == 201, created.text
    peer_id = created.json()["id"]

    for payload in (
        {"is_active": False},
        {"role": "COLLABORATOR"},
        {"commission_percentage": "99.00"},
        {"full_name": "Admin Alterado"},
    ):
        response = await auth_client.patch(
            f"{USERS}/{peer_id}",
            headers=_auth(admin_token),
            json=payload,
        )
        assert response.status_code == 403, (payload, response.text)

    listing = await auth_client.get(USERS, headers=_auth(owner_token))
    assert listing.status_code == 200
    peer = next(user for user in listing.json() if user["id"] == peer_id)
    assert peer["role"] == UserRole.ADMIN.value
    assert peer["is_active"] is True
    assert peer["full_name"] == f"Colaborador {suffix}"

    demoted = await auth_client.patch(
        f"{USERS}/{peer_id}",
        headers=_auth(owner_token),
        json={"role": "COLLABORATOR"},
    )
    assert demoted.status_code == 200, demoted.text
    assert demoted.json()["role"] == UserRole.COLLABORATOR.value


async def _audit_records(database_urls, tenant_id, *, action: str | None = None):
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    query = select(
        AuditLog.action,
        AuditLog.details,
        AuditLog.actor_user_id,
        AuditLog.actor_role,
        AuditLog.resource_id,
    ).where(AuditLog.tenant_id == tenant_id)
    if action is not None:
        query = query.where(AuditLog.action == action)
    try:
        async with factory() as session:
            rows = (await session.execute(query)).all()
    finally:
        await engine.dispose()
    return list(rows)


async def test_user_management_changes_are_audited(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    owner_token = await _login(auth_client, owner)
    suffix = uuid4().hex[:8]

    created = await auth_client.post(
        USERS,
        headers=_auth(owner_token),
        json=_new_user_payload(suffix),
    )
    assert created.status_code == 201, created.text
    user_id = created.json()["id"]

    invite_payload = _new_user_payload(f"inv-{suffix}")
    invite_payload.pop("password")
    invited = await auth_client.post(
        f"{USERS}/invite",
        headers=_auth(owner_token),
        json=invite_payload,
    )
    assert invited.status_code == 201, invited.text
    invited_id = invited.json()["id"]

    updated = await auth_client.patch(
        f"{USERS}/{user_id}",
        headers=_auth(owner_token),
        json={"commission_percentage": "55.00", "role": "ADMIN"},
    )
    assert updated.status_code == 200, updated.text

    deleted = await auth_client.delete(
        f"{USERS}/{invited_id}",
        headers=_auth(owner_token),
    )
    assert deleted.status_code == 204, deleted.text

    rows = await _audit_records(database_urls, tenant_users.tenant_id)
    actions = {row.action for row in rows}
    assert {
        "user.create",
        "user.invite",
        "user.update",
        "user.delete",
    }.issubset(actions)
    for row in rows:
        if row.action in {
            "user.create",
            "user.invite",
            "user.update",
            "user.delete",
        }:
            assert row.actor_user_id == owner.user_id
            assert row.actor_role == UserRole.OWNER.value

    update_row = next(row for row in rows if row.action == "user.update")
    details = dict(update_row.details or {})
    assert details["before"]["role"] == UserRole.COLLABORATOR.value
    assert details["after"]["role"] == UserRole.ADMIN.value
    assert details["before"]["commission_percentage"] == "40.00"
    assert details["after"]["commission_percentage"] == "55.00"
    delete_row = next(row for row in rows if row.action == "user.delete")
    assert delete_row.resource_id == invited_id


async def test_role_change_revokes_existing_admin_sessions(
    auth_client,
    tenant_users,
) -> None:
    admin = tenant_users.users[UserRole.ADMIN]
    admin_token = await _login(auth_client, admin)
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    changed = await auth_client.patch(
        f"{USERS}/{admin.user_id}",
        headers=_auth(owner_token),
        json={"role": "COLLABORATOR"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["role"] == UserRole.COLLABORATOR.value

    old_session = await auth_client.get(ME, headers=_auth(admin_token))
    assert old_session.status_code == 401

    new_token = await _login(auth_client, admin)
    denied = await auth_client.get(USERS, headers=_auth(new_token))
    assert denied.status_code == 403
