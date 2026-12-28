"""Consentimento WhatsApp e opt-out automático via mensagem recebida."""

from datetime import datetime, time, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.models import (
    AiConversation,
    AiMessage,
    AuditLog,
    Client,
    MessageDirection,
    UserRole,
)
from sqlalchemy import select

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
DAY = datetime.now(TZ).date() + timedelta(days=1)
LOGIN = "/api/v1/auth/login"
WEBHOOK = "/api/v1/ai/whatsapp/webhook"
CLIENTS = "/api/v1/clients"
SERVICES = "/api/v1/services"
APPOINTMENTS = "/api/v1/appointments"
SETTINGS = "/api/v1/tenants/settings"
RUN = "/api/v1/automations/run"
RUNS = "/api/v1/automations/runs"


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


async def _webhook(
    auth_client,
    *,
    slug: str,
    phone: str,
    text: str,
):
    return await auth_client.post(
        WEBHOOK,
        headers=_internal(),
        json={"tenant_slug": slug, "phone": phone, "text": text},
    )


def _capture_whatsapp(monkeypatch) -> list[dict[str, object]]:
    sent: list[dict[str, object]] = []

    async def fake_send(**kwargs: object) -> bool:
        sent.append(dict(kwargs))
        return True

    monkeypatch.setattr(
        "app.modules.ai.service.send_whatsapp_message",
        fake_send,
    )
    return sent


def _forbid_ai(monkeypatch) -> None:
    async def forbidden(*args: object, **kwargs: object) -> object:
        raise AssertionError("IA não deveria ser chamada no opt-out")

    monkeypatch.setattr(
        "app.modules.ai.service.run_whatsapp_agent",
        forbidden,
    )
    monkeypatch.setattr(
        "app.modules.ai.service.compose_reply",
        forbidden,
    )


async def _configure_ai(auth_client, token: str) -> None:
    response = await auth_client.patch(
        SETTINGS,
        headers=_auth(token),
        json={
            "ai_provider": "groq",
            "ai_model": "llama-3.3-70b-versatile",
            "ai_api_key": "gsk_teste_opt_out_123",
        },
    )
    assert response.status_code == 200, response.text


async def _create_client(
    auth_client,
    token: str,
    *,
    phone: str,
    whatsapp_opt_in: bool,
) -> dict[str, object]:
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente {uuid4().hex[:6]}",
            "phone": phone,
            "whatsapp_opt_in": whatsapp_opt_in,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_inbound_opt_out_existing_client_disables_consent_and_audits(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    phone = _phone()
    created = await _create_client(
        auth_client,
        token,
        phone=phone,
        whatsapp_opt_in=True,
    )
    await _configure_ai(auth_client, token)
    sent = _capture_whatsapp(monkeypatch)
    _forbid_ai(monkeypatch)

    response = await _webhook(
        auth_client,
        slug=tenant_users.tenant_slug,
        phone=phone,
        text="SAIR",
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "opt_out"
    assert body["reply"].startswith("Pronto!")
    assert "não receberá mais mensagens automáticas" in body["reply"]

    await set_tenant_context(app_session, tenant_users.tenant_id)
    client = await app_session.get(Client, UUID(str(created["id"])))
    assert client is not None
    assert client.whatsapp_opt_in is False
    assert client.automation_paused is True
    assert client.whatsapp_opt_in_at is not None
    assert client.whatsapp_opt_out_at is not None
    assert client.whatsapp_consent_source == "WHATSAPP"
    assert client.whatsapp_consent_terms_version == "v1"

    conversation = await app_session.get(
        AiConversation,
        UUID(str(body["conversation_id"])),
    )
    assert conversation is not None
    assert conversation.client_id == client.id
    assert conversation.last_inbound_at is not None
    messages = (
        await app_session.scalars(
            select(AiMessage)
            .where(AiMessage.conversation_id == conversation.id)
            .order_by(AiMessage.created_at)
        )
    ).all()
    assert len(messages) == 2
    assert messages[0].direction is MessageDirection.INBOUND
    assert messages[0].content == "SAIR"
    assert messages[1].direction is MessageDirection.OUTBOUND
    assert messages[1].intent == "opt_out"
    assert messages[1].content == body["reply"]

    audits = (
        await app_session.scalars(
            select(AuditLog).where(
                AuditLog.action == "client.whatsapp_opt_out"
            )
        )
    ).all()
    assert len(audits) == 1
    audit = audits[0]
    assert audit.actor_user_id is None
    assert audit.actor_role == "SYSTEM"
    assert audit.resource_type == "client"
    assert audit.resource_id == str(client.id)
    details = dict(audit.details or {})
    assert details == {
        "source": "WHATSAPP",
        "whatsapp_opt_in": False,
        "automation_paused": True,
    }
    assert phone not in str(details)
    assert "SAIR" not in str(details)
    await app_session.rollback()

    assert len(sent) == 1
    assert sent[0]["phone"] == phone
    assert sent[0]["text"] == body["reply"]


async def test_inbound_opt_out_without_client_creates_minimal_record(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    await _login(auth_client, owner)
    phone = _phone()
    sent = _capture_whatsapp(monkeypatch)
    _forbid_ai(monkeypatch)

    response = await _webhook(
        auth_client,
        slug=tenant_users.tenant_slug,
        phone=phone,
        text="PARAR",
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["intent"] == "opt_out"

    await set_tenant_context(app_session, tenant_users.tenant_id)
    client = await app_session.scalar(
        select(Client).where(Client.phone == phone)
    )
    assert client is not None
    assert client.full_name == "Contato WhatsApp"
    assert client.phone == phone
    assert client.score == 100
    assert client.is_blocked is False
    assert client.whatsapp_opt_in is False
    assert client.automation_paused is True
    assert client.whatsapp_opt_in_at is None
    assert client.whatsapp_opt_out_at is not None
    assert client.whatsapp_consent_source == "WHATSAPP"
    assert client.whatsapp_consent_terms_version == "v1"

    conversation = await app_session.get(
        AiConversation,
        UUID(str(body["conversation_id"])),
    )
    assert conversation is not None
    assert conversation.client_id == client.id
    assert conversation.last_inbound_at is not None
    messages = (
        await app_session.scalars(
            select(AiMessage)
            .where(AiMessage.conversation_id == conversation.id)
            .order_by(AiMessage.created_at)
        )
    ).all()
    assert len(messages) == 2
    assert messages[0].content == "PARAR"
    assert messages[1].intent == "opt_out"

    audit = await app_session.scalar(
        select(AuditLog).where(
            AuditLog.action == "client.whatsapp_opt_out"
        )
    )
    assert audit is not None
    assert audit.actor_role == "SYSTEM"
    await app_session.rollback()

    assert len(sent) == 1
    assert sent[0]["phone"] == phone


async def test_cancelar_agendamento_is_not_opt_out(
    auth_client,
    tenant_users,
    app_session,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    phone = _phone()
    created = await _create_client(
        auth_client,
        token,
        phone=phone,
        whatsapp_opt_in=True,
    )
    _capture_whatsapp(monkeypatch)

    for text in ("Quero cancelar agendamento", "Preciso cancelar horário"):
        response = await _webhook(
            auth_client,
            slug=tenant_users.tenant_slug,
            phone=phone,
            text=text,
        )
        assert response.status_code == 200, response.text
        assert response.json()["intent"] != "opt_out"

    await set_tenant_context(app_session, tenant_users.tenant_id)
    client = await app_session.get(Client, UUID(str(created["id"])))
    assert client is not None
    assert client.whatsapp_opt_in is True
    assert client.automation_paused is False
    assert client.whatsapp_opt_out_at is None
    opt_out_audits = (
        await app_session.scalars(
            select(AuditLog).where(
                AuditLog.action == "client.whatsapp_opt_out"
            )
        )
    ).all()
    assert opt_out_audits == []
    await app_session.rollback()


async def test_automation_is_skipped_after_inbound_opt_out(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "whatsapp_provider", "mock")
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    suffix = uuid4().hex[:6]
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço OptOut {suffix}",
            "duration_minutes": 30,
            "buffer_minutes": 0,
            "price": "80.00",
            "cost": "10.00",
        },
    )
    assert service.status_code == 201, service.text
    phone = _phone()
    client = await _create_client(
        auth_client,
        token,
        phone=phone,
        whatsapp_opt_in=True,
    )
    appointment = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client["id"],
            "service_id": service.json()["id"],
            "collaborator_id": str(collaborator.user_id),
            "starts_at": datetime.combine(
                DAY,
                time(10),
                tzinfo=TZ,
            ).isoformat(),
        },
    )
    assert appointment.status_code == 201, appointment.text

    opted_out = await _webhook(
        auth_client,
        slug=tenant_users.tenant_slug,
        phone=phone,
        text="STOP",
    )
    assert opted_out.status_code == 200, opted_out.text
    assert opted_out.json()["intent"] == "opt_out"

    executed = await auth_client.post(RUN, headers=_auth(token))
    assert executed.status_code == 200, executed.text
    runs = await auth_client.get(RUNS, headers=_auth(token))
    assert runs.status_code == 200, runs.text
    appointment_runs = [
        item
        for item in runs.json()
        if item["appointment_id"] == appointment.json()["id"]
    ]
    assert appointment_runs
    assert any(item["status"] == "SKIPPED" for item in appointment_runs)
    assert not any(
        item["status"] in ("SENT", "FAILED") for item in appointment_runs
    )
    assert all(
        item["error"] == "Preferência de contato do cliente"
        for item in appointment_runs
        if item["status"] == "SKIPPED"
    )
