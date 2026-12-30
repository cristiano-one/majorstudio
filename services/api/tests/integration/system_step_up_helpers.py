"""Helpers para gerar o header step-up nos testes de integração do console."""

from uuid import UUID

from app.core.config import settings
from app.core.system_step_up import (
    DEFAULT_STEP_UP_TTL_SECONDS,
    STEP_UP_HEADER,
    create_step_up_token,
)


def system_step_up_token(
    action: str,
    tenant_id: UUID | str,
    *,
    secret: str | None = None,
    ttl_seconds: int = DEFAULT_STEP_UP_TTL_SECONDS,
) -> str:
    """Gera um token step-up novo (nonce único) para a ação/tenant."""
    return create_step_up_token(
        secret=settings.system_step_up_secret if secret is None else secret,
        action=action,
        tenant_id=tenant_id,
        ttl_seconds=ttl_seconds,
    )


def system_step_up_header(
    action: str,
    tenant_id: UUID | str,
    *,
    secret: str | None = None,
    ttl_seconds: int = DEFAULT_STEP_UP_TTL_SECONDS,
) -> dict[str, str]:
    """Retorna o header HTTP com um token step-up de uso único."""
    return {
        STEP_UP_HEADER: system_step_up_token(
            action,
            tenant_id,
            secret=secret,
            ttl_seconds=ttl_seconds,
        )
    }
