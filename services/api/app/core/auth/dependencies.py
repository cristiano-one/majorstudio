"""Dependência de autenticação: deriva o Principal do access token."""

from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.security import (
    InvalidTokenError,
    TokenType,
    auth_version_key,
    decode_token,
    denylist_key,
    revoked_at_key,
)
from app.core.redis import get_redis
from app.db.rls import set_tenant_context
from app.db.session import get_session
from app.models.tenant import Tenant
from app.models.user import User, UserRole
from app.modules.billing.access import (
    TENANT_ACCESS_BLOCKED_DETAIL,
    TenantAccessBlockedError,
    ensure_tenant_access,
)

_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    """Contexto autenticado injetado nas rotas."""

    user_id: UUID
    tenant_id: UUID
    role: UserRole
    jti: str
    issued_at: datetime
    expires_at: datetime
    auth_version: int = 0


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def get_current_principal(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    redis: Redis = Depends(get_redis),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    """Valida o access token, denylist, revogação e acesso do tenant.

    O estado do tenant/billing é lido do banco a cada requisição para que o
    bloqueio tenha efeito imediato em tokens já emitidos. Tenant ausente é
    tratado como token inválido (401); tenant inativo ou com billing
    BLOCKED/CANCELED responde 403.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized()

    try:
        payload = decode_token(credentials.credentials, expected_type=TokenType.ACCESS)
    except InvalidTokenError as exc:
        raise _unauthorized() from exc

    async with redis.pipeline(transaction=False) as pipeline:
        pipeline.exists(denylist_key(payload.tenant_id, payload.jti))
        pipeline.get(revoked_at_key(payload.tenant_id, payload.user_id))
        pipeline.get(auth_version_key(payload.tenant_id, payload.user_id))
        results = await pipeline.execute()

    if results[0]:
        raise _unauthorized()

    revoked_at = results[1]
    if revoked_at is not None and payload.issued_at_ms <= int(revoked_at):
        raise _unauthorized()

    raw_version = results[2]
    try:
        current_version = int(raw_version) if raw_version is not None else 0
    except (TypeError, ValueError) as exc:
        raise _unauthorized() from exc
    if payload.auth_version != current_version:
        raise _unauthorized()

    await set_tenant_context(session, payload.tenant_id)
    tenant = await session.get(Tenant, payload.tenant_id)
    if tenant is None:
        raise _unauthorized()
    try:
        await ensure_tenant_access(session, tenant)
    except TenantAccessBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=TENANT_ACCESS_BLOCKED_DETAIL,
        ) from exc

    return Principal(
        user_id=payload.user_id,
        tenant_id=payload.tenant_id,
        role=payload.role,
        jti=payload.jti,
        issued_at=payload.issued_at,
        expires_at=payload.expires_at,
        auth_version=payload.auth_version,
    )


def require_roles(*allowed_roles: UserRole) -> Callable[..., Awaitable[Principal]]:
    """Fábrica de dependência que exige um dos papéis informados (RBAC)."""

    async def dependency(
        principal: Principal = Depends(get_current_principal),
    ) -> Principal:
        if principal.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Acesso negado",
            )
        return principal

    return dependency


async def get_tenant_session(
    principal: Principal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_session),
) -> AsyncIterator[AsyncSession]:
    """Fornece a sessão com app.current_tenant_id já definido (RLS)."""
    await set_tenant_context(session, principal.tenant_id)
    yield session


async def require_ai_inbox(
    principal: Principal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_session),
) -> Principal:
    """Permite OWNER/ADMIN ou colaborador com permissão explícita.

    A permissão é lida do banco em cada requisição para que a revogação tenha
    efeito imediato, sem esperar o token expirar.
    """
    if principal.role in (UserRole.OWNER, UserRole.ADMIN):
        return principal
    await set_tenant_context(session, principal.tenant_id)
    user = await session.get(User, principal.user_id)
    if (
        user is None
        or not user.is_active
        or not user.can_manage_ai_inbox
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso negado",
        )
    return principal
