"""Unitários da integração Mercado Pago (assinatura, cliente HTTP e payloads)."""

import hashlib
import hmac
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from app.core.config import settings
from app.integrations.mercadopago import (
    MercadoPagoClient,
    MercadoPagoError,
    build_oauth_authorization_url,
    parse_webhook_event,
    verify_webhook_signature,
)

pytestmark = pytest.mark.security


def _signature(
    *,
    data_id: str,
    request_id: str,
    secret: str,
    ts: int | None = None,
) -> str:
    timestamp = str(ts if ts is not None else int(datetime.now(UTC).timestamp()))
    manifest = f"id:{data_id};request-id:{request_id};ts:{timestamp};"
    digest = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"ts={timestamp},v1={digest}"


def test_verify_webhook_signature_accepts_valid_manifest() -> None:
    secret = "webhook-secret-test"
    signature = _signature(data_id="123", request_id="req-1", secret=secret)
    assert verify_webhook_signature(
        x_signature=signature,
        x_request_id="req-1",
        data_id="123",
        secret=secret,
    )


def test_verify_webhook_signature_accepts_millisecond_timestamp() -> None:
    secret = "webhook-secret-test"
    now_ms = int(datetime.now(UTC).timestamp() * 1000)
    signature = _signature(
        data_id="999",
        request_id="req-2",
        secret=secret,
        ts=now_ms,
    )
    assert verify_webhook_signature(
        x_signature=signature,
        x_request_id="req-2",
        data_id="999",
        secret=secret,
    )


@pytest.mark.parametrize(
    ("x_signature", "request_id", "data_id", "secret"),
    [
        ("", "req", "1", "secret"),
        ("ts=1", "req", "1", "secret"),
        ("ts=abc,v1=deadbeef", "req", "1", "secret"),
        (_signature(data_id="1", request_id="req", secret="other"), "req", "1", "secret"),
        (_signature(data_id="1", request_id="req", secret="secret"), "req", "2", "secret"),
        ("ts=1,v1=abc", "req", "1", ""),
    ],
)
def test_verify_webhook_signature_rejects_invalid_or_missing(
    x_signature: str,
    request_id: str,
    data_id: str,
    secret: str,
) -> None:
    assert not verify_webhook_signature(
        x_signature=x_signature,
        x_request_id=request_id,
        data_id=data_id,
        secret=secret,
    )


def test_verify_webhook_signature_rejects_expired_timestamp() -> None:
    secret = "webhook-secret-test"
    old = int((datetime.now(UTC) - timedelta(hours=2)).timestamp())
    signature = _signature(data_id="1", request_id="req", secret=secret, ts=old)
    assert not verify_webhook_signature(
        x_signature=signature,
        x_request_id="req",
        data_id="1",
        secret=secret,
    )


def test_verify_webhook_signature_omits_empty_parts() -> None:
    secret = "webhook-secret-test"
    timestamp = str(int(datetime.now(UTC).timestamp()))
    manifest = f"ts:{timestamp};"
    digest = hmac.new(secret.encode(), manifest.encode(), hashlib.sha256).hexdigest()
    assert verify_webhook_signature(
        x_signature=f"ts={timestamp},v1={digest}",
        x_request_id="",
        data_id="",
        secret=secret,
    )


def test_parse_webhook_event_supports_type_and_topic() -> None:
    event = parse_webhook_event(
        {
            "type": "payment",
            "data": {"id": 987},
            "user_id": 1234,
            "live_mode": True,
        }
    )
    assert event is not None
    assert event.type == "payment"
    assert event.data_id == "987"
    assert event.user_id == "1234"
    assert event.live_mode is True

    topic_event = parse_webhook_event(
        {"topic": "subscription_preapproval", "resource": "pre-1"}
    )
    assert topic_event is not None
    assert topic_event.type == "subscription_preapproval"
    assert topic_event.data_id == "pre-1"
    assert parse_webhook_event({"type": "payment"}) is None


def test_build_oauth_url_encodes_redirect(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "mercado_pago_client_id", "client-123")
    monkeypatch.setattr(
        settings,
        "mercado_pago_redirect_uri",
        "https://app.major.example/api/v1/payments/mercadopago/oauth/callback",
    )
    url = build_oauth_authorization_url(state="state-xyz")
    assert url.startswith("https://auth.mercadopago.com.br/authorization?")
    assert "client_id=client-123" in url
    assert "state=state-xyz" in url
    assert "redirect_uri=https%3A%2F%2Fapp.major.example" in url
    assert "platform_id=mp" in url


@pytest.mark.asyncio
async def test_mercadopago_client_payloads_and_auth() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        if request.url.path == "/oauth/token":
            return httpx.Response(
                200,
                json={"access_token": "access", "refresh_token": "refresh"},
            )
        if request.url.path == "/users/me":
            return httpx.Response(200, json={"id": 42, "nickname": "TEST"})
        if request.url.path == "/v1/payments" and request.method == "POST":
            return httpx.Response(
                201,
                json={"id": 999, "status": "pending"},
            )
        if request.url.path == "/v1/payments/999":
            return httpx.Response(200, json={"id": 999, "status": "approved"})
        if request.url.path == "/preapproval" and request.method == "POST":
            return httpx.Response(
                201,
                json={"id": "pre-1", "status": "pending", "init_point": "https://mp/checkout"},
            )
        if request.url.path == "/preapproval/pre-1" and request.method == "GET":
            return httpx.Response(200, json={"id": "pre-1", "status": "authorized"})
        if request.url.path == "/preapproval/pre-1" and request.method == "PUT":
            return httpx.Response(200, json={"id": "pre-1", "status": "cancelled"})
        if request.url.path == "/authorized_payments/inv-1":
            return httpx.Response(
                200,
                json={"id": "inv-1", "preapproval_id": "pre-1"},
            )
        raise AssertionError(f"URL inesperada: {request.method} {request.url}")

    client = MercadoPagoClient(
        base_url="https://api.mercadopago.test",
        timeout=5,
        transport=httpx.MockTransport(handler),
    )
    expires = datetime(2027, 1, 1, 12, 0, tzinfo=UTC)

    token_data = await client.exchange_oauth_code(
        code="auth-code",
        redirect_uri="https://app/callback",
    )
    assert token_data["access_token"] == "access"
    oauth_body = captured[-1].content.decode()
    assert '"grant_type":"authorization_code"' in oauth_body
    assert '"code":"auth-code"' in oauth_body

    refreshed = await client.refresh_oauth_token(refresh_token="refresh")
    assert refreshed["refresh_token"] == "refresh"
    assert '"grant_type":"refresh_token"' in captured[-1].content.decode()

    me = await client.get_me("access")
    assert me["id"] == 42
    assert captured[-1].headers["Authorization"] == "Bearer access"

    payment = await client.create_pix_payment(
        access_token="access",
        amount=Decimal("30.00"),
        description="Sinal",
        external_reference="abc123",
        payer_email="cliente@example.com",
        notification_url="https://app/api/v1/payments/mercadopago/webhook",
        idempotency_key="idem-1",
        expires_at=expires,
    )
    assert payment["id"] == 999
    request = captured[-1]
    assert request.headers["X-Idempotency-Key"] == "idem-1"
    body = request.content.decode()
    assert '"transaction_amount":"30.00"' in body
    assert '"payment_method_id":"pix"' in body
    assert '"date_of_expiration":"2027-01-01T12:00:00.000Z"' in body
    assert '"external_reference":"abc123"' in body

    fetched = await client.get_payment(access_token="access", payment_id="999")
    assert fetched["status"] == "approved"

    preapproval = await client.create_preapproval(
        access_token="access",
        reason="Plano X",
        external_reference="cs:abc",
        payer_email="cliente@example.com",
        amount=Decimal("199.90"),
        frequency_months=1,
        back_url="https://app/public/x",
        start_date=expires,
    )
    assert preapproval["init_point"] == "https://mp/checkout"
    body = captured[-1].content.decode()
    assert '"status":"pending"' in body
    assert '"transaction_amount":"199.90"' in body
    assert '"frequency":1' in body

    got = await client.get_preapproval(access_token="access", preapproval_id="pre-1")
    assert got["status"] == "authorized"
    updated = await client.update_preapproval_status(
        access_token="access",
        preapproval_id="pre-1",
        status="cancelled",
    )
    assert updated["status"] == "cancelled"
    authorized = await client.get_authorized_payment(
        access_token="access",
        authorized_payment_id="inv-1",
    )
    assert authorized["preapproval_id"] == "pre-1"


@pytest.mark.asyncio
async def test_mercadopago_client_maps_errors_without_leaking_headers() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={"message": "Invalid payment", "error": "bad_request"},
        )

    client = MercadoPagoClient(
        base_url="https://api.mercadopago.test",
        timeout=5,
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(MercadoPagoError) as exc_info:
        await client.get_payment(access_token="secret-token", payment_id="1")
    assert exc_info.value.status_code == 400
    assert "Invalid payment" in str(exc_info.value)
    assert "secret-token" not in str(exc_info.value)
