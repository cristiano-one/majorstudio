"""Regressões de segurança da MAJOR IA (Agente 3): RBAC, drafts e limites."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.auth.dependencies import Principal
from app.db.rls import set_tenant_context
from app.models import Client, UserRole
from app.modules.agenda.service import InvalidAppointmentError
from app.modules.ai.agent import (
    AgentDeps,
    _find_clients,
    consultar_cliente,
    criar_rascunho_agendamento,
    criar_rascunho_cancelamento,
    criar_rascunho_reagendamento,
)
from app.modules.ai.commands import (
    AiCommandExecutionError,
    confirm_draft,
)
from app.modules.ai.drafts import (
    DraftKind,
    consume_draft,
    load_draft,
    store_draft,
)
from pydantic_ai.exceptions import ModelNotFoundError
from pydantic_ai.messages import (
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
DAY = date(2027, 2, 10)
LOGIN = "/api/v1/auth/login"
USERS = "/api/v1/users"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
APPOINTMENTS = "/api/v1/appointments"
SETTINGS = "/api/v1/tenants/settings"
COMMAND = "/api/v1/ai/command"
COMMAND_CONFIRM = "/api/v1/ai/command/confirm"
TRANSCRIBE = "/api/v1/ai/command/transcribe"
SIMULATE = "/api/v1/ai/whatsapp/simulate"
CONVERSATIONS = "/api/v1/ai/conversations"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _phone() -> str:
    return f"119{uuid4().int % 10**8:08d}"


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime.combine(DAY, time(hour, minute), tzinfo=TZ).astimezone(UTC)


def _principal(user) -> Principal:
    now = datetime.now(UTC)
    return Principal(
        user_id=user.user_id,
        tenant_id=user.tenant_id,
        role=user.role,
        jti="test-jti",
        issued_at=now,
        expires_at=now + timedelta(hours=1),
    )


def _deps(
    session: AsyncSession,
    redis: Redis,
    principal: Principal,
) -> AgentDeps:
    return AgentDeps(
        session=session,
        redis=redis,
        principal=principal,
        tenant=None,  # type: ignore[arg-type]
        tenant_settings=None,  # type: ignore[arg-type]
        today=DAY,
    )


def _ctx(deps: AgentDeps) -> SimpleNamespace:
    return SimpleNamespace(deps=deps)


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


async def _create_collaborator(auth_client, token: str) -> dict[str, object]:
    suffix = uuid4().hex[:8]
    response = await auth_client.post(
        USERS,
        headers=_auth(token),
        json={
            "full_name": f"Colaborador {suffix}",
            "email": f"colab-{suffix}@example.com",
            "password": "senha-forte-123",
            "role": "COLLABORATOR",
            "commission_percentage": "40.00",
            "commission_base": "GROSS",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_service(auth_client, token: str) -> dict[str, object]:
    response = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço {uuid4().hex[:6]}",
            "duration_minutes": 60,
            "buffer_minutes": 10,
            "price": "120.00",
            "cost": "20.00",
            "requires_deposit": False,
            "show_average_price": True,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_client(
    auth_client,
    token: str,
    *,
    full_name: str | None = None,
    phone: str | None = None,
) -> dict[str, object]:
    suffix = uuid4().hex[:8]
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": full_name or f"Cliente {suffix}",
            "phone": phone or _phone(),
            "email": f"cliente-{suffix}@example.com",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_appointment(
    auth_client,
    token: str,
    *,
    client_id: object,
    service_id: object,
    collaborator_id: object,
    starts_at: datetime,
) -> dict[str, object]:
    response = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": str(client_id),
            "service_id": str(service_id),
            "collaborator_id": str(collaborator_id),
            "starts_at": starts_at.isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_collaborator_reschedule_and_cancel_errors_hide_other_appointments(
    auth_client,
    tenant_users,
    app_session,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    primary = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    second = await _create_collaborator(auth_client, token)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)

    # Agendamento do cliente com outro profissional (fora do escopo).
    await _create_appointment(
        auth_client,
        token,
        client_id=client["id"],
        service_id=service["id"],
        collaborator_id=second["id"],
        starts_at=_at(14),
    )
    # Agendamento do próprio colaborador.
    await _create_appointment(
        auth_client,
        token,
        client_id=client["id"],
        service_id=service["id"],
        collaborator_id=primary.user_id,
        starts_at=_at(10),
    )
    await set_tenant_context(app_session, owner.tenant_id)
    deps = _deps(app_session, test_redis, _principal(primary))
    ctx = _ctx(deps)

    reschedule = await criar_rascunho_reagendamento(
        ctx,
        cliente=str(client["full_name"]),
        nova_data_hora=f"{DAY.isoformat()} 16:00",
        data_hora_atual=f"{DAY.isoformat()} 13:00",
    )
    assert "14:00" not in reschedule
    assert "10:00" in reschedule

    cancel = await criar_rascunho_cancelamento(
        ctx,
        cliente=str(client["full_name"]),
        data_hora=f"{DAY.isoformat()} 13:00",
    )
    assert "14:00" not in cancel
    assert "10:00" in cancel

    # Somente o agendamento do outro profissional: nada é listado.
    other_client = await _create_client(auth_client, token)
    await _create_appointment(
        auth_client,
        token,
        client_id=other_client["id"],
        service_id=service["id"],
        collaborator_id=second["id"],
        starts_at=_at(16, 30),
    )
    isolated = await criar_rascunho_cancelamento(
        ctx,
        cliente=str(other_client["full_name"]),
    )
    assert "16:30" not in isolated
    assert "não tem agendamentos futuros" in isolated
    assert deps.drafts == []


async def test_collaborator_phone_lookup_is_not_an_oracle(
    auth_client,
    tenant_users,
    app_session,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    phone = _phone()
    client = await _create_client(
        auth_client,
        token,
        full_name="Cliente Sigiloso",
        phone=phone,
    )
    await set_tenant_context(app_session, owner.tenant_id)

    collab_deps = _deps(app_session, test_redis, _principal(collaborator))
    collab_ctx = _ctx(collab_deps)
    assert await _find_clients(collab_deps, phone) == []
    assert await _find_clients(collab_deps, phone[-8:]) == []
    reply = await consultar_cliente(collab_ctx, termo=phone[-8:])
    assert "Nenhum cliente encontrado" in reply
    assert str(client["full_name"]) not in reply

    by_name = await consultar_cliente(collab_ctx, termo="Cliente Sigiloso")
    assert "Cliente Sigiloso" in by_name
    assert phone not in by_name

    owner_deps = _deps(app_session, test_redis, _principal(owner))
    found = await _find_clients(owner_deps, phone[-8:])
    assert found and found[0].full_name == "Cliente Sigiloso"


async def test_collaborator_cannot_create_client_via_confirm_draft(
    auth_client,
    tenant_users,
    app_session,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    await set_tenant_context(app_session, owner.tenant_id)

    deps = _deps(app_session, test_redis, _principal(collaborator))
    result = await criar_rascunho_agendamento(
        _ctx(deps),
        cliente="Lúcia Nova",
        telefone="11988887777",
        servico=str(service["name"]),
        data_hora=f"{DAY.isoformat()} 18:00",
    )
    assert "Rascunho criado" in result
    assert len(deps.drafts) == 1
    draft_id = deps.drafts[0].id

    with pytest.raises(AiCommandExecutionError, match="permissão"):
        await confirm_draft(
            app_session,
            test_redis,
            principal=_principal(collaborator),
            draft_id=draft_id,
        )

    await app_session.rollback()
    await set_tenant_context(app_session, owner.tenant_id)
    created = await app_session.scalar(
        select(Client).where(Client.full_name == "Lúcia Nova")
    )
    assert created is None
    # O rascunho não foi perdido na falha antes do commit.
    assert (
        await load_draft(
            test_redis,
            tenant_id=owner.tenant_id,
            draft_id=draft_id,
        )
        is not None
    )


async def test_non_owner_model_fallback_is_not_persisted(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    admin = tenant_users.users[UserRole.ADMIN]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    owner_token = await _login(auth_client, owner)
    saved = await auth_client.patch(
        SETTINGS,
        headers=_auth(owner_token),
        json={
            "ai_provider": "groq",
            "ai_model": "modelo-inexistente",
            "ai_fallback_model": "openai/gpt-oss-20b",
            "ai_api_key": "gsk_test_key",
        },
    )
    assert saved.status_code == 200, saved.text

    messages_json = ModelMessagesTypeAdapter.dump_json(
        [
            ModelRequest(parts=[UserPromptPart(content="Qual a agenda?")]),
            ModelResponse(parts=[TextPart(content="Agenda consultada.")]),
        ]
    )
    calls: list[str] = []

    async def fake_run(**kwargs: object) -> tuple[str, list[object], bytes]:
        deps = kwargs["deps"]
        model = deps.tenant_settings.ai_model  # type: ignore[attr-defined]
        calls.append(model)
        if model == "modelo-inexistente":
            raise ModelNotFoundError("modelo-inexistente", "model not found")
        return "Agenda consultada.", [], messages_json

    async def fake_list_chat_models(tenant_settings: object) -> list[str]:
        return ["openai/gpt-oss-20b", "llama-3.1-8b-instant"]

    monkeypatch.setattr("app.modules.ai.commands.run_command_agent", fake_run)
    monkeypatch.setattr(
        "app.modules.ai.commands.list_chat_models",
        fake_list_chat_models,
    )

    for user in (admin, collaborator):
        token = await _login(auth_client, user)
        response = await auth_client.post(
            COMMAND,
            headers=_auth(token),
            json={"text": "Agende a cliente Lúcia amanhã às 18h"},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert "Agenda consultada." in body["reply"]
        assert "openai/gpt-oss-20b" in body["reply"]
        assert "temporariamente" in body["reply"]

    assert calls == [
        "modelo-inexistente",
        "openai/gpt-oss-20b",
        "modelo-inexistente",
        "openai/gpt-oss-20b",
    ]
    settings = await auth_client.get(SETTINGS, headers=_auth(owner_token))
    assert settings.status_code == 200
    assert settings.json()["ai_model"] == "modelo-inexistente"


async def test_ai_command_rate_limit_and_in_flight_concurrency(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    monkeypatch.setattr(
        "app.modules.ai.rate_limit.AI_COMMAND_RATE_LIMIT_MAX",
        2,
    )
    monkeypatch.setattr(
        "app.modules.ai.rate_limit.AI_COMMAND_TENANT_RATE_LIMIT_MAX",
        100,
    )

    async def fast_run(
        session: object,
        redis: object,
        *,
        principal: object,
        text: str,
        conversation_id: object = None,
    ) -> tuple[str, list[object], UUID]:
        del session, redis, principal, text
        return "ok", [], conversation_id or uuid4()

    monkeypatch.setattr("app.api.routes.ai.run_command", fast_run)
    for _ in range(2):
        ok = await auth_client.post(
            COMMAND,
            headers=_auth(token),
            json={"text": "Qual a agenda?"},
        )
        assert ok.status_code == 200, ok.text
    blocked = await auth_client.post(
        COMMAND,
        headers=_auth(token),
        json={"text": "Qual a agenda?"},
    )
    assert blocked.status_code == 429
    assert "retry-after" in blocked.headers

    # In-flight: uma segunda chamada concorrente é recusada e o slot libera.
    owner2 = tenant_users.users[UserRole.ADMIN]
    token2 = await _login(auth_client, owner2)
    monkeypatch.setattr(
        "app.modules.ai.rate_limit.AI_COMMAND_RATE_LIMIT_MAX",
        100,
    )
    started = asyncio.Event()
    release = asyncio.Event()

    async def slow_run(
        session: object,
        redis: object,
        *,
        principal: object,
        text: str,
        conversation_id: object = None,
    ) -> tuple[str, list[object], UUID]:
        del session, redis, principal, text
        started.set()
        await release.wait()
        return "ok", [], conversation_id or uuid4()

    monkeypatch.setattr("app.api.routes.ai.run_command", slow_run)
    task = asyncio.create_task(
        auth_client.post(
            COMMAND,
            headers=_auth(token2),
            json={"text": "Qual a agenda?"},
        )
    )
    await asyncio.wait_for(started.wait(), 5)
    concurrent = await auth_client.post(
        COMMAND,
        headers=_auth(token2),
        json={"text": "Qual a agenda?"},
    )
    assert concurrent.status_code == 429
    assert "andamento" in concurrent.json()["detail"]
    release.set()
    assert (await asyncio.wait_for(task, 5)).status_code == 200


async def test_ai_transcribe_rate_limit(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    monkeypatch.setattr(
        "app.modules.ai.rate_limit.AI_TRANSCRIBE_RATE_LIMIT_MAX",
        1,
    )
    monkeypatch.setattr(
        "app.modules.ai.rate_limit.AI_TRANSCRIBE_TENANT_RATE_LIMIT_MAX",
        100,
    )

    async def fake_transcribe(*args: object, **kwargs: object) -> str:
        del args, kwargs
        return "marcar às 18h"

    monkeypatch.setattr(
        "app.api.routes.ai.transcribe_command_audio",
        fake_transcribe,
    )
    files = {"file": ("audio.webm", b"fake-audio", "audio/webm")}
    first = await auth_client.post(TRANSCRIBE, headers=_auth(token), files=files)
    assert first.status_code == 200, first.text
    second = await auth_client.post(TRANSCRIBE, headers=_auth(token), files=files)
    assert second.status_code == 429


async def test_whatsapp_human_state_stops_automatic_replies_and_preserves_note(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    phone = _phone()

    first = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={"phone": phone, "text": "Quero desconto no procedimento"},
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["intent"] == "approval"
    assert first_body["status"] == "HUMAN"
    conversation_id = first_body["conversation_id"]

    before = await auth_client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=_auth(token),
    )
    assert before.status_code == 200
    before_body = before.json()
    assert before_body["needs_approval"] is True
    assert before_body["approval_note"] == "Quero desconto no procedimento"
    outbound_before = [
        item for item in before_body["messages"] if item["direction"] == "OUTBOUND"
    ]

    # Novo marcador durante aprovação pendente não pode gerar resposta nem
    # sobrescrever o approval_note existente.
    second = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={"phone": phone, "text": "Sem cobrar, por favor"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["reply"] == ""
    assert second.json()["intent"] == "human"
    assert second.json()["status"] == "HUMAN"

    after = await auth_client.get(
        f"{CONVERSATIONS}/{conversation_id}",
        headers=_auth(token),
    )
    after_body = after.json()
    assert after_body["approval_note"] == "Quero desconto no procedimento"
    assert after_body["needs_approval"] is True
    outbound_after = [
        item for item in after_body["messages"] if item["direction"] == "OUTBOUND"
    ]
    assert len(outbound_after) == len(outbound_before)
    assert after_body["messages"][-1]["direction"] == "INBOUND"
    assert after_body["messages"][-1]["content"] == "Sem cobrar, por favor"

    # Também bloqueia durante takeover HUMANO (sem aprovação pendente).
    phone2 = _phone()
    human = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={"phone": phone2, "text": "Quero falar com atendente"},
    )
    assert human.json()["status"] == "HUMAN"
    conv2 = human.json()["conversation_id"]
    during = await auth_client.post(
        SIMULATE,
        headers=_auth(token),
        json={"phone": phone2, "text": "Olá"},
    )
    assert during.json()["reply"] == ""
    assert during.json()["intent"] == "human"
    detail2 = await auth_client.get(
        f"{CONVERSATIONS}/{conv2}",
        headers=_auth(token),
    )
    assert all(
        item["direction"] == "INBOUND" or item["intent"] != "greeting"
        for item in detail2.json()["messages"]
    )


async def test_confirm_draft_restores_draft_on_failure_and_releases_own_lock(
    auth_client,
    tenant_users,
    app_session,
    test_redis,
    monkeypatch,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    service = await _create_service(auth_client, token)
    client = await _create_client(auth_client, token)
    await set_tenant_context(app_session, owner.tenant_id)
    deps = _deps(app_session, test_redis, _principal(owner))
    result = await criar_rascunho_agendamento(
        _ctx(deps),
        cliente=str(client["full_name"]),
        servico=str(service["name"]),
        data_hora=f"{DAY.isoformat()} 16:00",
    )
    assert "Rascunho criado" in result
    draft_id = deps.drafts[0].id
    lock_key = f"tenant:{owner.tenant_id}:ai:draft:{draft_id}:confirm"

    async def failing_create(*args: object, **kwargs: object):
        del args, kwargs
        raise InvalidAppointmentError("falha simulada")

    monkeypatch.setattr(
        "app.modules.ai.commands.create_appointment",
        failing_create,
    )
    with pytest.raises(AiCommandExecutionError):
        await confirm_draft(
            app_session,
            test_redis,
            principal=_principal(owner),
            draft_id=draft_id,
        )
    restored = await load_draft(
        test_redis,
        tenant_id=owner.tenant_id,
        draft_id=draft_id,
    )
    assert restored is not None and restored.id == draft_id
    assert await test_redis.get(lock_key) is None

    # Lock de outro dono não é apagado pelo finally (compare-and-delete).
    async def hijack_lock_create(*args: object, **kwargs: object):
        del args, kwargs
        await test_redis.set(lock_key, "outro-dono", ex=30)
        raise InvalidAppointmentError("falha simulada")

    monkeypatch.setattr(
        "app.modules.ai.commands.create_appointment",
        hijack_lock_create,
    )
    with pytest.raises(AiCommandExecutionError):
        await confirm_draft(
            app_session,
            test_redis,
            principal=_principal(owner),
            draft_id=draft_id,
        )
    assert await test_redis.get(lock_key) == "outro-dono"
    await test_redis.delete(lock_key)


async def test_consume_draft_is_atomic_single_use(test_redis) -> None:
    tenant_id = uuid4()
    user_id = uuid4()
    created = await store_draft(
        test_redis,
        tenant_id=tenant_id,
        user_id=user_id,
        kind=DraftKind.SCHEDULE,
        summary="Teste",
        payload={"x": "1"},
    )
    first = await consume_draft(
        test_redis,
        tenant_id=tenant_id,
        draft_id=created.id,
    )
    assert first is not None and first[0].id == created.id
    assert (
        await consume_draft(
            test_redis,
            tenant_id=tenant_id,
            draft_id=created.id,
        )
        is None
    )
    assert (
        await load_draft(
            test_redis,
            tenant_id=tenant_id,
            draft_id=created.id,
        )
        is None
    )
