"""Tokens de uso único (reset de senha e convite) vinculados ao usuário."""

from collections.abc import Callable
from uuid import UUID

from redis.asyncio import Redis

from app.core.auth.security import (
    invite_key,
    invite_pointer_key,
    password_reset_key,
    password_reset_pointer_key,
)

KeyFactory = Callable[[UUID, str], str]
PointerFactory = Callable[[UUID, UUID], str]


def _text(value: bytes | str) -> str:
    return value.decode("utf-8") if isinstance(value, bytes) else str(value)


def _factories(kind: str) -> tuple[KeyFactory, PointerFactory]:
    if kind == "reset":
        return password_reset_key, password_reset_pointer_key
    if kind == "invite":
        return invite_key, invite_pointer_key
    raise ValueError(f"tipo de token desconhecido: {kind}")


async def issue_one_time_token(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
    token: str,
    ttl_seconds: int,
    kind: str,
) -> None:
    """Emite um token e invalida o token anterior do mesmo tipo/usuário."""
    key_factory, pointer_factory = _factories(kind)
    pointer_key = pointer_factory(tenant_id, user_id)
    previous = await redis.get(pointer_key)
    async with redis.pipeline(transaction=True) as pipeline:
        if previous is not None:
            previous_token = _text(previous)
            if previous_token != token:
                pipeline.delete(key_factory(tenant_id, previous_token))
        pipeline.set(key_factory(tenant_id, token), str(user_id), ex=ttl_seconds)
        pipeline.set(pointer_key, token, ex=ttl_seconds)
        await pipeline.execute()


async def clear_user_credential_tokens(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
    presented_key: str | None = None,
) -> None:
    """Remove todos os tokens de reset e convite ativos do usuário."""
    keys: list[str] = []
    if presented_key:
        keys.append(presented_key)
    for key_factory, pointer_factory in (
        (password_reset_key, password_reset_pointer_key),
        (invite_key, invite_pointer_key),
    ):
        pointer_key = pointer_factory(tenant_id, user_id)
        keys.append(pointer_key)
        previous = await redis.get(pointer_key)
        if previous is not None:
            keys.append(key_factory(tenant_id, _text(previous)))
    if keys:
        await redis.delete(*keys)
