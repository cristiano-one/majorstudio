"""Regressões de segurança Agente 5: agenda interna e assinaturas."""

from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.db.session import create_engine, create_session_factory
from app.models import (
    Appointment,
    AppointmentStatus,
    ClientSubscription,
    SubscriptionUsage,
    UserRole,
)
from sqlalchemy import func, select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
DAY = TODAY + timedelta(days=1)
LOGIN = "/api/v1/auth/login"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
PLANS = "/api/v1/subscription-plans"
SUBSCRIPTIONS = "/api/v1/subscriptions"
USERS = "/api/v1/users"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _phone() -> str:
    return f"119{uuid4().int % 10**8:08d}"


def _at(hour: int, day=TODAY) -> datetime:
    return datetime.combine(day, time(hour), tzinfo=TZ)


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


async def _create_service(
    auth_client,
    token: str,
    *,
    requires_deposit: bool = False,
) -> dict[str, object]:
    response = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço {uuid4().hex[:6]}",
            "duration_minutes": 60,
            "buffer_minutes": 0,
            "price": "120.00",
            "cost": "20.00",
            "requires_deposit": requires_deposit,
            "deposit_amount": "30.00" if requires_deposit else None,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_client(auth_client, token: str, *, phone: str | None = None):
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente {uuid4().hex[:8]}",
            "phone": phone or _phone(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _book(
    auth_client,
    token: str,
    *,
    client_id: str,
    service_id: str,
    collaborator_id: str,
    starts_at: datetime,
):
    return await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client_id,
            "service_id": service_id,
            "collaborator_id": collaborator_id,
            "starts_at": starts_at.isoformat(),
        },
    )


async def _create_plan(
    auth_client,
    token: str,
    service_id: str,
) -> dict[str, object]:
    response = await auth_client.post(
        PLANS,
        headers=_auth(token),
        json={
            "name": f"Clube {uuid4().hex[:6]}",
            "price": "199.90",
            "billing_cycle": "MONTHLY",
            "items": [
                {
                    "service_id": service_id,
                    "uses_per_cycle": 4,
                }
            ],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_collaborator_cannot_complete_future_appointment(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    owner_token = await _login(auth_client, owner)
    collab_token = await _login(auth_client, collaborator)
    service = await _create_service(auth_client, owner_token)
    client = await _create_client(auth_client, owner_token)
    created = await _book(
        auth_client,
        collab_token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(10, DAY),
    )
    assert created.status_code == 201, created.text
    appointment_id = created.json()["id"]

    completed = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment_id}",
        headers=_auth(collab_token),
        json={"status": "COMPLETED"},
    )
    assert completed.status_code == 403

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(appointment_id))
            assert row is not None
            assert row.status == AppointmentStatus.SCHEDULED
            assert row.commission_amount is None
    finally:
        await engine.dispose()


async def test_patch_rejects_unpaid_deposit_and_cancelled_reactivation(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token, requires_deposit=True)
    client = await _create_client(auth_client, token)
    created = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(10, DAY),
    )
    assert created.status_code == 201, created.text
    appointment = created.json()
    assert appointment["status"] == "PENDING_DEPOSIT"

    unpaid_confirm = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment['id']}",
        headers=_auth(token),
        json={"status": "CONFIRMED"},
    )
    assert unpaid_confirm.status_code == 422

    cancelled = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment['id']}",
        headers=_auth(token),
        json={"status": "CANCELLED"},
    )
    assert cancelled.status_code == 200, cancelled.text

    reactivated = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment['id']}",
        headers=_auth(token),
        json={"status": "CONFIRMED"},
    )
    assert reactivated.status_code == 422


async def test_blocked_client_blocks_internal_reschedule_and_confirm(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)
    created = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(10, DAY),
    )
    assert created.status_code == 201, created.text
    appointment_id = created.json()["id"]

    blocked = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token),
        json={"is_blocked": True},
    )
    assert blocked.status_code == 200, blocked.text

    rescheduled = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment_id}",
        headers=_auth(token),
        json={"starts_at": _at(11, DAY).isoformat()},
    )
    assert rescheduled.status_code == 422

    confirmed = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment_id}",
        headers=_auth(token),
        json={"status": "CONFIRMED"},
    )
    assert confirmed.status_code == 422


async def test_internal_reschedule_revalidates_subscription_coverage(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    plan = await _create_plan(auth_client, token, str(service["id"]))
    client = await _create_client(auth_client, token)
    contract = await auth_client.post(
        f"{CLIENTS}/{client['id']}/subscriptions",
        headers=_auth(token),
        json={"plan_id": plan["id"]},
    )
    assert contract.status_code == 201, contract.text
    subscription_id = contract.json()["id"]
    created = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(10, DAY),
    )
    assert created.status_code == 201, created.text
    appointment = created.json()
    assert appointment["status"] == "SCHEDULED"
    assert appointment["subscription_id"] == subscription_id

    outside = _at(10, TODAY + timedelta(days=45))
    rejected = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment['id']}",
        headers=_auth(token),
        json={"starts_at": outside.isoformat()},
    )
    assert rejected.status_code == 422

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(appointment["id"]))
            assert row is not None
            stored_start = row.starts_at
            assert stored_start.astimezone(TZ) == _at(10, DAY)
            used = await session.scalar(
                select(func.count(SubscriptionUsage.id)).where(
                    SubscriptionUsage.subscription_id
                    == UUID(subscription_id),
                    SubscriptionUsage.released_at.is_(None),
                )
            )
            assert int(used or 0) == 1
            subscription = await session.get(
                ClientSubscription,
                UUID(subscription_id),
            )
            assert subscription is not None
            assert subscription.status.value == "ACTIVE"
    finally:
        await engine.dispose()

    moved = await auth_client.patch(
        f"{APPOINTMENTS}/{appointment['id']}",
        headers=_auth(token),
        json={"starts_at": _at(12, DAY).isoformat()},
    )
    assert moved.status_code == 200, moved.text

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(appointment["id"]))
            assert row is not None
            assert row.starts_at.astimezone(TZ) == _at(12, DAY)
            usage = await session.scalar(
                select(SubscriptionUsage).where(
                    SubscriptionUsage.appointment_id == row.id,
                    SubscriptionUsage.released_at.is_(None),
                )
            )
            assert usage is not None
            assert usage.used_at.astimezone(TZ) == _at(12, DAY)
            assert usage.used_at.astimezone(UTC) == _at(12, DAY).astimezone(
                UTC
            )
            used = await session.scalar(
                select(func.count(SubscriptionUsage.id)).where(
                    SubscriptionUsage.subscription_id
                    == UUID(subscription_id),
                    SubscriptionUsage.released_at.is_(None),
                )
            )
            assert int(used or 0) == 1
    finally:
        await engine.dispose()
