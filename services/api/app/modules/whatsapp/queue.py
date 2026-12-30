"""Fila assíncrona do webhook oficial de WhatsApp (job whatsapp.inbound).

O endpoint do webhook apenas enfileira a mensagem no tenant (chave Redis
prefixada e dedupe por ``message_id``). O worker consome o job, aplica o
contexto RLS do tenant e chama ``handle_tenant_message`` com um cliente Redis
próprio, fechado em ``finally``.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Awaitable, Mapping
from typing import Any, cast
from uuid import UUID, uuid4

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.redis import create_redis, tenant_key
from app.modules.agenda.public_service import PublicBookingError
from app.modules.ai.service import AiTenantNotFoundError, handle_tenant_message
from app.modules.whatsapp.webhook import MetaInboundMessage

logger = logging.getLogger(__name__)

WHATSAPP_INBOUND_JOB_TYPE = "whatsapp.inbound"
WHATSAPP_INBOUND_JOB_ALIASES: tuple[str, ...] = (
    WHATSAPP_INBOUND_JOB_TYPE,
    "whatsapp.inbound.process",
)
WEBHOOK_RATE_WINDOW_SECONDS = 60
WEBHOOK_RATE_MAX_PER_PHONE = 20
WEBHOOK_RATE_MAX_PER_TENANT = 120


async def allow_whatsapp_inbound_message(
    redis: Redis,
    *,
    tenant_id: UUID,
    phone: str,
    window_seconds: int = WEBHOOK_RATE_WINDOW_SECONDS,
    max_per_phone: int = WEBHOOK_RATE_MAX_PER_PHONE,
    max_per_tenant: int = WEBHOOK_RATE_MAX_PER_TENANT,
) -> bool:
    """Rate limit de entrada do webhook por telefone e por tenant.

    Chaves sempre prefixadas com ``tenant:{tenant_id}:`` e telefone apenas em
    hash (sem PII em claro no Redis).
    """
    window = max(1, int(window_seconds))
    phone_digest = hashlib.sha256(phone.encode("utf-8")).hexdigest()[:32]
    phone_key = tenant_key(
        tenant_id,
        "whatsapp",
        "webhook_rate",
        "phone",
        phone_digest,
    )
    tenant_rate_key = tenant_key(
        tenant_id,
        "whatsapp",
        "webhook_rate",
        "tenant",
    )
    phone_count = int(
        cast(
            int,
            await cast(
                Awaitable[object],
                redis.incr(phone_key),
            ),
        )
    )
    if phone_count == 1:
        await cast(Awaitable[object], redis.expire(phone_key, window))
    if phone_count > max(1, int(max_per_phone)):
        return False
    tenant_count = int(
        cast(
            int,
            await cast(
                Awaitable[object],
                redis.incr(tenant_rate_key),
            ),
        )
    )
    if tenant_count == 1:
        await cast(
            Awaitable[object],
            redis.expire(tenant_rate_key, window),
        )
    return tenant_count <= max(1, int(max_per_tenant))


def build_inbound_job_id(phone_number_id: str, external_id: str | None) -> str:
    """ID estável do job (dedupe por ``phone_number_id:external_id``).

    Sem ``external_id`` não há como correlacionar reenvios da Meta; usa-se um
    fallback único para não deduplicar mensagens distintas por engano.
    """
    if external_id:
        raw = f"{phone_number_id}:{external_id}"
        digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        return f"{WHATSAPP_INBOUND_JOB_TYPE}:{digest}"
    return f"{WHATSAPP_INBOUND_JOB_TYPE}:{uuid4().hex}"


def build_inbound_payload(message: MetaInboundMessage) -> dict[str, Any]:
    """Payload mínimo do job, sem credenciais e sem dados além do necessário."""
    return {
        "phone": message.phone,
        "text": message.text,
        "external_id": message.external_id,
        "phone_number_id": message.phone_number_id,
    }


def _required_text(payload: Mapping[str, Any], field: str) -> str:
    value = payload.get(field)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Payload de WhatsApp inválido: {field}")
    return value


def validate_inbound_payload(
    payload: Mapping[str, Any],
) -> tuple[str, str, str | None]:
    """Valida e extrai ``phone``, ``text`` e ``external_id`` do job."""
    phone = _required_text(payload, "phone")
    text = _required_text(payload, "text")
    raw_phone_number_id = payload.get("phone_number_id")
    if raw_phone_number_id is not None and (
        not isinstance(raw_phone_number_id, str)
        or not raw_phone_number_id.strip()
    ):
        raise ValueError("Payload de WhatsApp inválido: phone_number_id")
    raw_external_id = payload.get("external_id")
    if raw_external_id is None:
        external_id: str | None = None
    elif isinstance(raw_external_id, str) and raw_external_id.strip():
        external_id = raw_external_id
    else:
        raise ValueError("Payload de WhatsApp inválido: external_id")
    return phone, text, external_id


async def process_whatsapp_inbound(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    payload: Mapping[str, Any],
) -> dict[str, object]:
    """Processa uma mensagem inbound já roteada para o tenant.

    Erros inesperados propagam para o mecanismo de retry/dead-letter da fila.
    ``AiTenantNotFoundError``/``PublicBookingError`` são condições definitivas
    (tenant inativo ou telefone inválido) e apenas encerram o job sem retry.
    """
    phone, text, external_id = validate_inbound_payload(payload)
    redis = create_redis(settings.redis_url)
    try:
        response = await handle_tenant_message(
            session,
            redis,
            tenant_id=tenant_id,
            phone=phone,
            text=text,
            external_id=external_id,
            deliver=True,
        )
    except (AiTenantNotFoundError, PublicBookingError):
        logger.info("whatsapp.inbound ignorado tenant=%s", tenant_id)
        return {"status": "ignored"}
    finally:
        await redis.aclose()
    return {
        "status": "processed",
        "intent": response.intent,
        "conversation_id": str(response.conversation_id),
    }
