"""Rascunhos de ações da MAJOR IA (Human-in-the-Loop via Redis).

A LLM nunca executa mutations diretamente. As ferramentas de escrita apenas
criam um rascunho vinculado ao tenant e ao usuário que pediu a ação; a execução
só acontece quando a pessoa confirma na interface.
"""

from __future__ import annotations

from collections.abc import Awaitable
from datetime import UTC, datetime
from enum import StrEnum
from typing import cast
from uuid import UUID, uuid4

from app.core.redis import tenant_key
from app.modules.ai.privacy import decrypt_text, encrypt_text
from pydantic import BaseModel, Field
from redis.asyncio import Redis

DRAFT_TTL_SECONDS = 10 * 60


class DraftKind(StrEnum):
    """Tipos de ação que exigem confirmação humana."""

    SCHEDULE = "schedule"
    RESCHEDULE = "reschedule"
    CANCEL = "cancel"
    EXPENSE = "expense"


class DraftAction(BaseModel):
    """Rascunho exposto para a interface (sem dados sensíveis)."""

    id: UUID
    kind: DraftKind
    summary: str


class StoredDraft(BaseModel):
    """Rascunho persistido no Redis até a confirmação ou expiração."""

    id: UUID
    tenant_id: UUID
    user_id: UUID
    kind: DraftKind
    summary: str
    payload: dict[str, str] = Field(default_factory=dict)
    created_at: datetime


_CONSUME_DRAFT_SCRIPT = """
local value = redis.call('GET', KEYS[1])
if not value then
    return nil
end
local pttl = redis.call('PTTL', KEYS[1])
redis.call('DEL', KEYS[1])
return {value, pttl}
"""


def _draft_key(tenant_id: UUID, draft_id: UUID) -> str:
    return tenant_key(tenant_id, "ai", "draft", str(draft_id))


async def store_draft(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
    kind: DraftKind,
    summary: str,
    payload: dict[str, str],
) -> DraftAction:
    """Grava o rascunho com TTL e devolve a versão pública."""
    draft = StoredDraft(
        id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        kind=kind,
        summary=summary,
        payload=payload,
        created_at=datetime.now(UTC),
    )
    await redis.set(
        _draft_key(tenant_id, draft.id),
        encrypt_text(draft.model_dump_json()),
        ex=DRAFT_TTL_SECONDS,
    )
    return DraftAction(id=draft.id, kind=draft.kind, summary=draft.summary)


async def load_draft(
    redis: Redis,
    *,
    tenant_id: UUID,
    draft_id: UUID,
) -> StoredDraft | None:
    """Carrega um rascunho do tenant; nunca aceita tenant vindo do cliente."""
    raw = await redis.get(_draft_key(tenant_id, draft_id))
    if raw is None:
        return None
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        decrypted = decrypt_text(text)
        draft = StoredDraft.model_validate_json(decrypted)
    except Exception:
        return None
    if draft.tenant_id != tenant_id:
        return None
    return draft


async def delete_draft(
    redis: Redis,
    *,
    tenant_id: UUID,
    draft_id: UUID,
) -> None:
    """Remove o rascunho após execução (ou cancelamento)."""
    await redis.delete(_draft_key(tenant_id, draft_id))


async def consume_draft(
    redis: Redis,
    *,
    tenant_id: UUID,
    draft_id: UUID,
) -> tuple[StoredDraft, str, int] | None:
    """Consome atomicamente o rascunho (GETDEL) devolvendo-o para execução.

    Retorna ``(draft, encrypted_raw, ttl_ms)`` ou ``None`` se o rascunho já
    foi consumido/expirado. O chamador deve restaurá-lo com :func:`restore_draft`
    se a mutação falhar antes do commit.
    """
    raw = await cast(
        Awaitable[object],
        redis.eval(
            _CONSUME_DRAFT_SCRIPT,
            1,
            _draft_key(tenant_id, draft_id),
        ),
    )
    if not raw:
        return None
    if not isinstance(raw, (list, tuple)) or len(raw) < 1:
        return None
    raw_value = raw[0]
    pttl = int(raw[1]) if len(raw) > 1 and raw[1] is not None else 0
    encrypted = (
        raw_value.decode("utf-8")
        if isinstance(raw_value, bytes)
        else str(raw_value)
    )
    try:
        decrypted = decrypt_text(encrypted)
        draft = StoredDraft.model_validate_json(decrypted)
    except Exception:
        return None
    if draft.tenant_id != tenant_id:
        return None
    return draft, encrypted, pttl


async def restore_draft(
    redis: Redis,
    *,
    tenant_id: UUID,
    draft_id: UUID,
    encrypted: str,
    ttl_ms: int,
) -> None:
    """Restaura um rascunho consumido quando a execução falha antes do commit."""
    key = _draft_key(tenant_id, draft_id)
    if ttl_ms > 0:
        await redis.set(key, encrypted, px=ttl_ms)
    else:
        await redis.set(key, encrypted, ex=DRAFT_TTL_SECONDS)
