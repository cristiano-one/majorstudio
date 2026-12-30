"""Regras de autenticação: login, refresh rotativo e revogação."""

import asyncio
import time
import uuid
from collections.abc import Awaitable
from datetime import datetime
from typing import Any, cast
from uuid import UUID

from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.schemas import TokenPair
from app.core.auth.security import (
    InvalidTokenError,
    TokenType,
    auth_version_key,
    create_access_token,
    create_refresh_token,
    decode_token,
    denylist_key,
    refresh_key,
    refresh_reuse_key,
    revoked_at_key,
    verify_dummy_password,
    verify_password,
)
from app.core.config import settings
from app.core.rate_limit import (
    auth_rate_limit_key,
    enforce_key_rate_limit,
    global_auth_rate_limit_key,
    reset_rate_limits,
)
from app.db.rls import set_tenant_context
from app.models.tenant import Tenant
from app.models.user import User
from app.modules.billing.access import ensure_tenant_access


class InvalidCredentialsError(Exception):
    """Credenciais inválidas (mensagem pública sempre genérica)."""


class InvalidRefreshTokenError(Exception):
    """Refresh token inválido, expirado, revogado ou reutilizado."""


# Reivindica o refresh token de forma atômica. Se outra requisição já estiver
# rotacionando (ou tiver acabado de rotacionar), devolve o marcador/par para
# tolerar a corrida de múltiplas abas sem derrubar a sessão.
_REFRESH_CLAIM_SCRIPT = """
local stored = redis.call('GET', KEYS[1])
if stored then
  redis.call('DEL', KEYS[1])
  redis.call('SET', KEYS[2], ARGV[1], 'EX', ARGV[2])
  return {1, stored}
end
local reused = redis.call('GET', KEYS[2])
if reused then
  return {2, reused}
end
return {0}
"""

_REFRESH_PROCESSING = "processing"
_REFRESH_PROCESSING_TTL_SECONDS = 5
_REFRESH_WAIT_ATTEMPTS = 20
_REFRESH_WAIT_INTERVAL_SECONDS = 0.1


async def revoke_access_token(
    redis: Redis,
    *,
    tenant_id: UUID,
    jti: str,
    expires_at: datetime,
) -> None:
    """Adiciona o access token à denylist até seu vencimento."""
    ttl = int(expires_at.timestamp()) - int(time.time())
    if ttl > 0:
        await redis.set(denylist_key(tenant_id, jti), "1", ex=ttl)


async def get_auth_version(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
) -> int:
    """Versão atual de credencial/sessão do usuário (0 quando nunca revogado)."""
    raw = await redis.get(auth_version_key(tenant_id, user_id))
    if raw is None:
        return 0
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


async def revoke_refresh_token(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
    refresh_token: str,
) -> None:
    """Remove o refresh token do Redis; se já foi rotacionado, revoga a sessão.

    Um logout que chega com um refresh token antigo (por exemplo, capturado
    antes de outra aba rotacioná-lo) já não encontra a chave do jti atual.
    Nesse caso revogamos todas as sessões do usuário para que o descendente
    rotacionado não sobreviva ao logout.
    """
    try:
        payload = decode_token(refresh_token, expected_type=TokenType.REFRESH)
    except InvalidTokenError:
        return
    if payload.tenant_id != tenant_id or payload.user_id != user_id:
        return
    deleted = await redis.delete(refresh_key(payload.tenant_id, payload.jti))
    await redis.delete(refresh_reuse_key(payload.tenant_id, payload.jti))
    if not deleted:
        await revoke_all_sessions(
            redis,
            tenant_id=payload.tenant_id,
            user_id=payload.user_id,
        )


async def revoke_all_sessions(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
) -> None:
    """Invalida todos os tokens do usuário a partir de agora."""
    ttl = settings.jwt_refresh_token_expire_days * 24 * 60 * 60
    version_key = auth_version_key(tenant_id, user_id)
    async with redis.pipeline(transaction=True) as pipeline:
        pipeline.incr(version_key)
        pipeline.expire(version_key, ttl)
        pipeline.set(
            revoked_at_key(tenant_id, user_id),
            str(int(time.time() * 1000)),
            ex=ttl,
        )
        await pipeline.execute()


class AuthService:
    """Orquestra login e rotação de tokens com contexto RLS."""

    def __init__(self, session: AsyncSession, redis: Redis) -> None:
        self.session = session
        self.redis = redis

    async def login(
        self,
        *,
        tenant_slug: str,
        email: str,
        password: str,
        client_ip: str | None = None,
    ) -> TokenPair:
        tenant_id = await self._resolve_tenant(tenant_slug)
        normalized_email = email.strip().lower()
        window_seconds = settings.auth_rate_limit_window_seconds
        limit_keys: list[str] = []
        ip_key = global_auth_rate_limit_key(
            "login_ip",
            client_ip or "unknown",
        )
        await enforce_key_rate_limit(
            self.redis,
            key=ip_key,
            limit=settings.auth_login_ip_max_attempts,
            window_seconds=window_seconds,
        )
        limit_keys.append(ip_key)
        if tenant_id is not None:
            account_key = auth_rate_limit_key(
                tenant_id,
                "login_account",
                normalized_email,
            )
            await enforce_key_rate_limit(
                self.redis,
                key=account_key,
                limit=settings.auth_login_max_attempts,
                window_seconds=window_seconds,
            )
            limit_keys.append(account_key)

        if tenant_id is None:
            verify_dummy_password(password)
            raise InvalidCredentialsError

        await set_tenant_context(self.session, tenant_id)
        user = await self.session.scalar(
            select(User).where(User.email == normalized_email)
        )
        if user is None:
            verify_dummy_password(password)
            raise InvalidCredentialsError
        user_id = user.id
        # Captura a versão antes de reler a senha/estado: uma revogação
        # concorrente incrementa a versão e invalida o par emitido com a
        # versão antiga, mesmo que o iat do token seja posterior.
        auth_version = await get_auth_version(
            self.redis,
            tenant_id=tenant_id,
            user_id=user_id,
        )
        user = await self.session.scalar(
            select(User)
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        )
        if user is None or not user.is_active:
            verify_dummy_password(password)
            raise InvalidCredentialsError
        if not verify_password(password, user.hashed_password):
            raise InvalidCredentialsError

        tenant = await self.session.get(Tenant, tenant_id)
        if tenant is None:
            raise InvalidCredentialsError
        await ensure_tenant_access(self.session, tenant)

        pair = await self._issue_pair(user, auth_version=auth_version)
        await reset_rate_limits(self.redis, *limit_keys)
        return pair

    async def refresh(self, refresh_token: str) -> TokenPair:
        try:
            payload = decode_token(refresh_token, expected_type=TokenType.REFRESH)
        except InvalidTokenError as exc:
            raise InvalidRefreshTokenError from exc

        auth_version = await get_auth_version(
            self.redis,
            tenant_id=payload.tenant_id,
            user_id=payload.user_id,
        )
        if payload.auth_version != auth_version:
            raise InvalidRefreshTokenError

        revoked_at = await self.redis.get(
            revoked_at_key(payload.tenant_id, payload.user_id)
        )
        if revoked_at is not None and payload.issued_at_ms <= int(revoked_at):
            raise InvalidRefreshTokenError

        await set_tenant_context(self.session, payload.tenant_id)
        tenant = await self.session.get(Tenant, payload.tenant_id)
        if tenant is None:
            raise InvalidRefreshTokenError
        await ensure_tenant_access(self.session, tenant)

        token_key = refresh_key(payload.tenant_id, payload.jti)
        reuse_key = refresh_reuse_key(payload.tenant_id, payload.jti)
        claim = await cast(
            Awaitable[list[Any]],
            self.redis.eval(
                _REFRESH_CLAIM_SCRIPT,
                2,
                token_key,
                reuse_key,
                _REFRESH_PROCESSING,
                str(_REFRESH_PROCESSING_TTL_SECONDS),
            ),
        )
        status = int(claim[0])
        value = claim[1] if len(claim) > 1 else None

        if status == 0:
            # Reuso fora da janela de tolerância: revoga todas as sessões.
            await revoke_all_sessions(
                self.redis,
                tenant_id=payload.tenant_id,
                user_id=payload.user_id,
            )
            raise InvalidRefreshTokenError

        if status == 2:
            text = value.decode("utf-8") if isinstance(value, bytes) else str(value)
            if text != _REFRESH_PROCESSING:
                try:
                    grace_pair = TokenPair.model_validate_json(text)
                except ValueError:
                    pass
                else:
                    validated = await self._validate_grace_pair(grace_pair)
                    if validated is not None:
                        return validated
                    raise InvalidRefreshTokenError
            waited = await self._wait_for_reuse_pair(reuse_key)
            if waited is None:
                raise InvalidRefreshTokenError
            validated = await self._validate_grace_pair(waited)
            if validated is None:
                raise InvalidRefreshTokenError
            return validated

        stored_user_id = value.decode("utf-8") if isinstance(value, bytes) else str(value)
        if stored_user_id != str(payload.user_id):
            await revoke_all_sessions(
                self.redis,
                tenant_id=payload.tenant_id,
                user_id=payload.user_id,
            )
            raise InvalidRefreshTokenError

        await set_tenant_context(self.session, payload.tenant_id)
        user = await self.session.get(User, payload.user_id)
        if user is None or not user.is_active:
            raise InvalidRefreshTokenError

        pair = await self._issue_pair(user, auth_version=auth_version)
        grace = settings.jwt_refresh_reuse_grace_seconds
        if grace > 0:
            await self.redis.set(
                reuse_key,
                pair.model_dump_json(),
                ex=grace,
            )
        else:
            await self.redis.delete(reuse_key)
        return pair

    async def _validate_grace_pair(self, pair: TokenPair) -> TokenPair | None:
        """Só devolve o par da janela se o refresh novo ainda estiver ativo."""
        try:
            payload = decode_token(
                pair.refresh_token,
                expected_type=TokenType.REFRESH,
            )
        except InvalidTokenError:
            return None
        stored = await self.redis.get(refresh_key(payload.tenant_id, payload.jti))
        if stored is None:
            return None
        stored_user_id = (
            stored.decode("utf-8") if isinstance(stored, bytes) else str(stored)
        )
        return pair if stored_user_id == str(payload.user_id) else None

    async def _wait_for_reuse_pair(self, key: str) -> TokenPair | None:
        """Aguarda a outra requisição concluir a rotação e devolve o mesmo par."""
        for _ in range(_REFRESH_WAIT_ATTEMPTS):
            await asyncio.sleep(_REFRESH_WAIT_INTERVAL_SECONDS)
            raw = await self.redis.get(key)
            if raw is None:
                return None
            text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
            if text == _REFRESH_PROCESSING:
                continue
            try:
                return TokenPair.model_validate_json(text)
            except ValueError:
                return None
        return None

    async def _resolve_tenant(self, slug: str) -> UUID | None:
        value = await self.session.scalar(
            text(
                "SELECT public.resolve_tenant_id_by_slug_for_auth(:slug)"
            ),
            {"slug": slug.strip().lower()},
        )
        if value is None:
            return None
        return uuid.UUID(str(value))

    async def _issue_pair(self, user: User, *, auth_version: int) -> TokenPair:
        access_token, _, _ = create_access_token(
            user.id,
            user.tenant_id,
            user.role,
            auth_version=auth_version,
        )
        refresh_token, refresh_jti, _ = create_refresh_token(
            user.id,
            user.tenant_id,
            user.role,
            auth_version=auth_version,
        )
        ttl = settings.jwt_refresh_token_expire_days * 24 * 60 * 60
        await self.redis.set(
            refresh_key(user.tenant_id, refresh_jti),
            str(user.id),
            ex=ttl,
        )
        return TokenPair(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=settings.jwt_access_token_expire_minutes * 60,
        )
