"""Testes do catálogo: serviços, pacotes e planos de assinatura."""

from decimal import Decimal
from uuid import uuid4

import pytest
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, BillingCycle, UserRole
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

SERVICES = "/api/v1/services"
PACKAGES = "/api/v1/packages"
PLANS = "/api/v1/subscription-plans"
LOGIN = "/api/v1/auth/login"
TENANTS = "/api/v1/tenants"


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


def _service_payload(name: str, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "name": name,
        "description": "Serviço de teste",
        "duration_minutes": 60,
        "buffer_minutes": 10,
        "price": "150.00",
        "cost": "20.00",
        "requires_deposit": True,
        "deposit_amount": "30.00",
        "show_average_price": True,
        "is_active": True,
    }
    payload.update(overrides)
    return payload


async def _create_service(auth_client, token: str, name: str) -> dict[str, object]:
    response = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json=_service_payload(name),
    )
    assert response.status_code == 201
    return response.json()


async def _create_plan(
    auth_client,
    token: str,
    service_id: object,
) -> dict[str, object]:
    response = await auth_client.post(
        PLANS,
        headers=_auth(token),
        json={
            "name": f"Clube {uuid4().hex[:6]}",
            "description": "Plano de teste",
            "price": "199.90",
            "billing_cycle": "MONTHLY",
            "items": [
                {
                    "service_id": service_id,
                    "uses_per_cycle": 4,
                    "allowed_weekdays": [1, 2, 3, 4],
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_owner_creates_service(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    response = await auth_client.post(
        SERVICES,
        headers=_auth(owner_token),
        json=_service_payload("Corte"),
    )

    assert response.status_code == 201
    data = response.json()
    assert data["name"] == "Corte"
    assert data["duration_minutes"] == 60
    assert data["buffer_minutes"] == 10
    assert Decimal(str(data["price"])) == Decimal("150.00")
    assert Decimal(str(data["cost"])) == Decimal("20.00")
    assert data["requires_deposit"] is True
    assert Decimal(str(data["deposit_amount"])) == Decimal("30.00")
    assert data["show_average_price"] is True


async def test_admin_creates_service(auth_client, tenant_users) -> None:
    admin_token = await _login(auth_client, tenant_users.users[UserRole.ADMIN])

    response = await auth_client.post(
        SERVICES,
        headers=_auth(admin_token),
        json=_service_payload("Barba"),
    )

    assert response.status_code == 201


async def test_collaborator_can_list_but_not_create(
    auth_client,
    tenant_users,
) -> None:
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    listing = await auth_client.get(SERVICES, headers=_auth(collab_token))
    creation = await auth_client.post(
        SERVICES,
        headers=_auth(collab_token),
        json=_service_payload("Proibido"),
    )

    assert listing.status_code == 200
    assert creation.status_code == 403


async def test_collaborator_service_list_hides_cost_and_commission(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )
    created = await auth_client.post(
        SERVICES,
        headers=_auth(owner_token),
        json=_service_payload(
            f"Serviço sigiloso {uuid4().hex[:6]}",
            commission_percentage="35.00",
            commission_base="NET",
        ),
    )
    assert created.status_code == 201, created.text
    service_id = created.json()["id"]
    assert Decimal(str(created.json()["cost"])) == Decimal("20.00")

    collaborator_listing = await auth_client.get(
        SERVICES,
        headers=_auth(collab_token),
    )
    assert collaborator_listing.status_code == 200
    collaborator_item = next(
        item
        for item in collaborator_listing.json()
        if item["id"] == service_id
    )
    for hidden_field in ("cost", "commission_percentage", "commission_base"):
        assert hidden_field not in collaborator_item

    manager_listing = await auth_client.get(
        SERVICES,
        headers=_auth(owner_token),
    )
    assert manager_listing.status_code == 200
    manager_item = next(
        item for item in manager_listing.json() if item["id"] == service_id
    )
    assert Decimal(str(manager_item["cost"])) == Decimal("20.00")
    assert Decimal(str(manager_item["commission_percentage"])) == Decimal(
        "35.00"
    )
    assert manager_item["commission_base"] == "NET"


async def test_service_deposit_is_required_when_enabled(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    payload = _service_payload("Sinal", requires_deposit=True, deposit_amount=None)

    response = await auth_client.post(
        SERVICES,
        headers=_auth(owner_token),
        json=payload,
    )

    assert response.status_code == 422


async def test_service_duration_validation(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    payload = _service_payload("Curto", duration_minutes=1)

    response = await auth_client.post(
        SERVICES,
        headers=_auth(owner_token),
        json=payload,
    )

    assert response.status_code == 422


async def test_update_service_toggles_average_price(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    service = await _create_service(auth_client, owner_token, "Coloração")

    response = await auth_client.patch(
        f"{SERVICES}/{service['id']}",
        headers=_auth(owner_token),
        json={"show_average_price": False, "price": "180.00"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["show_average_price"] is False
    assert Decimal(str(data["price"])) == Decimal("180.00")


async def test_create_package_with_items(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    service = await _create_service(auth_client, owner_token, "Escova")

    response = await auth_client.post(
        PACKAGES,
        headers=_auth(owner_token),
        json={
            "name": "Pacote Escova",
            "description": "4 escovas",
            "total_price": "400.00",
            "items": [{"service_id": service["id"], "quantity": 4}],
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert Decimal(str(data["total_price"])) == Decimal("400.00")
    assert len(data["items"]) == 1
    assert data["items"][0]["service_id"] == service["id"]
    assert data["items"][0]["quantity"] == 4

    listing = await auth_client.get(PACKAGES, headers=_auth(owner_token))
    assert listing.status_code == 200
    assert listing.json()[0]["name"] == "Pacote Escova"


async def test_package_with_unknown_service_returns_404(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    response = await auth_client.post(
        PACKAGES,
        headers=_auth(owner_token),
        json={
            "name": "Pacote Fantasma",
            "total_price": "100.00",
            "items": [{"service_id": str(uuid4()), "quantity": 1}],
        },
    )

    assert response.status_code == 404


async def test_create_subscription_plan(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    service = await _create_service(auth_client, owner_token, "Limpeza")

    response = await auth_client.post(
        PLANS,
        headers=_auth(owner_token),
        json={
            "name": "Clube Limpeza",
            "description": "4 limpezas por mês",
            "price": "199.90",
            "billing_cycle": "MONTHLY",
            "items": [
                {
                    "service_id": service["id"],
                    "uses_per_cycle": 4,
                    "min_interval_days": 7,
                    "allowed_weekdays": [1, 2, 3, 4],
                }
            ],
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["billing_cycle"] == BillingCycle.MONTHLY.value
    assert Decimal(str(data["price"])) == Decimal("199.90")
    assert len(data["items"]) == 1
    assert data["items"][0]["uses_per_cycle"] == 4
    assert data["items"][0]["min_interval_days"] == 7
    assert data["items"][0]["allowed_weekdays"] == [1, 2, 3, 4]

    listing = await auth_client.get(PLANS, headers=_auth(owner_token))
    assert listing.status_code == 200
    assert listing.json()[0]["name"] == "Clube Limpeza"


async def test_plan_invalid_weekday_returns_422(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    response = await auth_client.post(
        PLANS,
        headers=_auth(owner_token),
        json={
            "name": "Plano Inválido",
            "price": "100.00",
            "billing_cycle": "MONTHLY",
            "items": [
                {
                    "service_id": str(uuid4()),
                    "uses_per_cycle": 1,
                    "allowed_weekdays": [7],
                }
            ],
        },
    )

    assert response.status_code == 422


async def test_plan_rejects_oversized_or_duplicate_weekdays(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    service = await _create_service(auth_client, owner_token, "Semanal")

    async def post_plan(days: list[int]):
        return await auth_client.post(
            PLANS,
            headers=_auth(owner_token),
            json={
                "name": f"Plano {uuid4().hex[:6]}",
                "price": "100.00",
                "billing_cycle": "MONTHLY",
                "items": [
                    {
                        "service_id": service["id"],
                        "uses_per_cycle": 1,
                        "allowed_weekdays": days,
                    }
                ],
            },
        )

    oversized = await post_plan([0, 1, 2, 3, 4, 5, 6, 0])
    duplicates = await post_plan([1, 1])
    valid = await post_plan([0, 1, 2, 3, 4, 5, 6])

    assert oversized.status_code == 422
    assert duplicates.status_code == 422
    assert valid.status_code == 201, valid.text
    assert valid.json()["items"][0]["allowed_weekdays"] == [
        0,
        1,
        2,
        3,
        4,
        5,
        6,
    ]


async def _audit_records(database_urls, tenant_id):
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    query = select(
        AuditLog.action,
        AuditLog.details,
        AuditLog.actor_user_id,
        AuditLog.actor_role,
        AuditLog.resource_id,
    ).where(AuditLog.tenant_id == tenant_id)
    try:
        async with factory() as session:
            rows = (await session.execute(query)).all()
    finally:
        await engine.dispose()
    return list(rows)


async def test_catalog_mutations_are_audited(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    owner_token = await _login(auth_client, owner)
    suffix = uuid4().hex[:6]

    service = await _create_service(auth_client, owner_token, f"Audit {suffix}")
    service_id = service["id"]
    updated_service = await auth_client.patch(
        f"{SERVICES}/{service_id}",
        headers=_auth(owner_token),
        json={"price": "180.00", "cost": "25.00"},
    )
    assert updated_service.status_code == 200, updated_service.text

    package = await auth_client.post(
        PACKAGES,
        headers=_auth(owner_token),
        json={
            "name": f"Pacote Audit {suffix}",
            "total_price": "400.00",
            "items": [{"service_id": service_id, "quantity": 4}],
        },
    )
    assert package.status_code == 201, package.text
    package_id = package.json()["id"]
    updated_package = await auth_client.patch(
        f"{PACKAGES}/{package_id}",
        headers=_auth(owner_token),
        json={"total_price": "450.00"},
    )
    assert updated_package.status_code == 200, updated_package.text
    deleted_package = await auth_client.delete(
        f"{PACKAGES}/{package_id}",
        headers=_auth(owner_token),
    )
    assert deleted_package.status_code == 204, deleted_package.text

    plan = await _create_plan(auth_client, owner_token, service_id)
    plan_id = plan["id"]
    updated_plan = await auth_client.patch(
        f"{PLANS}/{plan_id}",
        headers=_auth(owner_token),
        json={"price": "219.90"},
    )
    assert updated_plan.status_code == 200, updated_plan.text
    deleted_plan = await auth_client.delete(
        f"{PLANS}/{plan_id}",
        headers=_auth(owner_token),
    )
    assert deleted_plan.status_code == 204, deleted_plan.text

    deleted_service = await auth_client.delete(
        f"{SERVICES}/{service_id}",
        headers=_auth(owner_token),
    )
    assert deleted_service.status_code == 204, deleted_service.text

    rows = await _audit_records(database_urls, tenant_users.tenant_id)
    actions = {row.action for row in rows}
    assert {
        "service.create",
        "service.update",
        "service.delete",
        "package.create",
        "package.update",
        "package.delete",
        "subscription_plan.create",
        "subscription_plan.update",
        "subscription_plan.delete",
    }.issubset(actions)
    for row in rows:
        if row.action.startswith(
            ("service.", "package.", "subscription_plan.")
        ):
            assert row.actor_user_id == owner.user_id
            assert row.actor_role == UserRole.OWNER.value

    service_update = next(
        row for row in rows if row.action == "service.update"
    )
    details = dict(service_update.details or {})
    assert details["before"]["price"] == "150.00"
    assert details["after"]["price"] == "180.00"
    assert details["before"]["cost"] == "20.00"
    assert details["after"]["cost"] == "25.00"
    plan_update = next(
        row for row in rows if row.action == "subscription_plan.update"
    )
    plan_details = dict(plan_update.details or {})
    assert plan_details["before"]["price"] == "199.90"
    assert plan_details["after"]["price"] == "219.90"


async def test_collaborator_cannot_create_package_or_plan(
    auth_client,
    tenant_users,
) -> None:
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    package = await auth_client.post(
        PACKAGES,
        headers=_auth(collab_token),
        json={
            "name": "Pacote Proibido",
            "total_price": "10.00",
            "items": [{"service_id": str(uuid4()), "quantity": 1}],
        },
    )
    plan = await auth_client.post(
        PLANS,
        headers=_auth(collab_token),
        json={
            "name": "Plano Proibido",
            "price": "10.00",
            "billing_cycle": "MONTHLY",
            "items": [{"service_id": str(uuid4()), "uses_per_cycle": 1}],
        },
    )

    assert package.status_code == 403
    assert plan.status_code == 403


async def test_catalog_is_isolated_between_tenants(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    service = await _create_service(auth_client, owner_token, "Exclusivo A")

    suffix = uuid4().hex[:8]
    signup = await auth_client.post(
        TENANTS,
        json={
            "name": "Clínica B",
            "slug": f"clinica-b-{suffix}",
            "tax_regime": "COMPLETE",
            "owner_full_name": "Owner B",
            "owner_email": f"owner-b-{suffix}@example.com",
            "owner_password": "senha-forte-123",
        },
    )
    assert signup.status_code == 201

    login_b = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": f"clinica-b-{suffix}",
            "email": f"owner-b-{suffix}@example.com",
            "password": "senha-forte-123",
        },
    )
    assert login_b.status_code == 200
    token_b = login_b.json()["access_token"]

    listing = await auth_client.get(SERVICES, headers=_auth(token_b))

    assert listing.status_code == 200
    assert all(item["id"] != service["id"] for item in listing.json())

    patch = await auth_client.patch(
        f"{SERVICES}/{service['id']}",
        headers=_auth(token_b),
        json={"name": "Invasão"},
    )
    assert patch.status_code == 404
