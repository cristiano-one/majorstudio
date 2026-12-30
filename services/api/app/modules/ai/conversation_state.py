"""Coordenação entre turnos de IA em voo e o encerramento de conversas.

O encerramento de uma conversa purga cofre PII e histórico no Redis. Um turno
de IA iniciado antes do encerramento não pode recriar essas chaves depois da
purga; para isso usamos um lock curto por conversa + marcador de conversa
encerrada (além de conferir o status no banco quando há sessão disponível).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from app.core.config import settings
from app.core.locks import acquire_lock, release_lock
from app.core.redis import tenant_key
from app.models import AiConversation, ConversationStatus
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class ConversationStateBusyError(Exception):
    """Lock de estado da conversa ocupado por outro turno/encerramento."""


def conversation_state_lock_key(
    tenant_id: UUID,
    conversation_id: UUID,
) -> str:
    return tenant_key(
        tenant_id,
        "ai",
        "conversation",
        "state",
        str(conversation_id),
    )


def conversation_closed_marker_key(
    tenant_id: UUID,
    conversation_id: UUID,
) -> str:
    return tenant_key(
        tenant_id,
        "ai",
        "conversation",
        "closed",
        str(conversation_id),
    )


def _closed_marker_ttl() -> int:
    return max(
        3600,
        int(settings.ai_privacy_ttl_seconds),
        int(settings.ai_command_history_ttl_seconds),
    )


@asynccontextmanager
async def conversation_state_lock(
    redis: Redis | None,
    *,
    tenant_id: UUID,
    conversation_id: UUID,
    ttl_seconds: int = 30,
    wait_seconds: float = 2.0,
) -> AsyncIterator[None]:
    """Serializa persistência de turno e encerramento/purga da conversa."""
    if redis is None:
        yield
        return
    key = conversation_state_lock_key(tenant_id, conversation_id)
    token = await acquire_lock(redis, key, ttl_seconds=max(1, ttl_seconds))
    if token is None and wait_seconds > 0:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + wait_seconds
        while token is None and loop.time() < deadline:
            await asyncio.sleep(0.05)
            token = await acquire_lock(
                redis,
                key,
                ttl_seconds=max(1, ttl_seconds),
            )
    if token is None:
        raise ConversationStateBusyError("Conversa em atualização por outro turno.")
    try:
        yield
    finally:
        await release_lock(redis, key, token)


async def mark_conversation_closed(
    redis: Redis | None,
    *,
    tenant_id: UUID,
    conversation_id: UUID,
) -> None:
    """Marca a conversa como encerrada no Redis (impede recriação do cofre)."""
    if redis is None:
        return
    await redis.set(
        conversation_closed_marker_key(tenant_id, conversation_id),
        "1",
        ex=_closed_marker_ttl(),
    )


async def is_conversation_closed(
    session: AsyncSession | None,
    redis: Redis | None,
    *,
    tenant_id: UUID,
    conversation_id: UUID,
) -> bool:
    """Indica se a conversa foi encerrada (banco e/ou marcador Redis)."""
    if redis is not None:
        try:
            if await redis.get(
                conversation_closed_marker_key(tenant_id, conversation_id)
            ):
                return True
        except Exception:
            logger.warning(
                "Falha ao ler marcador de conversa encerrada (tenant_id=%s)",
                tenant_id,
            )
    if session is None:
        return False
    try:
        status = await session.scalar(
            select(AiConversation.status).where(
                AiConversation.id == conversation_id
            )
        )
    except Exception:
        logger.warning(
            "Falha ao consultar status da conversa (tenant_id=%s)",
            tenant_id,
        )
        return False
    return status == ConversationStatus.CLOSED
