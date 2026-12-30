"""Cliente HTTP e validação de webhook do Mercado Pago.

Cobre o necessário para o Major Studio:
- OAuth de contas de clínicas (authorization_code + refresh_token);
- Pix avulso via Payments API;
- assinaturas recorrentes via Preapproval API;
- consulta de pagamentos, assinaturas e cobranças recorrentes;
- validação HMAC-SHA256 do header ``x-signature`` dos webhooks.

O cliente é sem estado e recebe o access token em cada chamada (o token da
clínica conectada ou o token da conta do provedor), mantendo o isolamento
multi-tenant fora desta camada.
"""

from __future__ import annotations

import hashlib
import hmac
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import httpx

from app.core.config import settings

_SIGNATURE_PART_RE = re.compile(r"^\s*([^=,\s]+)\s*=\s*(.*?)\s*$")
_MAX_ERROR_DETAIL = 240


class MercadoPagoError(Exception):
    """Falha controlada na comunicação com o Mercado Pago."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        code: str | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class MercadoPagoWebhookEvent:
    """Evento mínimo extraído do corpo do webhook."""

    type: str
    data_id: str
    user_id: str | None
    live_mode: bool


def _money_param(amount: Decimal) -> str:
    """Envía valores como string decimal (sem float) nos payloads da API."""
    return f"{amount.quantize(Decimal('0.01')):.2f}"


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        text = (response.text or "").strip()
        return text[:_MAX_ERROR_DETAIL] or "erro sem detalhes"
    if isinstance(payload, dict):
        for key in ("message", "error", "description", "cause"):
            value = payload.get(key)
            if isinstance(value, list) and value:
                value = value[0]
            if isinstance(value, dict):
                value = value.get("description") or value.get("message") or value
            if value:
                return str(value)[:_MAX_ERROR_DETAIL]
    return str(payload)[:_MAX_ERROR_DETAIL]


class MercadoPagoClient:
    """Cliente assíncrono da API do Mercado Pago."""

    def __init__(
        self,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or settings.mercado_pago_api_base_url).rstrip("/")
        self.timeout = timeout if timeout is not None else settings.mercado_pago_timeout_seconds
        self._transport = transport

    async def _request(
        self,
        method: str,
        path: str,
        *,
        token: str | None = None,
        json_body: dict[str, Any] | None = None,
        params: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        request_headers: dict[str, str] = {"Accept": "application/json"}
        if token:
            request_headers["Authorization"] = f"Bearer {token}"
        if headers:
            request_headers.update(headers)
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout,
                transport=self._transport,
            ) as client:
                response = await client.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=request_headers,
                )
        except httpx.HTTPError as exc:
            raise MercadoPagoError(
                "Não foi possível conectar ao Mercado Pago. Tente novamente."
            ) from exc
        if response.status_code >= 400:
            raise MercadoPagoError(
                "Mercado Pago recusou a solicitação "
                f"({response.status_code}): {_error_detail(response)}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise MercadoPagoError("Resposta inválida do Mercado Pago.") from exc
        if not isinstance(payload, dict):
            raise MercadoPagoError("Resposta inválida do Mercado Pago.")
        return payload

    async def get_me(self, access_token: str) -> dict[str, Any]:
        """Retorna o usuário dono do access token (id, nickname, email)."""
        return await self._request("GET", "/users/me", token=access_token)

    async def exchange_oauth_code(
        self,
        *,
        code: str,
        redirect_uri: str,
    ) -> dict[str, Any]:
        """Troca o authorization_code por access_token/refresh_token."""
        return await self._request(
            "POST",
            "/oauth/token",
            json_body={
                "client_id": settings.mercado_pago_client_id,
                "client_secret": settings.mercado_pago_client_secret,
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": redirect_uri,
            },
        )

    async def refresh_oauth_token(self, *, refresh_token: str) -> dict[str, Any]:
        """Renova o access_token usando o refresh_token da clínica."""
        return await self._request(
            "POST",
            "/oauth/token",
            json_body={
                "client_id": settings.mercado_pago_client_id,
                "client_secret": settings.mercado_pago_client_secret,
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
            },
        )

    async def create_pix_payment(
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
    ) -> dict[str, Any]:
        """Cria um pagamento Pix avulso via Payments API."""
        expiration = expires_at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return await self._request(
            "POST",
            "/v1/payments",
            token=access_token,
            headers={"X-Idempotency-Key": idempotency_key},
            json_body={
                "transaction_amount": _money_param(amount),
                "description": description[:255],
                "payment_method_id": "pix",
                "external_reference": external_reference[:64],
                "notification_url": notification_url,
                "date_of_expiration": expiration,
                "payer": {"email": payer_email},
            },
        )

    async def get_payment(
        self,
        *,
        access_token: str,
        payment_id: str,
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/v1/payments/{payment_id}",
            token=access_token,
        )

    async def create_preapproval(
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
    ) -> dict[str, Any]:
        """Cria uma assinatura recorrente pendente e devolve ``init_point``."""
        start = start_date.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        payload: dict[str, Any] = {
            "reason": reason[:60],
            "external_reference": external_reference,
            "payer_email": payer_email,
            "back_url": back_url,
            "status": "pending",
            "auto_recurring": {
                "frequency": frequency_months,
                "frequency_type": "months",
                "transaction_amount": _money_param(amount),
                "currency_id": "BRL",
                "start_date": start,
            },
        }
        if end_date is not None:
            payload["auto_recurring"]["end_date"] = end_date.astimezone(UTC).strftime(
                "%Y-%m-%dT%H:%M:%S.000Z"
            )
        return await self._request(
            "POST",
            "/preapproval",
            token=access_token,
            json_body=payload,
        )

    async def get_preapproval(
        self,
        *,
        access_token: str,
        preapproval_id: str,
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/preapproval/{preapproval_id}",
            token=access_token,
        )

    async def update_preapproval_status(
        self,
        *,
        access_token: str,
        preapproval_id: str,
        status: str,
    ) -> dict[str, Any]:
        return await self._request(
            "PUT",
            f"/preapproval/{preapproval_id}",
            token=access_token,
            json_body={"status": status},
        )

    async def get_authorized_payment(
        self,
        *,
        access_token: str,
        authorized_payment_id: str,
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/authorized_payments/{authorized_payment_id}",
            token=access_token,
        )


def oauth_redirect_uri() -> str:
    """URL de retorno OAuth configurada (ou derivada do endereço público)."""
    if settings.mercado_pago_redirect_uri.strip():
        return settings.mercado_pago_redirect_uri.strip()
    base = settings.public_booking_base_url.rstrip("/")
    return f"{base}/api/v1/payments/mercadopago/oauth/callback"


def build_oauth_authorization_url(*, state: str) -> str:
    """Monta a URL de autorização OAuth do Mercado Pago."""
    base = settings.mercado_pago_auth_base_url.rstrip("/")
    params = {
        "client_id": settings.mercado_pago_client_id,
        "response_type": "code",
        "platform_id": "mp",
        "state": state,
        "redirect_uri": oauth_redirect_uri(),
    }
    return f"{base}?{urlencode(params)}"


def _parse_signature_header(value: str) -> dict[str, str]:
    parts: dict[str, str] = {}
    for item in value.split(","):
        match = _SIGNATURE_PART_RE.match(item)
        if not match:
            continue
        parts[match.group(1).strip()] = match.group(2).strip()
    return parts


def verify_webhook_signature(
    *,
    x_signature: str,
    x_request_id: str,
    data_id: str,
    secret: str,
    now: datetime | None = None,
    tolerance_seconds: int = 600,
) -> bool:
    """Valida ``x-signature`` conforme o manifest oficial do Mercado Pago."""
    if not secret or not x_signature:
        return False
    parts = _parse_signature_header(x_signature)
    timestamp = parts.get("ts")
    received = parts.get("v1")
    if not timestamp or not received:
        return False
    try:
        ts_value = int(timestamp)
    except ValueError:
        return False
    # A API envia timestamp em segundos ou milissegundos conforme o emissor.
    ts_seconds = ts_value / 1000 if ts_value > 10_000_000_000 else ts_value
    current = (now or datetime.now(UTC)).timestamp()
    if abs(current - ts_seconds) > tolerance_seconds:
        return False
    manifest_parts: list[str] = []
    if data_id:
        manifest_parts.append(f"id:{data_id};")
    if x_request_id:
        manifest_parts.append(f"request-id:{x_request_id};")
    manifest_parts.append(f"ts:{timestamp};")
    manifest = "".join(manifest_parts)
    expected = hmac.new(
        secret.encode("utf-8"),
        manifest.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, received)


def parse_webhook_event(payload: dict[str, Any]) -> MercadoPagoWebhookEvent | None:
    """Extrai tipo/data_id/user_id de um webhook do Mercado Pago."""
    event_type = payload.get("type") or payload.get("topic")
    if not isinstance(event_type, str) or not event_type.strip():
        return None
    data = payload.get("data")
    data_id: object = data.get("id") if isinstance(data, dict) else None
    if data_id is None:
        data_id = payload.get("resource")
    if data_id is None:
        return None
    user_id = payload.get("user_id")
    return MercadoPagoWebhookEvent(
        type=event_type.strip(),
        data_id=str(data_id),
        user_id=str(user_id) if user_id is not None else None,
        live_mode=bool(payload.get("live_mode", False)),
    )
