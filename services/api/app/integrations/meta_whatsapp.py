"""Graph API mínima para o Embedded Signup (Tech Provider) da Meta.

As funções aqui nunca logam token nem payload de erro bruto. O token devolvido
pelo OAuth é de longa duração e fica cifrado no banco pela camada de serviço.
Respostas da Graph API são lidas com limite de bytes para evitar exaustão de
memória por respostas anormais.
"""

import logging
from dataclasses import dataclass
from typing import Any, cast

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

_TIMEOUT_SECONDS = 15
_MAX_RESPONSE_BYTES = 256 * 1024


class MetaWhatsAppError(Exception):
    """Falha controlada na comunicação com a Meta."""


@dataclass(frozen=True)
class MetaPhoneDetails:
    """Dados públicos do número retornados pela Graph API."""

    display_phone_number: str
    verified_name: str | None
    quality_rating: str | None


@dataclass(frozen=True)
class _GraphResponse:
    """Resposta já limitada em tamanho e decodificada da Graph API."""

    status_code: int
    is_success: bool
    payload: dict[str, object]


def _graph_url(path: str) -> str:
    version = settings.whatsapp_graph_version.strip("/")
    return f"https://graph.facebook.com/{version}/{path.lstrip('/')}"


def _parse_json_object(body: bytes) -> dict[str, object]:
    try:
        payload = httpx.Response(200, content=body).json()
    except ValueError:
        return {}
    return payload if isinstance(payload, dict) else {}


def _parse_content_length(value: str | None) -> int | None:
    if value is None:
        return None
    try:
        length = int(value)
    except ValueError:
        return None
    return length if length >= 0 else None


async def _request_json(
    method: str,
    url: str,
    **kwargs: Any,
) -> _GraphResponse:
    """Executa a chamada com streaming e teto de bytes na resposta."""
    try:
        async with httpx.AsyncClient(timeout=_TIMEOUT_SECONDS) as client:
            stream_factory = getattr(client, "stream", None)
            if callable(stream_factory):
                async with stream_factory(method, url, **kwargs) as response:
                    declared = _parse_content_length(
                        response.headers.get("content-length")
                    )
                    if (
                        declared is not None
                        and declared > _MAX_RESPONSE_BYTES
                    ):
                        raise MetaWhatsAppError(
                            "A Meta retornou uma resposta maior que o permitido."
                        )
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > _MAX_RESPONSE_BYTES:
                            raise MetaWhatsAppError(
                                "A Meta retornou uma resposta maior que o "
                                "permitido."
                            )
                        body.extend(chunk)
                    return _GraphResponse(
                        status_code=response.status_code,
                        is_success=response.is_success,
                        payload=_parse_json_object(bytes(body)),
                    )
            # Compatibilidade com clientes fake de teste que só implementam
            # post/get (o AsyncClient real sempre usa o caminho streaming).
            request = cast(Any, client)
            response = await getattr(request, method.lower())(url, **kwargs)
            payload_obj = response.json()
            return _GraphResponse(
                status_code=response.status_code,
                is_success=response.is_success,
                payload=(
                    payload_obj if isinstance(payload_obj, dict) else {}
                ),
            )
    except MetaWhatsAppError:
        raise
    except httpx.HTTPError:
        raise MetaWhatsAppError(
            "Não foi possível falar com a Meta. Tente novamente."
        ) from None


def _graph_error_code(payload: dict[str, object]) -> str | None:
    error = payload.get("error")
    if not isinstance(error, dict):
        return None
    code = error.get("code")
    if isinstance(code, int | str):
        return str(code)
    return None


def _raise_graph_error(action: str, response: _GraphResponse) -> None:
    code = _graph_error_code(response.payload)
    if code is None:
        logger.warning("Graph API %s falhou com HTTP %s", action, response.status_code)
    else:
        logger.warning(
            "Graph API %s falhou com HTTP %s (code=%s)",
            action,
            response.status_code,
            code,
        )
    raise MetaWhatsAppError(
        "A Meta recusou a operação. Confira a conta e tente novamente."
    )


async def exchange_code_for_token(code: str) -> str:
    """Troca o ``code`` do Embedded Signup por um access token da WABA."""
    if not settings.whatsapp_app_id or not settings.whatsapp_app_secret:
        raise MetaWhatsAppError(
            "Embedded Signup não configurado no servidor."
        )
    params = {
        "client_id": settings.whatsapp_app_id,
        "client_secret": settings.whatsapp_app_secret,
        "code": code,
    }
    # POST com os parâmetros no corpo: o App Secret nunca vai na URL
    # (nem para logs de acesso/proxies do httpx).
    response = await _request_json(
        "POST",
        _graph_url("oauth/access_token"),
        data=params,
    )
    if not response.is_success:
        _raise_graph_error("oauth/access_token", response)
    token = response.payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise MetaWhatsAppError(
            "A Meta não retornou um token de acesso válido."
        )
    return token


async def subscribe_app_to_waba(waba_id: str, access_token: str) -> None:
    """Inscreve o app Major no WABA para receber webhooks ``messages``."""
    response = await _request_json(
        "POST",
        _graph_url(f"{waba_id}/subscribed_apps"),
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if not response.is_success:
        _raise_graph_error("subscribed_apps", response)


async def unsubscribe_app_from_waba(waba_id: str, access_token: str) -> None:
    """Remove a inscrição do app no WABA (desconexão)."""
    response = await _request_json(
        "DELETE",
        _graph_url(f"{waba_id}/subscribed_apps"),
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if not response.is_success:
        _raise_graph_error("subscribed_apps/delete", response)


async def revoke_access_token(access_token: str) -> None:
    """Revoga no provedor a autorização de acesso associada ao token."""
    response = await _request_json(
        "DELETE",
        _graph_url("me/permissions"),
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if not response.is_success:
        _raise_graph_error("me/permissions/delete", response)


async def register_phone_number(
    phone_number_id: str,
    access_token: str,
    pin: str,
) -> None:
    """Registra o número na Cloud API e define o PIN de duas etapas."""
    response = await _request_json(
        "POST",
        _graph_url(f"{phone_number_id}/register"),
        headers={"Authorization": f"Bearer {access_token}"},
        json={"messaging_product": "whatsapp", "pin": pin},
    )
    if not response.is_success:
        _raise_graph_error("register", response)


async def fetch_phone_details(
    phone_number_id: str,
    access_token: str,
) -> MetaPhoneDetails:
    """Confirma o número e busca nome/qualidade exibidos pela Meta."""
    fields = "display_phone_number,verified_name,quality_rating,status"
    response = await _request_json(
        "GET",
        _graph_url(phone_number_id),
        params={"fields": fields},
        headers={"Authorization": f"Bearer {access_token}"},
    )
    if not response.is_success:
        _raise_graph_error("phone_number", response)
    payload = response.payload
    display = payload.get("display_phone_number")
    if not isinstance(display, str) or not display:
        raise MetaWhatsAppError(
            "A Meta não retornou o número de telefone conectado."
        )
    verified_name = payload.get("verified_name")
    quality_rating = payload.get("quality_rating")
    return MetaPhoneDetails(
        display_phone_number=display,
        verified_name=(
            verified_name if isinstance(verified_name, str) else None
        ),
        quality_rating=(
            quality_rating if isinstance(quality_rating, str) else None
        ),
    )
