"""Janela de 24h, templates Meta e bloqueio de texto livre no WhatsApp."""

from datetime import UTC, datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.models import (
    AiConversation,
    AutomationRun,
    AutomationRunStatus,
    ConversationStatus,
    UserRole,
)
from app.modules.automations.service import run_due
from app.modules.whatsapp.policy import (
    get_last_inbound_at,
    is_within_customer_service_window,
)
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
DAY = datetime.now(TZ).date() + timedelta(days=10)
LOGIN = "/api/v1/auth/login"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
RULES = "/api/v1/automations/rules"
CONVERSATIONS = "/api/v1/ai/conversations"
SIMULATE = "/api/v1/ai/whatsapp/simulate"
WINDOW_DETAIL = "Janela de 24 horas encerrada: use um template aprovado."
NO_TEMPLATE_ERROR = (
    "Fora da janela 24h: template aprovado não configurado"
)


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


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


async def _seed_conversation(
    session,
    *,
    tenant_id: UUID,
    phone: str,
    last_inbound_at: datetime | None,
) -> None:
    await set_tenant_context(session, tenant_id)
    session.add(
        AiConversation(
            tenant_id=tenant_id,
            phone=phone,
            channel="WHATSAPP",
            status=ConversationStatus.OPEN,
            last_message_at=last_inbound_at or datetime.now(UTC),
            last_inbound_at=last_inbound_at,
        )
    )
    await session.commit()
    await set_tenant_context(session, tenant_id)


async def _set_last_inbound(
    session,
    *,
    tenant_id: UUID,
    conversation_id: UUID,
    at: datetime,
) -> None:
    await set_tenant_context(session, tenant_id)
    conversation = await session.get(AiConversation, conversation_id)
    assert conversation is not None
    conversation.last_inbound_at = at
    await session.commit()
    await set_tenant_context(session, tenant_id)


async def _appointment_fixture(
    auth_client,
    token: str,
    collaborator_id: object,
    *,
    client_name: str | None = None,
    service_name: str | None = None,
    hour: int = 10,
) -> dict[str, str]:
    suffix = uuid4().hex[:6]
    phone = _phone()
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": service_name or f"Serviço {suffix}",
            "duration_minutes": 30,
            "buffer_minutes": 0,
            "price": "80.00",
            "cost": "10.00",
        },
    )
    assert service.status_code == 201, service.text
    client = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": client_name or f"Cliente {suffix}",
            "phone": phone,
            "whatsapp_opt_in": True,
        },
    )
    assert client.status_code == 201, client.text
    appointment = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client.json()["id"],
            "service_id": service.json()["id"],
            "collaborator_id": str(collaborator_id),
            "starts_at": datetime.combine(
                DAY,
                time(hour),
                tzinfo=TZ,
            ).isoformat(),
        },
    )
    assert appointment.status_code == 201, appointment.text
    return {
        "phone": phone,
        "client_id": str(client.json()["id"]),
        "service_id": str(service.json()["id"]),
        "service_name": str(service.json()["name"]),
        "appointment_id": str(appointment.json()["id"]),
    }


def _patch_senders(monkeypatch) -> tuple[list[dict], list[dict]]:
    text_calls: list[dict] = []
    template_calls: list[dict] = []

    async def fake_text(**kwargs: object) -> bool:
        text_calls.append(dict(kwargs))
        return True

    async def fake_template(**kwargs: object) -> bool:
        template_calls.append(dict(kwargs))
        return True

    monkeypatch.setattr(
        "app.modules.automations.service.send_whatsapp_message",
        fake_text,
    )
    monkeypatch.setattr(
        "app.modules.automations.service.send_whatsapp_template",
        fake_template,
    )
    return text_calls, template_calls


async def test_inbound_updates_last_inbound_at_and_get_is_tenant_scoped(
    auth_client,
    tenant_users,
    auth_user,
    app_session,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    phone = _phone()

    simulated = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={"phone": phone, "text": "Oi, quero agendar"},
    )
    assert simulated.status_code == 200, simulated.text
    conversation_id = UUID(simulated.json()["conversation_id"])

    await set_tenant_context(app_session, tenant_users.tenant_id)
    conversation = await app_session.get(AiConversation, conversation_id)
    assert conversation is not None
    assert conversation.last_inbound_at is not None
    assert is_within_customer_service_window(conversation.last_inbound_at)
    assert conversation.last_inbound_at.tzinfo is not None

    formatted = f"({phone[:2]}) {phone[2:7]}-{phone[7:]}"
    last_inbound = await get_last_inbound_at(app_session, phone=formatted)
    assert last_inbound == conversation.last_inbound_at
    await app_session.rollback()

    # Outro tenant, mesmo telefone: RLS retorna vazio.
    await set_tenant_context(app_session, auth_user.tenant_id)
    assert await get_last_inbound_at(app_session, phone=phone) is None
    await app_session.rollback()


async def test_automation_within_window_sends_free_text(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "whatsapp_provider", "mock")
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    fixture = await _appointment_fixture(
        auth_client,
        token,
        collaborator.user_id,
    )
    moment = datetime.now(UTC) + timedelta(seconds=1)
    await _seed_conversation(
        app_session,
        tenant_id=tenant_users.tenant_id,
        phone=fixture["phone"],
        last_inbound_at=moment - timedelta(hours=1),
    )
    text_calls, template_calls = _patch_senders(monkeypatch)

    await set_tenant_context(app_session, tenant_users.tenant_id)
    result = await run_due(
        app_session,
        tenant_id=tenant_users.tenant_id,
        now=moment,
    )

    assert result["sent"] >= 1
    assert any(
        call["phone"] == fixture["phone"] for call in text_calls
    )
    assert template_calls == []
    runs = (
        await app_session.scalars(
            select(AutomationRun).where(
                AutomationRun.appointment_id
                == UUID(fixture["appointment_id"])
            )
        )
    ).all()
    assert any(run.status == AutomationRunStatus.SENT for run in runs)


async def test_automation_outside_window_without_template_skips(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    fixture = await _appointment_fixture(
        auth_client,
        token,
        collaborator.user_id,
    )
    moment = datetime.now(UTC) + timedelta(seconds=1)
    await _seed_conversation(
        app_session,
        tenant_id=tenant_users.tenant_id,
        phone=fixture["phone"],
        last_inbound_at=moment - timedelta(hours=25),
    )
    text_calls, template_calls = _patch_senders(monkeypatch)

    await set_tenant_context(app_session, tenant_users.tenant_id)
    result = await run_due(
        app_session,
        tenant_id=tenant_users.tenant_id,
        now=moment,
    )

    assert result["skipped"] >= 1
    assert text_calls == []
    assert template_calls == []
    runs = (
        await app_session.scalars(
            select(AutomationRun).where(
                AutomationRun.appointment_id
                == UUID(fixture["appointment_id"])
            )
        )
    ).all()
    skipped = [run for run in runs if run.status == AutomationRunStatus.SKIPPED]
    assert skipped
    assert all(run.error == NO_TEMPLATE_ERROR for run in skipped)


async def test_automation_outside_window_sends_configured_template(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    fixture = await _appointment_fixture(
        auth_client,
        token,
        collaborator.user_id,
        client_name="Ana Souza",
        service_name="Corte Premium",
    )
    rules = await auth_client.get(RULES, headers=_auth(token))
    assert rules.status_code == 200, rules.text
    booking_rule = next(
        item
        for item in rules.json()
        if item["trigger"] == "BOOKING_CONFIRMATION"
    )
    assert booking_rule["meta_template_name"] is None
    assert booking_rule["meta_template_language"] == "pt_BR"
    assert booking_rule["meta_template_params"] is None

    updated = await auth_client.patch(
        f"{RULES}/{booking_rule['id']}",
        headers=_auth(token),
        json={
            "meta_template_name": "confirmacao_agendamento",
            "meta_template_language": "pt_BR",
            "meta_template_params": "first_name,service,date,time",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["meta_template_name"] == "confirmacao_agendamento"
    assert updated.json()["meta_template_params"] == (
        "first_name,service,date,time"
    )

    moment = datetime.now(UTC) + timedelta(seconds=1)
    await _seed_conversation(
        app_session,
        tenant_id=tenant_users.tenant_id,
        phone=fixture["phone"],
        last_inbound_at=moment - timedelta(hours=25),
    )
    text_calls, template_calls = _patch_senders(monkeypatch)

    await set_tenant_context(app_session, tenant_users.tenant_id)
    result = await run_due(
        app_session,
        tenant_id=tenant_users.tenant_id,
        now=moment,
    )

    assert result["sent"] >= 1
    assert text_calls == []
    matching = [
        call
        for call in template_calls
        if call["phone"] == fixture["phone"]
    ]
    assert len(matching) == 1
    call = matching[0]
    assert call["template_name"] == "confirmacao_agendamento"
    assert call["language_code"] == "pt_BR"
    assert call["body_parameters"] == [
        "Ana",
        "Corte Premium",
        DAY.strftime("%d/%m/%Y"),
        "10:00",
    ]
    runs = (
        await app_session.scalars(
            select(AutomationRun).where(
                AutomationRun.appointment_id
                == UUID(fixture["appointment_id"])
            )
        )
    ).all()
    sent_runs = [
        run
        for run in runs
        if run.status == AutomationRunStatus.SENT and run.sent_at is not None
    ]
    assert sent_runs


async def test_patch_rule_updates_meta_template_fields_and_validates(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    collaborator_token = await _login(auth_client, collaborator)
    rules = await auth_client.get(RULES, headers=_auth(token))
    assert rules.status_code == 200
    rule = next(
        item for item in rules.json() if item["trigger"] == "REMINDER_2H"
    )

    forbidden = await auth_client.patch(
        f"{RULES}/{rule['id']}",
        headers=_auth(collaborator_token),
        json={"meta_template_name": "lembrete"},
    )
    assert forbidden.status_code == 403

    updated = await auth_client.patch(
        f"{RULES}/{rule['id']}",
        headers=_auth(token),
        json={
            "meta_template_name": "lembrete_agendamento",
            "meta_template_language": "en_US",
            "meta_template_params": "first_name,time",
        },
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["meta_template_name"] == "lembrete_agendamento"
    assert body["meta_template_language"] == "en_US"
    assert body["meta_template_params"] == "first_name,time"

    for invalid_params in (
        "first_name,variavel_desconhecida",
        "first_name,,time",
        "first_name,",
    ):
        invalid = await auth_client.patch(
            f"{RULES}/{rule['id']}",
            headers=_auth(token),
            json={"meta_template_params": invalid_params},
        )
        assert invalid.status_code == 422, invalid.text

    cleared = await auth_client.patch(
        f"{RULES}/{rule['id']}",
        headers=_auth(token),
        json={
            "meta_template_name": None,
            "meta_template_language": "pt_BR",
            "meta_template_params": None,
        },
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["meta_template_name"] is None
    assert cleared.json()["meta_template_language"] == "pt_BR"
    assert cleared.json()["meta_template_params"] is None


async def test_human_message_and_approve_enforce_24h_window(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    simulated = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={
            "phone": _phone(),
            "text": "Estou doente, consigo remarcar sem cobrar a taxa?",
        },
    )
    assert simulated.status_code == 200, simulated.text
    body = simulated.json()
    assert body["status"] == "HUMAN"
    conversation_id = UUID(body["conversation_id"])

    sent: list[dict[str, object]] = []

    async def fake_send(**kwargs: object) -> bool:
        sent.append(dict(kwargs))
        return True

    monkeypatch.setattr(
        "app.modules.ai.service.send_whatsapp_message",
        fake_send,
    )
    detail = await auth_client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=_auth(token),
    )
    assert detail.status_code == 200
    assert len(detail.json()["messages"]) == 2
    assert detail.json()["needs_approval"] is True

    await _set_last_inbound(
        app_session,
        tenant_id=tenant_users.tenant_id,
        conversation_id=conversation_id,
        at=datetime.now(UTC) - timedelta(hours=25),
    )

    reply = await auth_client.post(
        f"{CONVERSATIONS}/{conversation_id}/messages",
        headers=_auth(token),
        json={"content": "Olá, aqui é a recepção."},
    )
    assert reply.status_code == 409, reply.text
    assert reply.json()["detail"] == WINDOW_DETAIL

    approved = await auth_client.post(
        f"{CONVERSATIONS}/{conversation_id}/approve",
        headers=_auth(token),
    )
    assert approved.status_code == 409, approved.text
    assert approved.json()["detail"] == WINDOW_DETAIL

    unchanged = await auth_client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=_auth(token),
    )
    assert unchanged.status_code == 200
    assert len(unchanged.json()["messages"]) == 2
    assert unchanged.json()["needs_approval"] is True
    assert unchanged.json()["status"] == "HUMAN"
    assert sent == []

    await _set_last_inbound(
        app_session,
        tenant_id=tenant_users.tenant_id,
        conversation_id=conversation_id,
        at=datetime.now(UTC) - timedelta(minutes=5),
    )
    reply_ok = await auth_client.post(
        f"{CONVERSATIONS}/{conversation_id}/messages",
        headers=_auth(token),
        json={"content": "Olá, aqui é a recepção."},
    )
    assert reply_ok.status_code == 201, reply_ok.text
    assert reply_ok.json()["direction"] == "OUTBOUND"
    assert len(sent) == 1
    assert sent[0]["text"] == "Olá, aqui é a recepção."

    approved_ok = await auth_client.post(
        f"{CONVERSATIONS}/{conversation_id}/approve",
        headers=_auth(token),
    )
    assert approved_ok.status_code == 200, approved_ok.text
    assert approved_ok.json()["needs_approval"] is False
    assert approved_ok.json()["status"] == "OPEN"
    assert approved_ok.json()["messages"][-1]["intent"] == "approval"
    assert len(sent) == 2
