"""Endpoints de autenticação (login, refresh, logout, perfil e senha)."""

import secrets
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import client_ip, record_audit
from app.core.auth.dependencies import Principal, get_current_principal
from app.core.auth.one_time_tokens import (
    clear_user_credential_tokens,
    issue_one_time_token,
)
from app.core.auth.schemas import (
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    MeResponse,
    RefreshRequest,
    ResetPasswordRequest,
    TokenPair,
)
from app.core.auth.security import (
    hash_password,
    invite_key,
    password_reset_key,
)
from app.core.auth.service import (
    AuthService,
    InvalidCredentialsError,
    InvalidRefreshTokenError,
    revoke_access_token,
    revoke_all_sessions,
    revoke_refresh_token,
)
from app.core.config import settings
from app.core.email import dispatch_email
from app.core.rate_limit import (
    RateLimitExceededError,
    auth_rate_limit_key,
    enforce_key_rate_limit,
    global_auth_rate_limit_key,
)
from app.core.redis import get_redis
from app.db.rls import set_tenant_context
from app.db.session import get_session
from app.models import BusinessProfile, Tenant
from app.models.user import User, UserRole
from app.modules.billing.access import (
    TENANT_ACCESS_BLOCKED_DETAIL,
    TenantAccessBlockedError,
)
from app.modules.tenants.presets import get_business_profile_preset

router = APIRouter(prefix="/auth", tags=["auth"])


def _invalid_credentials() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Credenciais inválidas",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _tenant_access_blocked() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail=TENANT_ACCESS_BLOCKED_DETAIL,
    )


def _too_many_requests(exc: RateLimitExceededError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Muitas solicitações. Tente novamente em instantes.",
        headers={"Retry-After": str(exc.retry_after)},
    )


async def _enforce_global_auth_limit(
    redis: Redis,
    *,
    scope: str,
    identity: str,
    limit: int,
) -> None:
    await enforce_key_rate_limit(
        redis,
        key=global_auth_rate_limit_key(scope, identity),
        limit=limit,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )


async def _enforce_tenant_auth_limit(
    redis: Redis,
    *,
    tenant_id: UUID,
    scope: str,
    identities: tuple[str, ...],
    limit: int,
) -> None:
    await enforce_key_rate_limit(
        redis,
        key=auth_rate_limit_key(tenant_id, scope, *identities),
        limit=limit,
        window_seconds=settings.auth_rate_limit_window_seconds,
    )


@router.post(
    "/login",
    response_model=TokenPair,
    summary="Autentica e emite o par de tokens",
)
async def login(
    body: LoginRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> TokenPair:
    try:
        return await AuthService(session, redis).login(
            tenant_slug=body.tenant_slug,
            email=str(body.email),
            password=body.password,
            client_ip=client_ip(request),
        )
    except RateLimitExceededError as exc:
        raise _too_many_requests(exc) from exc
    except InvalidCredentialsError as exc:
        raise _invalid_credentials() from exc
    except TenantAccessBlockedError as exc:
        raise _tenant_access_blocked() from exc


@router.post(
    "/refresh",
    response_model=TokenPair,
    summary="Rotaciona o refresh token e emite um novo par",
)
async def refresh(
    body: RefreshRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> TokenPair:
    try:
        await _enforce_global_auth_limit(
            redis,
            scope="refresh_ip",
            identity=client_ip(request) or "unknown",
            limit=settings.auth_refresh_ip_max_requests,
        )
        return await AuthService(session, redis).refresh(body.refresh_token)
    except RateLimitExceededError as exc:
        raise _too_many_requests(exc) from exc
    except InvalidRefreshTokenError as exc:
        raise _invalid_credentials() from exc
    except TenantAccessBlockedError as exc:
        raise _tenant_access_blocked() from exc


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoga a sessão atual",
)
async def logout(
    principal: Principal = Depends(get_current_principal),
    body: LogoutRequest | None = None,
    redis: Redis = Depends(get_redis),
) -> Response:
    await revoke_access_token(
        redis,
        tenant_id=principal.tenant_id,
        jti=principal.jti,
        expires_at=principal.expires_at,
    )
    if body is not None and body.refresh_token:
        await revoke_refresh_token(
            redis,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            refresh_token=body.refresh_token,
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/me",
    response_model=MeResponse,
    summary="Retorna o usuário autenticado",
)
async def me(
    principal: Principal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_session),
) -> MeResponse:
    await set_tenant_context(session, principal.tenant_id)
    user = await session.get(User, principal.user_id)
    if user is None:
        raise _invalid_credentials()
    tenant = await session.get(Tenant, principal.tenant_id)
    business_profile = (
        tenant.business_profile
        if tenant is not None
        else BusinessProfile.GENERAL
    )
    preset = get_business_profile_preset(business_profile)
    return MeResponse(
        id=user.id,
        tenant_id=user.tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        business_profile=business_profile,
        capabilities=dict(preset.capabilities),
        terminology=dict(preset.terminology),
        can_manage_ai_inbox=(
            user.role in (UserRole.OWNER, UserRole.ADMIN)
            or user.can_manage_ai_inbox
        ),
        whatsapp_enabled=settings.whatsapp_enabled,
    )


async def _find_tenant(session: AsyncSession, slug: str) -> UUID | None:
    value = await session.scalar(
        text("SELECT public.resolve_tenant_id_by_slug(:slug)"),
        {"slug": slug.strip().lower()},
    )
    if value is None:
        return None
    return UUID(str(value))


@router.post(
    "/forgot-password",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Envia link de recuperação de senha",
)
async def forgot_password(
    body: ForgotPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> dict[str, str]:
    ip_identity = client_ip(request) or "unknown"
    normalized_email = str(body.email).strip().lower()
    normalized_slug = body.tenant_slug.strip().lower()
    try:
        await _enforce_global_auth_limit(
            redis,
            scope="forgot_password_ip",
            identity=ip_identity,
            limit=settings.auth_forgot_password_ip_max_requests,
        )
        tenant_id = await _find_tenant(session, body.tenant_slug)
        if tenant_id is not None:
            await _enforce_tenant_auth_limit(
                redis,
                tenant_id=tenant_id,
                scope="forgot_password_ip",
                identities=(ip_identity,),
                limit=settings.auth_forgot_password_ip_max_requests,
            )
            await _enforce_tenant_auth_limit(
                redis,
                tenant_id=tenant_id,
                scope="forgot_password_email",
                identities=(normalized_email,),
                limit=settings.auth_forgot_password_max_requests,
            )
        else:
            await _enforce_global_auth_limit(
                redis,
                scope="forgot_password_email",
                identity=f"{normalized_slug}|{normalized_email}",
                limit=settings.auth_forgot_password_max_requests,
            )
    except RateLimitExceededError as exc:
        raise _too_many_requests(exc) from exc

    if tenant_id is not None:
        await set_tenant_context(session, tenant_id)
        user = await session.scalar(
            select(User).where(
                User.email == normalized_email,
                User.is_active.is_(True),
            )
        )
        token = secrets.token_urlsafe(32)
        if user is not None:
            await issue_one_time_token(
                redis,
                tenant_id=tenant_id,
                user_id=user.id,
                token=token,
                ttl_seconds=30 * 60,
                kind="reset",
            )
            link = (
                f"{settings.web_base_url}/redefinir-senha"
                f"?tenant={normalized_slug}&token={token}"
            )
            dispatch_email(
                to=user.email,
                subject="Recuperação de senha — Major Studio",
                body=(
                    f"Olá, {user.full_name}.\n\n"
                    f"Para definir uma nova senha, acesse:\n{link}\n\n"
                    "O link expira em 30 minutos."
                ),
            )
    return {
        "message": (
            "Se o e-mail existir, enviaremos um link de recuperação."
        )
    }


async def _reset_password(
    session: AsyncSession,
    redis: Redis,
    *,
    body: ResetPasswordRequest,
    key_factory: Callable[[UUID, str], str],
    request: Request,
    scope: str,
    audit_action: str,
) -> None:
    ip_identity = client_ip(request) or "unknown"
    await _enforce_global_auth_limit(
        redis,
        scope=f"{scope}_ip",
        identity=ip_identity,
        limit=settings.auth_password_reset_max_attempts,
    )
    tenant_id = await _find_tenant(session, body.tenant_slug)
    if tenant_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token inválido ou expirado",
        )
    await _enforce_tenant_auth_limit(
        redis,
        tenant_id=tenant_id,
        scope=f"{scope}_ip",
        identities=(ip_identity,),
        limit=settings.auth_password_reset_max_attempts,
    )
    key = key_factory(tenant_id, body.token)
    user_id = await redis.get(key)
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token inválido ou expirado",
        )
    await set_tenant_context(session, tenant_id)
    user = await session.get(User, UUID(user_id))
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Token inválido ou expirado",
        )
    user.hashed_password = hash_password(body.new_password)
    await session.commit()
    resolved_user_id = user.id
    resolved_role = user.role.value
    await clear_user_credential_tokens(
        redis,
        tenant_id=tenant_id,
        user_id=resolved_user_id,
        presented_key=key,
    )
    await revoke_all_sessions(
        redis,
        tenant_id=tenant_id,
        user_id=resolved_user_id,
    )
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        actor_user_id=resolved_user_id,
        actor_role=resolved_role,
        action=audit_action,
        resource_type="user",
        resource_id=resolved_user_id,
        ip_address=client_ip(request),
        details={"scope": scope},
    )


@router.post(
    "/reset-password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Define nova senha com token de recuperação",
)
async def reset_password(
    body: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    try:
        await _reset_password(
            session,
            redis,
            body=body,
            key_factory=password_reset_key,
            request=request,
            scope="reset",
            audit_action="auth.password_reset",
        )
    except RateLimitExceededError as exc:
        raise _too_many_requests(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/accept-invite",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Aceita convite e define a senha inicial",
)
async def accept_invite(
    body: ResetPasswordRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    try:
        await _reset_password(
            session,
            redis,
            body=body,
            key_factory=invite_key,
            request=request,
            scope="invite",
            audit_action="auth.invite_accepted",
        )
    except RateLimitExceededError as exc:
        raise _too_many_requests(exc) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
