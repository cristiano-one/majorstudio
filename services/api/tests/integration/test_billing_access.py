"""Enforcement de acesso por billing e worker/scheduler de billing."""

import hashlib
import hmac
import json
from datetime import UTC, date, datetime, time, timedelta
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.models import (
    AiConversation,
    AuditLog,
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantWhatsAppAccount,
    UserRole,
    WhatsAppConnectionStatus,
)
from app.modules.billing.access import TENANT_ACCESS_BLOCKED_DETAIL
from app.workers import billing_access
from sqlalchemy import func, select

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

TZ = ZoneInfo("America/Sao_Paulo")
LOGIN = "/api/v1/auth/login"
REFRESH = "/api/v1/auth/refresh"
ME = "/api/v1/auth/me"
SYSTEM_LOGIN = "/api/v1/system/login"
SYSTEM_TENANTS = "/api/v1/system/tenants"
CLIENTS = "/api/v1/clients"
SERVICES = "/api/v1/services"
APPOINTMENTS = "/api/v1/appointments"
AI_WEBHOOK = "/api/v1/ai/whatsapp/webhook"
META_WEBHOOK = "/api/v1/whatsapp/webhook"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _internal() -> dict[str, str]:
    return {"X-Internal-Token": settings.internal_api_token}


def _phone() -> str:
    return f"119{uuid4().int % 10**8:08d}"


def _login_payload(user: object) -> dict[str, str]:
    return {
        "tenant_slug": user.tenant_slug,  # type: ignore[attr-defined]
        "email": user.email,  # type: ignore[attr-defined]
        "password": user.password,  # type: ignore[attr-defined]
    }


async def _login(auth_client, user: object) -> dict[str, str]:
    response = await auth_client.post(LOGIN, json=_login_payload(user))
    assert response.status_code == 200, response.text
    return response.json()


async def _seed_billing(
    database_urls: dict[str, str],
    tenant_id: UUID,
    *,
    status: TenantBillingStatus,
    paid_until: date | None,
    grace_days: int = 5,
    tenant_active: bool = True,
    blocked_reason: str | None = None,
) -> None:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            tenant = await session.get(Tenant, tenant_id)
            assert tenant is not None
            tenant.is_active = tenant_active
            billing = await session.get(TenantBilling, tenant_id)
            if billing is None:
                billing = TenantBilling(tenant_id=tenant_id)
                session.add(billing)
            billing.status = status
            billing.paid_until = paid_until
            billing.grace_days = grace_days
            billing.blocked_reason = blocked_reason
            if status in (
                TenantBillingStatus.BLOCKED,
                TenantBillingStatus.CANCELED,
            ):
                billing.blocked_at = datetime.now(UTC)
            await session.commit()
    finally:
        await engine.dispose()


async def _tenant_state(
    database_urls: dict[str, str],
    tenant_id: UUID,
) -> tuple[bool, TenantBilling | None]:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            tenant = await session.get(Tenant, tenant_id)
            assert tenant is not None
            billing = await session.get(TenantBilling, tenant_id)
            return tenant.is_active, billing
    finally:
        await engine.dispose()


async def _audits(
    database_urls: dict[str, str],
    tenant_id: UUID,
    *,
    action: str | None = None,
) -> list[AuditLog]:
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            query = select(AuditLog).where(AuditLog.tenant_id == tenant_id)
            if action is not None:
                query = query.where(AuditLog.action == action)
            rows = (
                await session.scalars(query.order_by(AuditLog.created_at))
            ).all()
            return list(rows)
    finally:
        await engine.dispose()


def _configure_system(
    monkeypatch: pytest.MonkeyPatch,
    database_urls: dict[str, str],
) -> None:
    _ = database_urls
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")


async def _system_token(auth_client) -> str:
    response = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "master-test-123"},
    )
    assert response.status_code == 200, response.text
    return str(response.json()["token"])


def _system(token: str) -> dict[str, str]:
    return {"X-System-Token": token}


def _mutation(
    token: str,
    action: str,
    tenant_id: UUID,
) -> dict[str, str]:
    return {
        **_system(token),
        **system_step_up_header(action, tenant_id),
    }


async def _seed_whatsapp_account(
    database_urls: dict[str, str],
    tenant_id: UUID,
) -> str:
    phone_number_id = str(10**14 + uuid4().int % 10**14)
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add(
                TenantWhatsAppAccount(
                    tenant_id=tenant_id,
                    status=WhatsAppConnectionStatus.CONNECTED,
                    phone_number_id=phone_number_id,
                    waba_id="123456789012345",
                    access_token_encrypted="token-cifrado-de-teste",
                )
            )
            await session.commit()
    finally:
        await engine.dispose()
    return phone_number_id


def _signed_meta_payload(
    *,
    phone_number_id: str,
    phone: str,
    text: str,
    message_id: str,
    secret: str,
) -> tuple[bytes, dict[str, str]]:
    payload = {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "waba-id",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "metadata": {"phone_number_id": phone_number_id},
                            "messages": [
                                {
                                    "from": phone,
                                    "id": message_id,
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }
    body = json.dumps(payload, separators=(",", ":")).encode()
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return body, {
        "Content-Type": "application/json",
        "X-Hub-Signature-256": f"sha256={digest}",
    }


async def test_access_allows_active_past_due_and_legacy_without_billing(
    auth_client,
    auth_user,
    database_urls,
) -> None:
    # Tenant legado sem linha em tenant_billing continua permitido.
    legacy = await _login(auth_client, auth_user)
    refreshed = await auth_client.post(
        REFRESH,
        json={"refresh_token": legacy["refresh_token"]},
    )
    assert refreshed.status_code == 200, refreshed.text
    me = await auth_client.get(
        ME,
        headers=_auth(refreshed.json()["access_token"]),
    )
    assert me.status_code == 200, me.text

    future = datetime.now(TZ).date() + timedelta(days=10)
    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.ACTIVE,
        paid_until=future,
        tenant_active=True,
    )
    active = await _login(auth_client, auth_user)
    assert (
        await auth_client.post(
            REFRESH,
            json={"refresh_token": active["refresh_token"]},
        )
    ).status_code == 200

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.PAST_DUE,
        paid_until=datetime.now(TZ).date() - timedelta(days=1),
        tenant_active=True,
    )
    past_due = await _login(auth_client, auth_user)
    assert (
        await auth_client.post(
            REFRESH,
            json={"refresh_token": past_due["refresh_token"]},
        )
    ).status_code == 200
    me_past_due = await auth_client.get(
        ME,
        headers=_auth(past_due["access_token"]),
    )
    assert me_past_due.status_code == 200, me_past_due.text


async def test_admin_block_enforces_login_refresh_and_existing_tokens(
    auth_client,
    auth_user,
    database_urls,
    test_redis,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    system_token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{auth_user.tenant_id}/billing"
    old = await _login(auth_client, auth_user)

    blocked = await auth_client.post(
        f"{base}/block",
        headers=_mutation(system_token, "tenant.block", auth_user.tenant_id),
        json={"reason": "Inadimplência"},
    )
    assert blocked.status_code == 200, blocked.text

    correct = await auth_client.post(LOGIN, json=_login_payload(auth_user))
    assert correct.status_code == 403
    assert correct.json() == {"detail": TENANT_ACCESS_BLOCKED_DETAIL}

    wrong = await auth_client.post(
        LOGIN,
        json=_login_payload(auth_user) | {"password": "senha-errada"},
    )
    assert wrong.status_code == 401
    assert wrong.json() == {"detail": "Credenciais inválidas"}

    refresh = await auth_client.post(
        REFRESH,
        json={"refresh_token": old["refresh_token"]},
    )
    assert refresh.status_code == 403
    assert refresh.json() == {"detail": TENANT_ACCESS_BLOCKED_DETAIL}

    for url in (ME, CLIENTS):
        response = await auth_client.get(url, headers=_auth(old["access_token"]))
        assert response.status_code == 403, (url, response.text)
        assert response.json() == {"detail": TENANT_ACCESS_BLOCKED_DETAIL}

    # O refresh bloqueado não consome/rotaciona o token.
    assert await test_redis.keys(f"tenant:{auth_user.tenant_id}:auth:refresh:*")

    unblocked = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(system_token, "tenant.unblock", auth_user.tenant_id),
    )
    assert unblocked.status_code == 200, unblocked.text

    assert (
        await auth_client.get(ME, headers=_auth(old["access_token"]))
    ).status_code == 200
    refresh_after = await auth_client.post(
        REFRESH,
        json={"refresh_token": old["refresh_token"]},
    )
    assert refresh_after.status_code == 200, refresh_after.text
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 200

    # Cancelamento bloqueia e reativação restaura o acesso.
    canceled = await auth_client.post(
        f"{base}/cancel",
        headers=_mutation(system_token, "tenant.cancel", auth_user.tenant_id),
        json={"reason": "Encerramento"},
    )
    assert canceled.status_code == 200, canceled.text
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 403
    reactivated = await auth_client.post(
        f"{base}/reactivate",
        headers=_mutation(
            system_token,
            "tenant.reactivate",
            auth_user.tenant_id,
        ),
    )
    assert reactivated.status_code == 200, reactivated.text
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 200

    # Novo bloqueio seguido de pagamento reativa o tenant.
    assert (
        await auth_client.post(
            f"{base}/block",
            headers=_mutation(system_token, "tenant.block", auth_user.tenant_id),
            json={"reason": "Inadimplência"},
        )
    ).status_code == 200
    paid_until = datetime.now(TZ).date() + timedelta(days=30)
    payment = await auth_client.post(
        f"{base}/payments",
        headers=_mutation(system_token, "tenant.payment", auth_user.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": datetime.now(TZ).date().isoformat(),
            "paid_until": paid_until.isoformat(),
            "method": "PIX",
        },
    )
    assert payment.status_code == 201, payment.text
    after_payment = await auth_client.post(
        LOGIN,
        json=_login_payload(auth_user),
    )
    assert after_payment.status_code == 200, after_payment.text


async def test_billing_status_and_inactive_flag_block_independently(
    auth_client,
    auth_user,
    database_urls,
) -> None:
    old = await _login(auth_client, auth_user)
    daily = datetime.now(TZ).date()

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.BLOCKED,
        paid_until=daily - timedelta(days=3),
        tenant_active=True,
        blocked_reason="overdue",
    )
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 403
    assert (
        await auth_client.get(ME, headers=_auth(old["access_token"]))
    ).status_code == 403
    wrong = await auth_client.post(
        LOGIN,
        json=_login_payload(auth_user) | {"password": "senha-errada"},
    )
    assert wrong.status_code == 401

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.CANCELED,
        paid_until=daily,
        tenant_active=True,
        blocked_reason="canceled",
    )
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 403
    assert (
        await auth_client.get(ME, headers=_auth(old["access_token"]))
    ).status_code == 403

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.ACTIVE,
        paid_until=daily + timedelta(days=10),
        tenant_active=False,
    )
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 403
    assert (
        await auth_client.get(ME, headers=_auth(old["access_token"]))
    ).status_code == 403

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.ACTIVE,
        paid_until=daily + timedelta(days=10),
        tenant_active=True,
    )
    assert (
        await auth_client.post(LOGIN, json=_login_payload(auth_user))
    ).status_code == 200
    assert (
        await auth_client.get(ME, headers=_auth(old["access_token"]))
    ).status_code == 200


async def test_public_booking_pwa_and_checkin_blocked_return_404(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = (await _login(auth_client, owner))["access_token"]
    day = datetime.now(TZ).date() + timedelta(days=1)
    service = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço Billing {uuid4().hex[:6]}",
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
        json={"full_name": "Cliente Billing", "phone": _phone()},
    )
    assert client.status_code == 201, client.text
    appointment = await auth_client.post(
        APPOINTMENTS,
        headers=_auth(token),
        json={
            "client_id": client.json()["id"],
            "service_id": service.json()["id"],
            "collaborator_id": str(collaborator.user_id),
            "starts_at": datetime.combine(
                day,
                time(9),
                tzinfo=TZ,
            ).isoformat(),
        },
    )
    assert appointment.status_code == 201, appointment.text
    checkin_link = await auth_client.post(
        f"{APPOINTMENTS}/{appointment.json()['id']}/checkin-link",
        headers=_auth(token),
    )
    assert checkin_link.status_code == 200, checkin_link.text
    checkin_token = str(checkin_link.json()["token"])

    magic = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/magic-link",
        headers=_internal(),
        json={"phone": _phone()},
    )
    assert magic.status_code == 200, magic.text
    magic_token = parse_qs(urlparse(magic.json()["url"]).query)["t"][0]

    chat = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/chat/sessions"
    )
    assert chat.status_code == 200, chat.text
    chat_headers = {"X-Public-Session": chat.json()["session_token"]}

    # Billing BLOCKED com tenant ainda "ativo" também precisa bloquear.
    await _seed_billing(
        database_urls,
        tenant_users.tenant_id,
        status=TenantBillingStatus.BLOCKED,
        paid_until=datetime.now(TZ).date() - timedelta(days=10),
        tenant_active=True,
        blocked_reason="overdue",
    )

    slug = tenant_users.tenant_slug
    for url in (
        f"/api/v1/public/{slug}/info",
        f"/api/v1/public/{slug}/guest/context",
    ):
        response = await auth_client.get(url)
        assert response.status_code == 404, (url, response.text)
        assert response.json() == {"detail": "Clínica não encontrada"}

    availability = await auth_client.get(
        f"/api/v1/public/{slug}/guest/availability",
        params={"service_id": service.json()["id"], "date": day.isoformat()},
    )
    assert availability.status_code == 404, availability.text
    assert availability.json() == {"detail": "Clínica não encontrada"}

    new_magic = await auth_client.post(
        f"/api/v1/public/{slug}/magic-link",
        headers=_internal(),
        json={"phone": _phone()},
    )
    assert new_magic.status_code == 404
    assert new_magic.json() == {"detail": "Clínica não encontrada"}

    for url in (
        f"/api/v1/public/{slug}/context?t={magic_token}",
        f"/api/v1/public/{slug}/appointments?t={magic_token}",
        f"/api/v1/public/{slug}/benefits?t={magic_token}",
    ):
        response = await auth_client.get(url)
        assert response.status_code == 404, (url, response.text)
        assert response.json() == {"detail": "Clínica não encontrada"}

    chat_get = await auth_client.get(
        f"/api/v1/public/{slug}/chat/messages",
        headers=chat_headers,
    )
    assert chat_get.status_code == 404, chat_get.text
    assert chat_get.json() == {"detail": "Clínica não encontrada"}
    chat_post = await auth_client.post(
        f"/api/v1/public/{slug}/chat/messages",
        headers=chat_headers,
        json={"text": "Olá"},
    )
    assert chat_post.status_code == 404, chat_post.text

    for method in ("get", "post"):
        checkin = await auth_client.request(
            method,
            f"/api/v1/public/checkin/{slug}/{checkin_token}",
        )
        assert checkin.status_code == 404, (method, checkin.text)
        assert checkin.json() == {"detail": "Check-in não encontrado"}

    # Tenant.inativo também nega check-in e público.
    await _seed_billing(
        database_urls,
        tenant_users.tenant_id,
        status=TenantBillingStatus.ACTIVE,
        paid_until=datetime.now(TZ).date() + timedelta(days=30),
        tenant_active=False,
    )
    inactive_checkin = await auth_client.get(
        f"/api/v1/public/checkin/{slug}/{checkin_token}"
    )
    assert inactive_checkin.status_code == 404
    assert inactive_checkin.json() == {"detail": "Check-in não encontrado"}
    inactive_info = await auth_client.get(f"/api/v1/public/{slug}/info")
    assert inactive_info.status_code == 404


async def test_ai_and_whatsapp_do_not_respond_or_enqueue_blocked_tenant(
    auth_client,
    tenant_users,
    database_urls,
    test_redis,
    monkeypatch,
) -> None:
    secret = "segredo-do-app-de-teste"
    monkeypatch.setattr(settings, "whatsapp_app_secret", secret)
    phone_number_id = await _seed_whatsapp_account(
        database_urls,
        tenant_users.tenant_id,
    )
    await _seed_billing(
        database_urls,
        tenant_users.tenant_id,
        status=TenantBillingStatus.BLOCKED,
        paid_until=datetime.now(TZ).date() - timedelta(days=10),
        tenant_active=True,
        blocked_reason="overdue",
    )

    ai_response = await auth_client.post(
        AI_WEBHOOK,
        headers=_internal(),
        json={
            "tenant_slug": tenant_users.tenant_slug,
            "phone": _phone(),
            "text": "Olá",
        },
    )
    assert ai_response.status_code == 404, ai_response.text
    assert ai_response.json() == {"detail": "Clínica não encontrada"}

    body, headers = _signed_meta_payload(
        phone_number_id=phone_number_id,
        phone=_phone(),
        text="Olá, quero agendar",
        message_id="wamid.billing-blocked",
        secret=secret,
    )
    meta_response = await auth_client.post(
        META_WEBHOOK,
        content=body,
        headers=headers,
    )
    assert meta_response.status_code == 200, meta_response.text
    assert meta_response.json() == {"status": "ok"}
    assert (
        await test_redis.llen(
            f"tenant:{tenant_users.tenant_id}:queue:{settings.worker_queue_name}"
        )
        == 0
    )

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(AiConversation)
                .where(AiConversation.tenant_id == tenant_users.tenant_id)
            )
            assert int(count or 0) == 0
    finally:
        await engine.dispose()


async def test_billing_access_worker_transitions_and_is_idempotent(
    auth_client,
    auth_user,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    monkeypatch.setattr(settings, "database_url", database_urls["app"])
    today = date(2020, 1, 10)
    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.ACTIVE,
        paid_until=date(2020, 1, 5),
        grace_days=5,
        tenant_active=True,
    )

    first = await billing_access.run_all(today=today)
    assert first.errors == 0
    assert first.marked_past_due >= 1
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status is TenantBillingStatus.PAST_DUE
    audits = await _audits(
        database_urls,
        auth_user.tenant_id,
        action="system.billing.past_due",
    )
    assert len(audits) == 1
    assert audits[0].actor_user_id is None
    assert audits[0].actor_role == "SYSTEM"
    assert audits[0].details is not None
    assert audits[0].details["source"] == "scheduler"
    assert audits[0].details["paid_until"] == "2020-01-05"

    second = await billing_access.run_all(today=today)
    assert second.errors == 0
    assert second.marked_past_due == 0
    assert second.blocked == 0
    assert second.reactivated == 0
    assert (
        len(
            await _audits(
                database_urls,
                auth_user.tenant_id,
                action="system.billing.past_due",
            )
        )
        == 1
    )

    # Após a carência o worker bloqueia o tenant e audita a transição.
    after_grace = date(2020, 1, 11)
    third = await billing_access.run_all(today=after_grace)
    assert third.errors == 0
    assert third.blocked >= 1
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status is TenantBillingStatus.BLOCKED
    assert billing.blocked_reason == "overdue"
    assert billing.blocked_at is not None
    blocked_audits = await _audits(
        database_urls,
        auth_user.tenant_id,
        action="system.billing.auto_blocked",
    )
    assert len(blocked_audits) == 1
    assert blocked_audits[0].details is not None
    assert blocked_audits[0].details["previous_status"] == "PAST_DUE"
    assert blocked_audits[0].details["paid_until"] == "2020-01-05"

    fourth = await billing_access.run_all(today=after_grace)
    assert fourth.errors == 0
    assert fourth.blocked == 0
    assert (
        len(
            await _audits(
                database_urls,
                auth_user.tenant_id,
                action="system.billing.auto_blocked",
            )
        )
        == 1
    )

    # Pagamento reativa e o worker mantém ACTIVE sem nova transição.
    system_token = await _system_token(auth_client)
    real_today = datetime.now(TZ).date()
    paid_until = real_today + timedelta(days=30)
    payment = await auth_client.post(
        f"{SYSTEM_TENANTS}/{auth_user.tenant_id}/billing/payments",
        headers=_mutation(system_token, "tenant.payment", auth_user.tenant_id),
        json={
            "amount": "199.90",
            "paid_at": real_today.isoformat(),
            "paid_until": paid_until.isoformat(),
            "method": "PIX",
        },
    )
    assert payment.status_code == 201, payment.text
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status is TenantBillingStatus.ACTIVE

    fifth = await billing_access.run_all(today=after_grace)
    assert fifth.errors == 0
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status is TenantBillingStatus.ACTIVE
    assert (
        len(
            await _audits(
                database_urls,
                auth_user.tenant_id,
                action="system.billing.auto_blocked",
            )
        )
        == 1
    )


async def test_billing_access_worker_respects_manual_override_until(
    auth_client,
    auth_user,
    database_urls,
    monkeypatch,
) -> None:
    _configure_system(monkeypatch, database_urls)
    monkeypatch.setattr(settings, "database_url", database_urls["app"])
    real_today = datetime.now(TZ).date()
    override_until = real_today + timedelta(days=10)

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.BLOCKED,
        paid_until=real_today - timedelta(days=30),
        tenant_active=False,
        blocked_reason="overdue",
    )
    system_token = await _system_token(auth_client)
    base = f"{SYSTEM_TENANTS}/{auth_user.tenant_id}/billing"
    unblocked = await auth_client.post(
        f"{base}/unblock",
        headers=_mutation(system_token, "tenant.unblock", auth_user.tenant_id),
        json={"access_override_until": override_until.isoformat()},
    )
    assert unblocked.status_code == 200, unblocked.text
    assert unblocked.json()["is_active"] is True
    assert unblocked.json()["billing"]["status"] == "ACTIVE"
    assert (
        unblocked.json()["billing"]["access_override_until"]
        == override_until.isoformat()
    )

    inside_override = await billing_access.run_all(today=override_until)
    assert inside_override.errors == 0
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status is TenantBillingStatus.ACTIVE
    assert (
        await _audits(
            database_urls,
            auth_user.tenant_id,
            action="system.billing.auto_blocked",
        )
        == []
    )

    after_override = await billing_access.run_all(
        today=override_until + timedelta(days=1),
    )
    assert after_override.errors == 0
    assert after_override.blocked >= 1
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status is TenantBillingStatus.BLOCKED
    assert billing.blocked_reason == "overdue"
    audits = await _audits(
        database_urls,
        auth_user.tenant_id,
        action="system.billing.auto_blocked",
    )
    assert len(audits) == 1
    assert audits[0].details is not None
    assert audits[0].details["paid_until"] == (
        real_today - timedelta(days=30)
    ).isoformat()


async def test_billing_access_worker_preserves_terminal_and_recovers_past_due(
    auth_user,
    database_urls,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "database_url", database_urls["app"])
    today = date(2020, 1, 10)

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.CANCELED,
        paid_until=date(2020, 1, 1),
        tenant_active=False,
        blocked_reason="manual-cancel",
    )
    await billing_access.run_all(today=today)
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status is TenantBillingStatus.CANCELED
    assert billing.blocked_reason == "manual-cancel"
    assert not await _audits(database_urls, auth_user.tenant_id)

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.BLOCKED,
        paid_until=date(2020, 1, 1),
        tenant_active=False,
        blocked_reason="manual-block",
    )
    await billing_access.run_all(today=today)
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is False
    assert billing is not None
    assert billing.status is TenantBillingStatus.BLOCKED
    assert billing.blocked_reason == "manual-block"
    assert not await _audits(database_urls, auth_user.tenant_id)

    await _seed_billing(
        database_urls,
        auth_user.tenant_id,
        status=TenantBillingStatus.PAST_DUE,
        paid_until=date(2020, 2, 1),
        tenant_active=True,
    )
    recovered = await billing_access.run_all(today=today)
    assert recovered.errors == 0
    assert recovered.reactivated >= 1
    active, billing = await _tenant_state(database_urls, auth_user.tenant_id)
    assert active is True
    assert billing is not None
    assert billing.status is TenantBillingStatus.ACTIVE
    recovered_audits = await _audits(
        database_urls,
        auth_user.tenant_id,
        action="system.billing.recovered",
    )
    assert len(recovered_audits) == 1

    again = await billing_access.run_all(today=today)
    assert again.reactivated == 0
    assert (
        len(
            await _audits(
                database_urls,
                auth_user.tenant_id,
                action="system.billing.recovered",
            )
        )
        == 1
    )
