"""Regressões de segurança Agente 5: check-in público e chat público."""

import hashlib
from datetime import datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import (
    AiConversation,
    AiMessage,
    Appointment,
    AuditLog,
    ConversationStatus,
    UserRole,
)
from app.modules.public_pwa import service as public_pwa_service
from sqlalchemy import func, select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
DAY = datetime.now(TZ).date() + timedelta(days=5)
LOGIN = "/api/v1/auth/login"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
CHECKIN = "/api/v1/public/checkin"
CONVERSATIONS = "/api/v1/ai/conversations"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _internal() -> dict[str, str]:
    return {"X-Internal-Token": settings.internal_api_token}


def _phone() -> str:
    return f"119{uuid4().int % 10**8:08d}"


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


async def _create_client(auth_client, token: str):
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente {uuid4().hex[:8]}",
            "phone": _phone(),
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
    expect_status: int = 201,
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
    assert response.status_code == expect_status, response.text
    return response.json()


async def _checkin_token(auth_client, token: str, appointment_id: str) -> str:
    response = await auth_client.post(
        f"{APPOINTMENTS}/{appointment_id}/checkin-link",
        headers=_auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


async def test_public_checkin_rejects_future_and_pending_deposit(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)
    future_start = datetime.combine(DAY, time(10), tzinfo=TZ)
    future = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=future_start,
    )
    future_token = await _checkin_token(
        auth_client,
        token,
        str(future["id"]),
    )

    get_future = await auth_client.get(
        f"{CHECKIN}/{tenant_users.tenant_slug}/{future_token}"
    )
    assert get_future.status_code == 200
    assert get_future.json()["can_checkin"] is False

    post_future = await auth_client.post(
        f"{CHECKIN}/{tenant_users.tenant_slug}/{future_token}"
    )
    assert post_future.status_code == 409

    deposit_service = await _create_service(
        auth_client,
        token,
        requires_deposit=True,
    )
    pending = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(deposit_service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=datetime.now(TZ) + timedelta(minutes=15),
    )
    assert pending["status"] == "PENDING_DEPOSIT"
    pending_token = await _checkin_token(
        auth_client,
        token,
        str(pending["id"]),
    )
    for method in ("get", "post"):
        response = await auth_client.request(
            method,
            f"{CHECKIN}/{tenant_users.tenant_slug}/{pending_token}",
        )
        assert response.status_code == 409

    for appointment_id in (future["id"], pending["id"]):
        response = await auth_client.get(
            f"{APPOINTMENTS}/{appointment_id}",
            headers=_auth(token),
        )
        assert response.status_code == 200
        assert response.json()["checked_in_at"] is None


async def test_public_checkin_marks_and_audits_within_window(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)
    starts_at = datetime.now(TZ) + timedelta(minutes=10)
    appointment = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=starts_at,
    )
    checkin_token = await _checkin_token(
        auth_client,
        token,
        str(appointment["id"]),
    )
    marked = await auth_client.post(
        f"{CHECKIN}/{tenant_users.tenant_slug}/{checkin_token}"
    )
    assert marked.status_code == 200, marked.text
    assert marked.json()["checked_in_at"] is not None
    assert marked.json()["can_checkin"] is False

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            audit = await session.scalar(
                select(AuditLog).where(
                    AuditLog.tenant_id == tenant_users.tenant_id,
                    AuditLog.action == "public.appointment.checkin",
                    AuditLog.resource_id == appointment["id"],
                )
            )
            assert audit is not None
            assert audit.actor_role == "PUBLIC"
            assert audit.actor_user_id is None
            assert audit.ip_address is not None
    finally:
        await engine.dispose()


async def test_checkin_token_rotates_on_terminal_status_and_reschedule(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)
    day = datetime.now(TZ).date() + timedelta(days=6)
    first = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=datetime.combine(day, time(10), tzinfo=TZ),
    )
    old_token = await _checkin_token(auth_client, token, str(first["id"]))
    cancelled = await auth_client.patch(
        f"{APPOINTMENTS}/{first['id']}",
        headers=_auth(token),
        json={"status": "CANCELLED"},
    )
    assert cancelled.status_code == 200, cancelled.text

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(first["id"]))
            assert row is not None
            assert row.checkin_token != old_token
            terminal_token = row.checkin_token
    finally:
        await engine.dispose()

    for stale in (old_token, terminal_token):
        stale_get = await auth_client.get(
            f"{CHECKIN}/{tenant_users.tenant_slug}/{stale}"
        )
        assert stale_get.status_code == 404

    second = await _book(
        auth_client,
        token,
        client_id=client["id"],
        service_id=str(service["id"]),
        collaborator_id=str(collaborator.user_id),
        starts_at=datetime.combine(day + timedelta(days=1), time(10), tzinfo=TZ),
    )
    reschedule_token = await _checkin_token(
        auth_client,
        token,
        str(second["id"]),
    )
    moved = await auth_client.patch(
        f"{APPOINTMENTS}/{second['id']}",
        headers=_auth(token),
        json={
            "starts_at": datetime.combine(
                day + timedelta(days=2),
                time(11),
                tzinfo=TZ,
            ).isoformat()
        },
    )
    assert moved.status_code == 200, moved.text
    old_link = await auth_client.get(
        f"{CHECKIN}/{tenant_users.tenant_slug}/{reschedule_token}"
    )
    assert old_link.status_code == 404

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            row = await session.get(Appointment, UUID(second["id"]))
            assert row is not None
            assert row.checkin_token != reschedule_token
            new_token = row.checkin_token
    finally:
        await engine.dispose()
    new_link = await auth_client.get(
        f"{CHECKIN}/{tenant_users.tenant_slug}/{new_token}"
    )
    assert new_link.status_code == 200


async def test_public_chat_history_is_bounded_and_ttl_not_extended_when_closed(
    auth_client,
    tenant_users,
    test_redis,
    database_urls,
    monkeypatch,
) -> None:
    monkeypatch.setattr(public_pwa_service, "MAX_PUBLIC_CHAT_MESSAGES", 4)
    monkeypatch.setattr(public_pwa_service, "MAX_PUBLIC_CHAT_HISTORY", 3)
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    session_response = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/sessions"
    )
    assert session_response.status_code == 200, session_response.text
    session_token = session_response.json()["session_token"]
    headers = {"X-Public-Session": session_token}

    first = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/messages",
        headers=headers,
        json={"text": "Olá"},
    )
    assert first.status_code == 200, first.text
    second = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/messages",
        headers=headers,
        json={"text": "Olá"},
    )
    assert second.status_code == 200, second.text
    limited = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/messages",
        headers=headers,
        json={"text": "Olá"},
    )
    assert limited.status_code == 409

    history = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/messages",
        headers=headers,
    )
    assert history.status_code == 200
    assert len(history.json()["messages"]) == 3

    chat_key = (
        f"tenant:{tenant_users.tenant_id}:public:chat:"
        f"{hashlib.sha256(session_token.encode()).hexdigest()}"
    )
    raw_conversation = await test_redis.get(chat_key)
    assert raw_conversation is not None
    conversation_id = UUID(str(raw_conversation))
    await test_redis.expire(chat_key, 5)
    closed = await auth_client.post(
        f"{CONVERSATIONS}/{conversation_id}/close",
        headers=_auth(token),
    )
    assert closed.status_code == 200, closed.text

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            before_count = await session.scalar(
                select(func.count(AiMessage.id)).where(
                    AiMessage.conversation_id == conversation_id
                )
            )
    finally:
        await engine.dispose()

    blocked = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/messages",
        headers=headers,
        json={"text": "Depois de fechado"},
    )
    assert blocked.status_code == 409
    ttl = await test_redis.ttl(chat_key)
    assert ttl <= 5

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            conversation = await session.get(AiConversation, conversation_id)
            assert conversation is not None
            assert conversation.status == ConversationStatus.CLOSED
            after_count = await session.scalar(
                select(func.count(AiMessage.id)).where(
                    AiMessage.conversation_id == conversation_id
                )
            )
            assert int(after_count or 0) == int(before_count or 0)
    finally:
        await engine.dispose()
