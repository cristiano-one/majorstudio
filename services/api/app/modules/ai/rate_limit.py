"""Rate limit e concorrência das chamadas pagas da MAJOR IA.

Protege o provedor externo (Groq/Whisper) contra abuso por usuário/tenant em
``/ai/command`` e ``/ai/command/transcribe``. Todas as chaves Redis são
prefixadas pelo tenant e usam hash da identidade (nunca user id em texto puro).
"""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from app.core.config import settings
from app.core.locks import acquire_lock, release_lock
from app.core.rate_limit import enforce_key_rate_limit
from app.core.redis import tenant_key
from redis.asyncio import Redis

AI_COMMAND_RATE_LIMIT_MAX = 20
AI_COMMAND_RATE_LIMIT_WINDOW_SECONDS = 60
AI_COMMAND_TENANT_RATE_LIMIT_MAX = 200
AI_TRANSCRIBE_RATE_LIMIT_MAX = 10
AI_TRANSCRIBE_RATE_LIMIT_WINDOW_SECONDS = 60
AI_TRANSCRIBE_TENANT_RATE_LIMIT_MAX = 100


class AiInFlightLimitError(Exception):
    """Já existe uma chamada paga da MAJOR IA em andamento para o usuário."""


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def ai_rate_limit_key(
    tenant_id: UUID,
    scope: str,
    identity: str,
) -> str:
    return tenant_key(
        tenant_id,
        "ai",
        "ratelimit",
        scope,
        _digest(identity),
    )


def ai_in_flight_key(
    tenant_id: UUID,
    scope: str,
    identity: str,
) -> str:
    return tenant_key(
        tenant_id,
        "ai",
        "inflight",
        scope,
        _digest(identity),
    )


async def enforce_ai_rate_limit(
    redis: Redis,
    *,
    tenant_id: UUID,
    scope: str,
    user_id: UUID,
) -> None:
    """Aplica limites por usuário e por tenant antes de chamar o provedor."""
    if scope == "transcribe":
        user_limit = AI_TRANSCRIBE_RATE_LIMIT_MAX
        tenant_limit = AI_TRANSCRIBE_TENANT_RATE_LIMIT_MAX
        window = AI_TRANSCRIBE_RATE_LIMIT_WINDOW_SECONDS
    else:
        user_limit = AI_COMMAND_RATE_LIMIT_MAX
        tenant_limit = AI_COMMAND_TENANT_RATE_LIMIT_MAX
        window = AI_COMMAND_RATE_LIMIT_WINDOW_SECONDS
    await enforce_key_rate_limit(
        redis,
        key=ai_rate_limit_key(tenant_id, scope, f"user:{user_id}"),
        limit=user_limit,
        window_seconds=window,
    )
    await enforce_key_rate_limit(
        redis,
        key=ai_rate_limit_key(tenant_id, scope, "tenant"),
        limit=tenant_limit,
        window_seconds=window,
    )


@asynccontextmanager
async def ai_in_flight_slot(
    redis: Redis,
    *,
    tenant_id: UUID,
    scope: str,
    user_id: UUID,
    ttl_seconds: int,
) -> AsyncIterator[None]:
    """Garante no máximo uma chamada paga em voo por usuário/tenant."""
    key = ai_in_flight_key(tenant_id, scope, f"user:{user_id}")
    token = await acquire_lock(redis, key, ttl_seconds=max(30, ttl_seconds))
    if token is None:
        raise AiInFlightLimitError(
            "Já existe uma chamada da MAJOR IA em andamento. Aguarde a conclusão."
        )
    try:
        yield
    finally:
        await release_lock(redis, key, token)


def command_in_flight_ttl() -> int:
    return int(settings.ai_command_timeout_seconds * 2 + 30)


def transcribe_in_flight_ttl() -> int:
    return int(max(settings.groq_test_timeout_seconds, 30.0) + 30)
