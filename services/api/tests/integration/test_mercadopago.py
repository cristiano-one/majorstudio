"""Integração Mercado Pago: conexão OAuth, Pix, assinaturas e billing SaaS."""

import hashlib
import hmac
from datetime import UTC, date, datetime, time
from decimal import Decimal
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
from app.core.config import settings
from app.core.crypto import decrypt_text
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.integrations.mercadopago import MercadoPagoClient
from app.models import (
    ClientSubscription,
    ClientSubscriptionStatus,
    PaymentIntent,
    PaymentPreapproval,
    PaymentPreapprovalScope,
    PaymentPreapprovalStatus,
    PaymentStatus,
    PlatformChargeStatus,
    PlatformPaymentCharge,
    TenantBilling,
    TenantPayment,
    TenantPaymentAccount,
    UserRole,
)
from sqlalchemy import select

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

LOGIN = "/api/v1/auth/login"
SERVICES = "/api/v1/services"
CLIENTS = "/api/v1/clients"
PLANS = "/api/v1/subscription-plans"
SYSTEM_LOGIN = "/api/v1/system/login"
OWNERINTS = "/api/v1/payments/mercadopago"
SYSTEM_MP = "/api/v1/system/billing"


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
    return str(response.json()["access_token"])


async def _create_service(auth_client, token: str, *, deposit: bool = False) -> dict[str, object]:
    response = await auth_client.post(
        SERVICES,
        headers=_auth(token),
        json={
            "name": f"Serviço {uuid4().hex[:6]}",
            "duration_minutes": 60,
            "buffer_minutes": 0,
            "price": "120.00",
            "cost": "20.00",
            "requires_deposit": deposit,
            "deposit_amount": "30.00" if deposit else None,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_client(auth_client, token: str, *, phone: str) -> dict[str, object]:
    suffix = uuid4().hex[:8]
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Cliente {suffix}",
            "phone": phone,
            "email": f"cliente-{suffix}@example.com",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_plan(auth_client, token: str, service_id: object) -> dict[str, object]:
    response = await auth_client.post(
        PLANS,
        headers=_auth(token),
        json={
            "name": f"Clube {uuid4().hex[:6]}",
            "description": "Plano MP",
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
        headers={"X-Internal-Token": settings.internal_api_token},
        json={"phone": phone},
    )
    assert response.status_code == 200, response.text
    return parse_qs(urlparse(response.json()["url"]).query)["t"][0]


def _configure_mp(
    monkeypatch: pytest.MonkeyPatch,
    *,
    webhook_secret: str = "test-mp-webhook-secret",
    platform_token: str = "TEST-platform-access-token-123456",
) -> None:
    monkeypatch.setattr(settings, "mercado_pago_client_id", "test-client-id")
    monkeypatch.setattr(settings, "mercado_pago_client_secret", "test-client-secret-123456")
    monkeypatch.setattr(settings, "mercado_pago_webhook_secret", webhook_secret)
    monkeypatch.setattr(
        settings,
        "mercado_pago_platform_access_token",
        platform_token,
    )
    monkeypatch.setattr(
        settings,
        "public_booking_base_url",
        "https://app.major.test",
    )


def _signed_headers(
    *,
    data_id: str,
    secret: str,
    request_id: str = "req-test-1",
) -> dict[str, str]:
    ts = str(int(datetime.now(UTC).timestamp()))
    manifest = f"id:{data_id};request-id:{request_id};ts:{ts};"
    digest = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    return {
        "x-signature": f"ts={ts},v1={digest}",
        "x-request-id": request_id,
    }


async def _post_webhook(
    auth_client,
    *,
    payload: dict[str, object],
    secret: str,
    data_id: str | None = None,
):
    event_data_id = data_id or str(payload["data"]["id"])  # type: ignore[index]
    return await auth_client.post(
        f"{OWNERINTS}/webhook",
        params={"data.id": event_data_id},
        headers=_signed_headers(data_id=event_data_id, secret=secret),
        json=payload,
    )


async def _db_call(database_urls, callback):
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            return await callback(session)
    finally:
        await engine.dispose()


async def _connect_manual(
    auth_client,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mp_user_id: str,
) -> dict[str, object]:
    async def fake_get_me(self, access_token: str) -> dict[str, object]:
        assert access_token
        return {"id": int(mp_user_id), "nickname": "TEST"}

    monkeypatch.setattr(MercadoPagoClient, "get_me", fake_get_me)
    response = await auth_client.post(
        f"{OWNERINTS}/connect-token",
        headers=_auth(token),
        json={"access_token": "TEST-access-token-1234567890"},
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_mercadopago_oauth_connection_rbac_and_tenant_isolation(
    auth_client,
    tenant_users,
    auth_user,
    database_urls,
    monkeypatch,
) -> None:
    _configure_mp(monkeypatch)
    owner = tenant_users.users[UserRole.OWNER]
    admin = tenant_users.users[UserRole.ADMIN]
    owner_token = await _login(auth_client, owner)
    admin_token = await _login(auth_client, admin)

    initial = await auth_client.get(f"{OWNERINTS}/connection", headers=_auth(owner_token))
    assert initial.status_code == 200, initial.text
    assert initial.json()["connected"] is False
    assert initial.json()["oauth_available"] is True
    assert initial.json()["webhook_url"] == (
        "https://app.major.test/api/v1/payments/mercadopago/webhook"
    )

    forbidden = await auth_client.post(
        f"{OWNERINTS}/connect-token",
        headers=_auth(admin_token),
        json={"access_token": "TEST-access-token-1234567890"},
    )
    assert forbidden.status_code == 403

    url_response = await auth_client.get(f"{OWNERINTS}/oauth/url", headers=_auth(owner_token))
    assert url_response.status_code == 200, url_response.text
    auth_url = str(url_response.json()["authorization_url"])
    parsed = urlparse(auth_url)
    state = parse_qs(parsed.query)["state"][0]
    assert parsed.path.startswith("/authorization")
    assert "client_id=test-client-id" in auth_url

    async def fake_exchange(self, *, code: str, redirect_uri: str) -> dict[str, object]:
        assert code == "code-oauth"
        assert redirect_uri.endswith("/api/v1/payments/mercadopago/oauth/callback")
        return {
            "access_token": "TEST-oauth-access-token-123456",
            "refresh_token": "TEST-oauth-refresh-token-123456",
            "expires_in": 3600,
            "user_id": 9001,
        }

    monkeypatch.setattr(MercadoPagoClient, "exchange_oauth_code", fake_exchange)
    callback = await auth_client.get(
        f"{OWNERINTS}/oauth/callback",
        params={"code": "code-oauth", "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 302
    assert callback.headers["location"].endswith("/pagamentos?mercadopago=connected")

    replayed = await auth_client.get(
        f"{OWNERINTS}/oauth/callback",
        params={"code": "code-oauth", "state": state},
        follow_redirects=False,
    )
    assert replayed.status_code == 400

    connection = await auth_client.get(f"{OWNERINTS}/connection", headers=_auth(owner_token))
    body = connection.json()
    assert body["connected"] is True
    assert body["connection_type"] == "OAUTH"
    assert body["mp_user_id"] == "9001"
    assert "access_token" not in body

    async def get_account(session):
        account = await session.get(TenantPaymentAccount, owner.tenant_id)
        assert account is not None
        assert account.access_token_encrypted != "TEST-oauth-access-token-123456"
        assert decrypt_text(account.access_token_encrypted) == (
            "TEST-oauth-access-token-123456"
        )
        return account

    await _db_call(database_urls, get_account)

    # Outro tenant não pode conectar a mesma conta Mercado Pago.
    second_token = await _login(auth_client, auth_user)
    await _connect_manual_expect_conflict(
        auth_client,
        second_token,
        monkeypatch,
        mp_user_id="9001",
    )

    # Isolamento RLS: sem contexto de tenant, a conta não é visível.
    engine = create_engine(database_urls["app"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            assert await session.get(TenantPaymentAccount, owner.tenant_id) is None
            await set_tenant_context(session, owner.tenant_id)
            assert await session.get(TenantPaymentAccount, owner.tenant_id) is not None
    finally:
        await engine.dispose()

    disconnected = await auth_client.delete(
        f"{OWNERINTS}/connection",
        headers=_auth(owner_token),
    )
    assert disconnected.status_code == 200
    assert disconnected.json()["connected"] is False


async def _connect_manual_expect_conflict(
    auth_client,
    token: str,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mp_user_id: str,
) -> None:
    async def fake_get_me(self, access_token: str) -> dict[str, object]:
        return {"id": int(mp_user_id), "nickname": "TEST"}

    monkeypatch.setattr(MercadoPagoClient, "get_me", fake_get_me)
    response = await auth_client.post(
        f"{OWNERINTS}/connect-token",
        headers=_auth(token),
        json={"access_token": "TEST-access-token-1234567890"},
    )
    assert response.status_code == 409, response.text


async def test_mercadopago_pix_deposit_webhook_and_polling(
    auth_client,
    tenant_users,
    database_urls,
    test_redis,
    monkeypatch,
) -> None:
    _configure_mp(monkeypatch)
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    token = await _login(auth_client, owner)
    await _connect_manual(auth_client, token, monkeypatch, mp_user_id="777")
    service = await _create_service(auth_client, token, deposit=True)
    phone = _phone()
    client = await _create_client(auth_client, token, phone=phone)
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)

    created_payloads: list[dict[str, object]] = []
    next_mp_id = [987654]

    async def fake_create_pix(
        self,
        *,
        access_token: str,
        amount: Decimal,
        description: str,
        external_reference: str,
        payer_email: str,
        notification_url: str,
        idempotency_key: str,
        expires_at: datetime,
    ) -> dict[str, object]:
        assert access_token == "TEST-access-token-1234567890"
        assert amount == Decimal("30.00")
        assert description
        assert payer_email
        assert notification_url.endswith("/api/v1/payments/mercadopago/webhook")
        created_payloads.append(
            {
                "external_reference": external_reference,
                "idempotency_key": idempotency_key,
                "mp_id": str(next_mp_id[0]),
            }
        )
        mp_id = next_mp_id[0]
        next_mp_id[0] += 1
        return {
            "id": mp_id,
            "status": "pending",
            "point_of_interaction": {
                "transaction_data": {
                    "qr_code": "00020126PIXMERCADOPAGO",
                    "qr_code_base64": "aGVsbG8=",
                }
            },
        }

    monkeypatch.setattr(MercadoPagoClient, "create_pix_payment", fake_create_pix)

    from zoneinfo import ZoneInfo

    tz = ZoneInfo("America/Sao_Paulo")
    # Data futura fixa (mesmo padrão de test_public_booking) para não depender
    # do horário em que a suíte é executada.
    starts_local = datetime.combine(
        date(2027, 1, 20),
        time(10, 0),
        tzinfo=tz,
    )
    starts_at = starts_local.astimezone(UTC)

    first = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments",
        params={"t": magic},
        json={
            "service_id": service["id"],
            "collaborator_id": str(collaborator.user_id),
            "starts_at": starts_at.isoformat(),
            "full_name": client["full_name"],
            "consent": True,
        },
    )
    assert first.status_code == 201, first.text
    booked = first.json()
    assert booked["status"] == "PENDING_DEPOSIT"
    payment = booked["payment"]
    assert payment["provider"] == "mercadopago"
    assert payment["pix_copy_paste"] == "00020126PIXMERCADOPAGO"
    assert payment["qr_code_data_uri"].startswith("data:image/png;base64,")
    assert created_payloads and created_payloads[0]["mp_id"] == "987654"

    # Pix real não pode ser confirmado pelo endpoint mock.
    mock_confirm = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/payments/{payment['id']}/mock-confirm",
        params={"t": magic},
    )
    assert mock_confirm.status_code == 404

    async def fake_get_payment(self, *, access_token: str, payment_id: str) -> dict[str, object]:
        assert access_token == "TEST-access-token-1234567890"
        return {
            "id": int(payment_id),
            "status": "approved",
            "transaction_amount": "30.00",
            "payment_type_id": "pix",
            "payment_method_id": "pix",
            "external_reference": created_payloads[0]["external_reference"],
        }

    monkeypatch.setattr(MercadoPagoClient, "get_payment", fake_get_payment)

    payload = {
        "type": "payment",
        "data": {"id": "987654"},
        "user_id": "777",
        "live_mode": False,
    }
    response = await _post_webhook(
        auth_client,
        payload=payload,
        secret="test-mp-webhook-secret",
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "payment_confirmed"

    duplicate = await _post_webhook(
        auth_client,
        payload=payload,
        secret="test-mp-webhook-secret",
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "already_processed"

    invalid = await auth_client.post(
        f"{OWNERINTS}/webhook",
        params={"data.id": "987654"},
        headers={"x-signature": "ts=1,v1=bad", "x-request-id": "req"},
        json=payload,
    )
    assert invalid.status_code == 401

    async def verify_confirmed(session):
        payment_row = await session.get(PaymentIntent, UUID(payment["id"]))
        assert payment_row is not None
        assert payment_row.provider == "mercadopago"
        assert payment_row.status == PaymentStatus.PAID
        assert payment_row.external_id == "987654"
        from app.models import Appointment

        appointment = await session.get(Appointment, UUID(booked["id"]))
        assert appointment is not None
        assert appointment.status.value == "CONFIRMED"

    await _db_call(database_urls, verify_confirmed)

    # Segundo agendamento: confirmação via polling em public_get_payment.
    second = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/appointments",
        params={"t": magic},
        json={
            "service_id": service["id"],
            "collaborator_id": str(collaborator.user_id),
            "starts_at": starts_local.replace(hour=11).astimezone(UTC).isoformat(),
            "full_name": client["full_name"],
            "consent": True,
        },
    )
    assert second.status_code == 201, second.text
    second_payment = second.json()["payment"]
    assert second_payment["provider"] == "mercadopago"

    polled = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/payments/{second_payment['id']}",
        params={"t": magic},
    )
    assert polled.status_code == 200, polled.text
    assert polled.json()["status"] == "PAID"


async def test_platform_mercadopago_pix_and_preapproval_webhooks(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_mp(monkeypatch)
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    owner = tenant_users.users[UserRole.OWNER]
    tenant_id = owner.tenant_id
    today = datetime.now(UTC).date()

    async def seed_billing(session):
        session.add(
            TenantBilling(
                tenant_id=tenant_id,
                plan_name="Plano MP",
                monthly_price=Decimal("199.90"),
                due_day=5,
                grace_days=5,
                status="ACTIVE",
            )
        )
        await session.commit()

    await _db_call(database_urls, seed_billing)

    login = await auth_client.post(SYSTEM_LOGIN, json={"password": "master-test-123"})
    assert login.status_code == 200, login.text
    system_token = str(login.json()["token"])
    system_headers = {"X-System-Token": system_token}

    status_response = await auth_client.get(
        f"{SYSTEM_MP}/mercadopago/status",
        headers=system_headers,
    )
    assert status_response.status_code == 200
    assert status_response.json()["configured"] is True

    async def fake_create_pix(
        self,
        *,
        access_token: str,
        amount: Decimal,
        description: str,
        external_reference: str,
        payer_email: str,
        notification_url: str,
        idempotency_key: str,
        expires_at: datetime,
    ) -> dict[str, object]:
        assert access_token == "TEST-platform-access-token-123456"
        assert amount == Decimal("199.90")
        assert external_reference.startswith("pc:")
        assert payer_email == owner.email
        return {
            "id": 111222,
            "status": "pending",
            "point_of_interaction": {
                "transaction_data": {"qr_code": "00020126PLATFORMPIX"}
            },
        }

    monkeypatch.setattr(MercadoPagoClient, "create_pix_payment", fake_create_pix)
    pix_response = await auth_client.post(
        f"{SYSTEM_MP}/tenants/{tenant_id}/mercadopago/pix",
        headers={
            **system_headers,
            **system_step_up_header("tenant.payment", tenant_id),
        },
        json={},
    )
    assert pix_response.status_code == 201, pix_response.text
    pix_body = pix_response.json()
    assert pix_body["amount"] == "199.90"
    assert pix_body["status"] == "PENDING"
    assert pix_body["pix_copy_paste"] == "00020126PLATFORMPIX"
    assert pix_body["qr_code_data_uri"].startswith("data:image/png;base64,")

    async def get_charge(session):
        charge = await session.scalar(
            select(PlatformPaymentCharge).where(
                PlatformPaymentCharge.tenant_id == tenant_id
            )
        )
        assert charge is not None
        return charge

    charge = await _db_call(database_urls, get_charge)
    assert charge.status == PlatformChargeStatus.PENDING

    async def fake_get_payment(self, *, access_token: str, payment_id: str) -> dict[str, object]:
        if payment_id == "111222":
            assert access_token == "TEST-platform-access-token-123456"
            return {
                "id": 111222,
                "status": "approved",
                "external_reference": charge.external_reference,
                "transaction_amount": "199.90",
                "payment_type_id": "pix",
                "payment_method_id": "pix",
            }
        if payment_id == "777":
            return {
                "id": 777,
                "status": "approved",
                "transaction_amount": "199.90",
                "payment_type_id": "credit_card",
                "payment_method_id": "visa",
            }
        raise AssertionError(f"payment_id inesperado: {payment_id}")

    monkeypatch.setattr(MercadoPagoClient, "get_payment", fake_get_payment)

    platform_payment_payload = {
        "type": "payment",
        "data": {"id": "111222"},
        "user_id": "platform-account",
    }
    paid = await _post_webhook(
        auth_client,
        payload=platform_payment_payload,
        secret="test-mp-webhook-secret",
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "platform_charge_paid"

    duplicate = await _post_webhook(
        auth_client,
        payload=platform_payment_payload,
        secret="test-mp-webhook-secret",
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "already_processed"

    async def verify_pix_payment(session):
        row = await session.scalar(
            select(TenantPayment).where(
                TenantPayment.tenant_id == tenant_id,
                TenantPayment.external_id == "111222",
            )
        )
        assert row is not None
        assert row.provider == "mercadopago"
        assert row.method == "PIX"
        assert row.amount == Decimal("199.90")
        billing = await session.get(TenantBilling, tenant_id)
        assert billing is not None and billing.paid_until is not None
        assert billing.paid_until > today
        return billing.paid_until

    paid_until_after_pix = await _db_call(database_urls, verify_pix_payment)

    async def fake_create_preapproval(
        self,
        *,
        access_token: str,
        reason: str,
        external_reference: str,
        payer_email: str,
        amount: Decimal,
        frequency_months: int,
        back_url: str,
        start_date: datetime,
        end_date: datetime | None = None,
    ) -> dict[str, object]:
        assert access_token == "TEST-platform-access-token-123456"
        assert external_reference == f"tenant_billing:{tenant_id.hex}"
        assert payer_email == "dono@example.com"
        assert frequency_months == 1
        return {
            "id": "pre-555",
            "status": "pending",
            "init_point": "https://www.mercadopago.com.br/subscriptions/checkout/pre-555",
        }

    monkeypatch.setattr(MercadoPagoClient, "create_preapproval", fake_create_preapproval)
    preapproval_response = await auth_client.post(
        f"{SYSTEM_MP}/tenants/{tenant_id}/mercadopago/preapproval",
        headers={
            **system_headers,
            **system_step_up_header("tenant.payment", tenant_id),
        },
        json={"payer_email": "dono@example.com"},
    )
    assert preapproval_response.status_code == 201, preapproval_response.text
    assert preapproval_response.json()["checkout_url"].endswith("/pre-555")

    async def fake_get_preapproval(
        self,
        *,
        access_token: str,
        preapproval_id: str,
    ) -> dict[str, object]:
        return {
            "id": preapproval_id,
            "status": "authorized",
            "init_point": "https://www.mercadopago.com.br/subscriptions/checkout/pre-555",
        }

    monkeypatch.setattr(MercadoPagoClient, "get_preapproval", fake_get_preapproval)
    preapproval_event = await _post_webhook(
        auth_client,
        payload={
            "type": "subscription_preapproval",
            "data": {"id": "pre-555"},
            "user_id": "platform-account",
        },
        secret="test-mp-webhook-secret",
    )
    assert preapproval_event.status_code == 200, preapproval_event.text
    assert preapproval_event.json()["status"] == "preapproval_authorized"

    async def fake_get_authorized_payment(
        self,
        *,
        access_token: str,
        authorized_payment_id: str,
    ) -> dict[str, object]:
        assert access_token == "TEST-platform-access-token-123456"
        assert authorized_payment_id == "inv-1"
        return {
            "id": "inv-1",
            "preapproval_id": "pre-555",
            "transaction_amount": "199.90",
            "status": "processed",
            "payment": {"id": 777, "status": "approved", "status_detail": "accredited"},
        }

    monkeypatch.setattr(
        MercadoPagoClient,
        "get_authorized_payment",
        fake_get_authorized_payment,
    )
    recurring_event = await _post_webhook(
        auth_client,
        payload={
            "type": "subscription_authorized_payment",
            "data": {"id": "inv-1"},
            "user_id": "platform-account",
        },
        secret="test-mp-webhook-secret",
    )
    assert recurring_event.status_code == 200, recurring_event.text
    assert recurring_event.json()["status"] == "platform_recurring_paid"

    async def verify_recurring(session):
        preapproval = await session.scalar(
            select(PaymentPreapproval).where(
                PaymentPreapproval.tenant_id == tenant_id,
                PaymentPreapproval.external_id == "pre-555",
            )
        )
        assert preapproval is not None
        assert preapproval.status == PaymentPreapprovalStatus.AUTHORIZED
        payment = await session.scalar(
            select(TenantPayment).where(
                TenantPayment.tenant_id == tenant_id,
                TenantPayment.external_id == "777",
            )
        )
        assert payment is not None
        assert payment.method == "CARD"
        billing = await session.get(TenantBilling, tenant_id)
        assert billing is not None
        assert billing.paid_until is not None
        assert billing.paid_until > paid_until_after_pix

    await _db_call(database_urls, verify_recurring)


async def test_public_client_subscription_recurring_via_mercadopago(
    auth_client,
    tenant_users,
    database_urls,
    monkeypatch,
) -> None:
    _configure_mp(monkeypatch)
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    await _connect_manual(auth_client, token, monkeypatch, mp_user_id="8888")
    service = await _create_service(auth_client, token)
    plan = await _create_plan(auth_client, token, service["id"])
    phone = _phone()
    client = await _create_client(auth_client, token, phone=phone)
    magic = await _magic_link(auth_client, tenant_users.tenant_slug, phone)

    options = await auth_client.get(
        f"/api/v1/public/{tenant_users.tenant_slug}/payment-options",
        params={"t": magic},
    )
    assert options.status_code == 200, options.text
    assert options.json() == {"recurring_payments_enabled": True}

    async def fake_create_preapproval(
        self,
        *,
        access_token: str,
        reason: str,
        external_reference: str,
        payer_email: str,
        amount: Decimal,
        frequency_months: int,
        back_url: str,
        start_date: datetime,
        end_date: datetime | None = None,
    ) -> dict[str, object]:
        assert access_token == "TEST-access-token-1234567890"
        assert external_reference.startswith("cs:")
        assert payer_email == client["email"]
        assert amount == Decimal("199.90")
        assert frequency_months == 1
        return {
            "id": "pre-client-1",
            "status": "pending",
            "init_point": "https://www.mercadopago.com.br/subscriptions/checkout/pre-client-1",
        }

    monkeypatch.setattr(MercadoPagoClient, "create_preapproval", fake_create_preapproval)
    created = await auth_client.post(
        f"/api/v1/public/{tenant_users.tenant_slug}/subscriptions",
        params={"t": magic},
        json={
            "plan_id": plan["id"],
            "full_name": client["full_name"],
            "payment_mode": "recurring",
            "email": "cliente@example.com",
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "PENDING_PAYMENT"
    assert body["checkout_url"].endswith("/pre-client-1")
    assert body["payment"] is None

    async def get_subscription(session):
        sub = await session.scalar(
            select(ClientSubscription).where(
                ClientSubscription.tenant_id == owner.tenant_id,
                ClientSubscription.plan_id == UUID(str(plan["id"])),
            )
        )
        assert sub is not None
        assert sub.status == ClientSubscriptionStatus.PENDING_PAYMENT
        record = await session.scalar(
            select(PaymentPreapproval).where(
                PaymentPreapproval.tenant_id == owner.tenant_id,
                PaymentPreapproval.external_id == "pre-client-1",
            )
        )
        assert record is not None
        assert record.scope == PaymentPreapprovalScope.CLIENT_PLAN
        return sub.id

    subscription_id = await _db_call(database_urls, get_subscription)

    async def fake_get_authorized_payment(
        self,
        *,
        access_token: str,
        authorized_payment_id: str,
    ) -> dict[str, object]:
        assert access_token == "TEST-access-token-1234567890"
        if authorized_payment_id == "inv-1":
            payment_id = "cpay-1"
        elif authorized_payment_id == "inv-2":
            payment_id = "cpay-2"
        else:
            raise AssertionError("invoice inesperada")
        return {
            "id": authorized_payment_id,
            "preapproval_id": "pre-client-1",
            "transaction_amount": "199.90",
            "status": "processed",
            "payment": {"id": payment_id, "status": "approved"},
        }

    monkeypatch.setattr(
        MercadoPagoClient,
        "get_authorized_payment",
        fake_get_authorized_payment,
    )
    first_charge = await _post_webhook(
        auth_client,
        payload={
            "type": "subscription_authorized_payment",
            "data": {"id": "inv-1"},
            "user_id": "8888",
        },
        secret="test-mp-webhook-secret",
    )
    assert first_charge.status_code == 200, first_charge.text
    assert first_charge.json()["status"] == "client_subscription_paid"

    duplicate = await _post_webhook(
        auth_client,
        payload={
            "type": "subscription_authorized_payment",
            "data": {"id": "inv-1"},
            "user_id": "8888",
        },
        secret="test-mp-webhook-secret",
    )
    assert duplicate.status_code == 200
    assert duplicate.json()["status"] == "already_processed"

    async def read_first(session):
        sub = await session.get(ClientSubscription, subscription_id)
        assert sub is not None
        assert sub.status == ClientSubscriptionStatus.ACTIVE
        assert sub.current_period_end > sub.current_period_start
        first_end = sub.current_period_end
        payment = await session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.tenant_id == owner.tenant_id,
                PaymentIntent.external_id == "cpay-1",
            )
        )
        assert payment is not None
        assert payment.provider == "mercadopago"
        assert payment.status == PaymentStatus.PAID
        return first_end

    first_end = await _db_call(database_urls, read_first)

    second_charge = await _post_webhook(
        auth_client,
        payload={
            "type": "subscription_authorized_payment",
            "data": {"id": "inv-2"},
            "user_id": "8888",
        },
        secret="test-mp-webhook-secret",
    )
    assert second_charge.status_code == 200, second_charge.text
    assert second_charge.json()["status"] == "client_subscription_paid"

    async def read_second(session):
        sub = await session.get(ClientSubscription, subscription_id)
        assert sub is not None
        assert sub.current_period_start == first_end
        assert sub.current_period_end > sub.current_period_start
        second_payment = await session.scalar(
            select(PaymentIntent).where(
                PaymentIntent.tenant_id == owner.tenant_id,
                PaymentIntent.external_id == "cpay-2",
            )
        )
        assert second_payment is not None
        assert second_payment.status == PaymentStatus.PAID

    await _db_call(database_urls, read_second)
