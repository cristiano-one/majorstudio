"""Regressões de segurança Agente 5: link mágico, PWA e consentimento."""

import asyncio
from datetime import UTC, datetime, time, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import (
    Appointment,
    AppointmentStatus,
    AuditLog,
    Client,
    ClientSubscription,
    LgpdConsent,
    PaymentIntent,
    PaymentStatus,
    Service,
    SubscriptionUsage,
    UserRole,
)
from sqlalchemy import func, select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
TODAY = datetime.now(TZ).date()
DAY = TODAY + timedelta(days=10)
LOGIN = "/api/v1/auth/login"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
PLANS = "/api/v1/subscription-plans"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _internal() -> dict[str, str]:
    return {"X-Internal-Token": settings.internal_api_token}


def _phone() -> str:
    return f"119{uuid4().int % 10**8:08d}"


def _at(hour: int, minute: int = 0, day=DAY) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=TZ).astimezone(UTC)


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


async def _create_plan(auth_client, token: str, service_id: str):
    response = await auth_client.post(
        PLANS,
        headers=_auth(token),
        json={
            "name": f"Clube {uuid4().hex[:6]}",
            "price": "199.90",
            "billing_cycle": "MONTHLY",
            "items": [{"service_id": service_id, "uses_per_cycle": 4}],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _magic_link(auth_client, slug: str, phone: str) -> str:
    response = await auth_client.post(
        f"/api/v1/public/{slug}/magic-link",
        headers=_internal(),
        json={"phone": phone},
    )
    assert response.status_code == 200, response.text
    return parse_qs(urlparse(response.json()["url"]).query)["t"][0]


async def _guest_booking(
    auth_client,
    *,
    slug: str,
    service_id: str,
    collaborator_id: str,
    starts_at: datetime,
    phone: str,
    consent: bool | None = True,
    full_name: str = "Convidado",
):
    payload: dict[str, object] = {
        "service_id": service_id,
        "collaborator_id": collaborator_id,
        "starts_at": starts_at.isoformat(),
        "full_name": full_name,
        "phone": phone,
    }
    if consent is not None:
        payload["consent"] = consent
    return await auth_client.post(
        f"/api/v1/public/{slug}/guest/appointments",
        json=payload,
    )


async def _magic_booking(
    auth_client,
    *,
    slug: str,
    magic: str,
    service_id: str,
    collaborator_id: str | None,
    starts_at: datetime,
    full_name: str = "Cliente Público",
    consent: bool | None = True,
):
    payload: dict[str, object] = {
        "service_id": service_id,
        "collaborator_id": collaborator_id,
        "starts_at": starts_at.isoformat(),
        "full_name": full_name,
    }
    if consent is not None:
        payload["consent"] = consent
    return await auth_client.post(
        f"/api/v1/public/{slug}/appointments",
        params={"t": magic},
        json=payload,
    )


async def _internal_booking(
    auth_client,
    token: str,
    *,
    client_id: str,
    service_id: str,
    collaborator_id: str,
    starts_at: datetime,
):
    response = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client_id,
            "service_id": service_id,
            "collaborator_id": collaborator_id,
            "starts_at": starts_at.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_guest_booking_requires_and_records_lgpd_consent(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()

    missing = await _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        phone=phone,
        consent=None,
    )
    assert missing.status_code == 422

    created = await _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        phone=phone,
    )
    assert created.status_code == 200, created.text
    appointment_id = created.json()["id"]

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            appointment = await session.get(Appointment, UUID(appointment_id))
            assert appointment is not None
            client = await session.get(Client, appointment.client_id)
            assert client is not None
            assert client.phone == phone
            consent = await session.scalar(
                select(LgpdConsent).where(
                    LgpdConsent.client_id == client.id,
                )
            )
            assert consent is not None
            assert consent.terms_version
            assert consent.purposes
            assert consent.ip_address is not None
            audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "public.guest.appointment.create",
                    AuditLog.resource_id == appointment_id,
                )
            )
            assert audit is not None
            assert audit.actor_role == "PUBLIC"
    finally:
        await engine.dispose()


async def test_guest_booking_does_not_attach_existing_client_without_proof(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()
    client = await _create_client(auth_client, token, phone=phone)

    unblocked = await _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        phone=phone,
    )
    blocked = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token),
        json={"is_blocked": True},
    )
    assert blocked.status_code == 200

    # DDI 55 não pode escapar do bloqueio nem revelar o estado bloqueado.
    with_ddi = await _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(14),
        phone=f"+55{phone}",
    )
    assert unblocked.status_code == 409
    assert with_ddi.status_code == 409
    assert unblocked.json()["detail"] == with_ddi.json()["detail"]
    assert "bloque" not in with_ddi.json()["detail"].lower()

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            count = await session.scalar(
                select(func.count(Client.id)).where(
                    Client.tenant_id == tenant_users.tenant_id,
                    Client.phone.in_((phone, f"55{phone}")),
                )
            )
            assert int(count or 0) == 1
    finally:
        await engine.dispose()


async def test_concurrent_guest_booking_creates_single_client(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()

    first = _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        phone=phone,
    )
    second = _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(15),
        phone=phone,
    )
    responses = await asyncio.gather(first, second)
    statuses = sorted(response.status_code for response in responses)
    assert statuses == [200, 409]

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            count = await session.scalar(
                select(func.count(Client.id)).where(
                    Client.tenant_id == tenant_users.tenant_id,
                    Client.phone == phone,
                )
            )
            assert int(count or 0) == 1
    finally:
        await engine.dispose()


async def test_blocked_client_cannot_use_existing_guest_booking_token(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()
    created = await _guest_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        phone=phone,
    )
    assert created.status_code == 200, created.text
    booking_token = created.json()["booking_token"]
    appointment_id = created.json()["id"]

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            appointment = await session.get(Appointment, UUID(appointment_id))
            assert appointment is not None
            client = await session.get(Client, appointment.client_id)
            assert client is not None
            client.is_blocked = True
            await session.commit()
    finally:
        await engine.dispose()

    viewed = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/guest/bookings/"
        f"{booking_token}"
    )
    assert viewed.status_code == 409
    assert "bloque" not in viewed.text.lower()

    confirmed = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/guest/bookings/"
        f"{booking_token}/confirm"
    )
    assert confirmed.status_code == 409

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            appointment = await session.get(Appointment, UUID(appointment_id))
            assert appointment is not None
            assert appointment.status == AppointmentStatus.SCHEDULED
    finally:
        await engine.dispose()


async def test_magic_link_requires_consent_and_audits_creation(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)

    missing = await _magic_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        magic=magic,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
        consent=None,
    )
    assert missing.status_code == 422

    created = await _magic_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        magic=magic,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
    )
    assert created.status_code == 201, created.text
    appointment_id = created.json()["id"]

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            appointment = await session.get(Appointment, UUID(appointment_id))
            assert appointment is not None
            consent = await session.scalar(
                select(LgpdConsent).where(
                    LgpdConsent.client_id == appointment.client_id,
                )
            )
            assert consent is not None
            audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "public.appointment.create",
                    AuditLog.resource_id == appointment_id,
                )
            )
            assert audit is not None
            assert audit.actor_role == "PUBLIC"
    finally:
        await engine.dispose()


async def test_blocked_magic_link_cannot_read_context_or_confirm_payment(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token, requires_deposit=True)
    phone = _phone()
    client = await _create_client(auth_client, token, phone=phone)
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)
    booked = await _magic_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        magic=magic,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
    )
    assert booked.status_code == 201, booked.text
    body = booked.json()
    assert body["status"] == "PENDING_DEPOSIT"
    payment_id = body["payment"]["id"]
    appointment_id = body["id"]

    blocked = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token),
        json={"is_blocked": True},
    )
    assert blocked.status_code == 200

    context = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/context",
        params={"t": magic},
    )
    assert context.status_code == 409
    assert "bloque" not in context.text.lower()

    status = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/payments/{payment_id}",
        params={"t": magic},
    )
    assert status.status_code == 404

    confirm = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/payments/"
        f"{payment_id}/mock-confirm",
        params={"t": magic},
    )
    assert confirm.status_code == 404

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            appointment = await session.get(Appointment, UUID(appointment_id))
            assert appointment is not None
            assert appointment.status == AppointmentStatus.PENDING_DEPOSIT
            payment = await session.get(PaymentIntent, UUID(payment_id))
            assert payment is not None
            assert payment.status == PaymentStatus.PENDING
    finally:
        await engine.dispose()


async def test_magic_payment_confirm_and_subscription_are_audited(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token, requires_deposit=True)
    phone = _phone()
    await _create_client(auth_client, token, phone=phone)
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)
    booked = await _magic_booking(
        auth_client,
        slug=tenant_users.tenant_slug,
        magic=magic,
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(13),
    )
    assert booked.status_code == 201, booked.text
    payment_id = booked.json()["payment"]["id"]

    confirm = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/payments/"
        f"{payment_id}/mock-confirm",
        params={"t": magic},
    )
    assert confirm.status_code == 200, confirm.text

    plan = await _create_plan(auth_client, token, str(service["id"]))
    sub_phone = _phone()
    sub_magic = await _magic_link(
        auth_client,
        tenant_users.tenant_slug,
        sub_phone,
    )
    subscription = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/subscriptions",
        params={"t": sub_magic},
        json={"plan_id": plan["id"], "full_name": "Assinante Público"},
    )
    assert subscription.status_code == 201, subscription.text

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            payment_audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "public.appointment.payment.confirm",
                    AuditLog.resource_id == payment_id,
                )
            )
            assert payment_audit is not None
            assert payment_audit.actor_role == "PUBLIC"

            sub_audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "public.subscription.create",
                )
            )
            assert sub_audit is not None
            assert sub_audit.actor_role == "PUBLIC"
            assert sub_audit.resource_id is not None
            created_sub = await session.get(
                ClientSubscription,
                UUID(str(sub_audit.resource_id)),
            )
            assert created_sub is not None
            assert created_sub.plan_id == UUID(str(plan["id"]))
    finally:
        await engine.dispose()


async def test_public_magic_link_endpoints_are_rate_limited(
    auth_client,
    tenant_users,
    test_redis,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "public_rate_limit_max_requests", 2)
    monkeypatch.setattr(settings, "public_rate_limit_window_seconds", 60)
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    phone = _phone()
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)
    params = {
        "t": magic,
        "service_id": service["id"],
        "collaborator_id": str(collaborator.user_id),
        "date": DAY.isoformat(),
    }
    first = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/availability",
        params=params,
    )
    second = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/availability",
        params=params,
    )
    third = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/availability",
        params=params,
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert third.status_code == 429
    assert third.headers.get("Retry-After") is not None
    keys = [str(key) for key in await test_redis.keys("*")]
    assert keys
    assert all(
        key.startswith(f"tenant:{tenant_users.tenant_id}:") for key in keys
    )
    assert all(phone not in key for key in keys)
    assert all("127.0.0.1" not in key for key in keys)


async def test_public_reschedule_rejects_past_inactive_and_outside_plan(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    plan = await _create_plan(auth_client, token, str(service["id"]))
    phone = _phone()
    client = await _create_client(auth_client, token, phone=phone)
    contract = await auth_client.post(
        f"{CLIENTS}/{client['id']}/subscriptions",
        headers=_auth(token),
        json={"plan_id": plan["id"]},
    )
    assert contract.status_code == 201, contract.text
    appointment = await _internal_booking(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(10),
    )
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)

    outside = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments/"
        f"{appointment['id']}/reschedule",
        params={"t": magic},
        json={
            "starts_at": _at(10, day=TODAY + timedelta(days=45)).isoformat()
        },
    )
    assert outside.status_code == 409

    moved = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments/"
        f"{appointment['id']}/reschedule",
        params={"t": magic},
        json={"starts_at": _at(12).isoformat()},
    )
    assert moved.status_code == 200, moved.text

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(appointment["id"]))
            assert row is not None
            assert row.starts_at == _at(12)
            used = await session.scalar(
                select(func.count(SubscriptionUsage.id)).where(
                    SubscriptionUsage.subscription_id
                    == UUID(contract.json()["id"]),
                    SubscriptionUsage.released_at.is_(None),
                )
            )
            assert int(used or 0) == 1

            row.starts_at = datetime.now(UTC) - timedelta(hours=2)
            row.ends_at = datetime.now(UTC) - timedelta(hours=1)
            await session.commit()
    finally:
        await engine.dispose()

    past = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments/"
        f"{appointment['id']}/reschedule",
        params={"t": magic},
        json={"starts_at": _at(14).isoformat()},
    )
    assert past.status_code == 409

    other_phone = _phone()
    other_client = await _create_client(
        auth_client,
        token,
        phone=other_phone,
    )
    other = await _internal_booking(
        auth_client,
        token,
        client_id=other_client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=_at(16),
    )
    other_magic = await _magic_link(
        auth_client,
        tenant_users.tenant_slug,
        other_phone,
    )

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            service_row = await session.get(Service, UUID(str(service["id"])))
            assert service_row is not None
            service_row.is_active = False
            await session.commit()
    finally:
        await engine.dispose()

    inactive = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments/"
        f"{other['id']}/reschedule",
        params={"t": other_magic},
        json={"starts_at": _at(17).isoformat()},
    )
    assert inactive.status_code == 422
