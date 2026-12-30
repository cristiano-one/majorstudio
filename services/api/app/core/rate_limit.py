"""Rate limit atômico no Redis para endpoints públicos e de autenticação."""

import hashlib
from collections.abc import Awaitable, Sequence
from typing import cast
from uuid import UUID

from redis.asyncio import Redis

from app.core.redis import tenant_key

_RATE_LIMIT_SCRIPT = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('TTL', KEYS[1])
if ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""

# Namespace sintético para buckets globais (sem tenant autenticado), mantendo
# o prefixo `tenant:` exigido para chaves Redis.
_GLOBAL_AUTH_TENANT_ID = UUID("00000000-0000-0000-0000-000000000000")


class RateLimitExceededError(Exception):
    """Limite de requisições excedido para o tenant/identidade."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("Muitas solicitações. Tente novamente em instantes.")
        self.retry_after = max(1, int(retry_after))


def _digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def rate_limit_key(
    tenant_id: UUID,
    scope: str,
    *identities: str,
) -> str:
    """Chave sempre prefixada pelo tenant e com hash (nunca IP/token bruto)."""
    joined = "|".join(identities) if identities else "anonymous"
    return tenant_key(
        tenant_id,
        "public",
        "ratelimit",
        scope,
        _digest(joined),
    )


def auth_rate_limit_key(
    tenant_id: UUID,
    scope: str,
    *identities: str,
) -> str:
    """Chave de rate limit de autenticação prefixada pelo tenant."""
    joined = "|".join(identities) if identities else "anonymous"
    return tenant_key(
        tenant_id,
        "auth",
        "ratelimit",
        scope,
        _digest(joined),
    )


def global_auth_rate_limit_key(scope: str, *identities: str) -> str:
    """Chave de rate limit de auth sem tenant (exposta como `tenant:<id>:`)."""
    return auth_rate_limit_key(_GLOBAL_AUTH_TENANT_ID, scope, *identities)


async def enforce_key_rate_limit(
    redis: Redis,
    *,
    key: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Incrementa atomicamente o contador da chave e levanta 429 lógico."""
    if limit <= 0 or window_seconds <= 0:
        return
    raw = await cast(
        Awaitable[object],
        redis.eval(_RATE_LIMIT_SCRIPT, 1, key, str(window_seconds)),
    )
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        current = int(cast(int | str, raw[0]))
        ttl = int(cast(int | str, raw[1]))
    else:
        current = 1
        ttl = window_seconds
    if current > limit:
        raise RateLimitExceededError(ttl if ttl > 0 else window_seconds)


async def reset_rate_limits(redis: Redis, *keys: str) -> None:
    """Remove contadores (ex.: após login bem-sucedido)."""
    filtered = tuple(key for key in keys if key)
    if filtered:
        await redis.delete(*filtered)


async def enforce_rate_limit(
    redis: Redis,
    *,
    tenant_id: UUID,
    scope: str,
    identities: Sequence[str],
    limit: int,
    window_seconds: int,
) -> None:
    """Incrementa o contador de forma atômica (Lua) e levanta 429 lógico."""
    if limit <= 0 or window_seconds <= 0:
        return
    key = rate_limit_key(tenant_id, scope, *identities)
    await enforce_key_rate_limit(
        redis,
        key=key,
        limit=limit,
        window_seconds=window_seconds,
    )
