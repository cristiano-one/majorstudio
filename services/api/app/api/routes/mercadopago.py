"""Conexão Mercado Pago por clínica OAuth/token e webhook do gateway."""

import json
import logging
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.mercadopago import (
    MercadoPagoConnectionResponse,
    MercadoPagoConnectTokenRequest,
    MercadoPagoOAuthUrlResponse,
)
from app.core.audit import client_ip, record_audit
from app.core.auth.dependencies import (
    Principal,
    get_tenant_session,
    require_roles,
)
from app.core.config import settings
from app.core.redis import get_redis
from app.db.session import get_session
from app.integrations.mercadopago import MercadoPagoError
from app.models import (
    MercadoPagoAccountStatus,
    TenantPaymentAccount,
    UserRole,
)
from app.modules.payments.mercadopago_service import (
    MercadoPagoAccountConflictError,
    MercadoPagoNotConfiguredError,
    MercadoPagoOAuthStateError,
    MercadoPagoValidationError,
    complete_oauth_connection,
    connect_with_access_token,
    create_oauth_authorization_url,
    disconnect_account,
    get_payment_account,
    oauth_configured,
    webhook_url,
)
from app.modules.payments.webhook import WebhookSignatureError, process_webhook

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/payments/mercadopago", tags=["mercadopago"])

_require_manager = require_roles(UserRole.OWNER, UserRole.ADMIN)
_require_owner = require_roles(UserRole.OWNER)


def _connection_response(
    account: TenantPaymentAccount | None,
) -> MercadoPagoConnectionResponse:
    connected = bool(
        account is not None
        and account.status == MercadoPagoAccountStatus.CONNECTED
        and account.access_token_encrypted
    )
    return MercadoPagoConnectionResponse(
        connected=connected,
        status=(
            account.status
            if account is not None
            else MercadoPagoAccountStatus.DISCONNECTED
        ),
        connection_type=account.connection_type if account is not None else None,
        mp_user_id=account.mp_user_id if account is not None else None,
        connected_at=account.connected_at if account is not None else None,
        oauth_available=oauth_configured(),
        webhook_url=webhook_url(),
    )


@router.get(
    "/connection",
    response_model=MercadoPagoConnectionResponse,
    summary="Estado da conexão Mercado Pago da clínica",
)
async def get_connection_endpoint(
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> MercadoPagoConnectionResponse:
    return _connection_response(
        await get_payment_account(session, principal.tenant_id)
    )


@router.get(
    "/oauth/url",
    response_model=MercadoPagoOAuthUrlResponse,
    summary="Gera URL de autorização OAuth do Mercado Pago",
)
async def oauth_url_endpoint(
    principal: Principal = Depends(_require_owner),
    redis: Redis = Depends(get_redis),
) -> MercadoPagoOAuthUrlResponse:
    try:
        url, expires_in = await create_oauth_authorization_url(
            redis,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
        )
    except MercadoPagoNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    return MercadoPagoOAuthUrlResponse(
        authorization_url=url,
        expires_in=expires_in,
    )


@router.get(
    "/oauth/callback",
    summary="Callback OAuth do Mercado Pago (redireciona para o painel)",
)
async def oauth_callback_endpoint(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> RedirectResponse:
    base = settings.web_base_url.rstrip("/")
    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Callback OAuth incompleto.",
        )
    try:
        account = await complete_oauth_connection(
            session,
            redis,
            code=code,
            state=state,
        )
        await session.commit()
    except MercadoPagoOAuthStateError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    except MercadoPagoAccountConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except MercadoPagoError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Não foi possível concluir a conexão com o Mercado Pago.",
        ) from exc
    await record_audit(
        session,
        tenant_id=account.tenant_id,
        actor=None,
        actor_user_id=account.connected_by,
        actor_role="OWNER",
        action="payment_account.connect",
        resource_type="tenant_payment_account",
        resource_id=account.tenant_id,
        ip_address=client_ip(request),
        details={"provider": "mercadopago", "connection_type": "OAUTH"},
    )
    await session.commit()
    return RedirectResponse(
        url=f"{base}/pagamentos?mercadopago=connected",
        status_code=status.HTTP_302_FOUND,
    )


@router.post(
    "/connect-token",
    response_model=MercadoPagoConnectionResponse,
    summary="Conecta conta Mercado Pago por access token (modo avançado)",
)
async def connect_token_endpoint(
    body: MercadoPagoConnectTokenRequest,
    request: Request,
    principal: Principal = Depends(_require_owner),
    session: AsyncSession = Depends(get_tenant_session),
) -> MercadoPagoConnectionResponse:
    try:
        account = await connect_with_access_token(
            session,
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            access_token=body.access_token,
            webhook_secret=body.webhook_secret,
        )
    except MercadoPagoValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except MercadoPagoAccountConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except MercadoPagoError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Mercado Pago recusou o access token informado.",
        ) from exc
    await session.commit()
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="payment_account.connect",
        resource_type="tenant_payment_account",
        resource_id=principal.tenant_id,
        ip_address=client_ip(request),
        details={"provider": "mercadopago", "connection_type": "MANUAL"},
    )
    await session.commit()
    return _connection_response(account)


@router.delete(
    "/connection",
    response_model=MercadoPagoConnectionResponse,
    summary="Desconecta a conta Mercado Pago da clínica",
)
async def disconnect_endpoint(
    request: Request,
    principal: Principal = Depends(_require_owner),
    session: AsyncSession = Depends(get_tenant_session),
) -> MercadoPagoConnectionResponse:
    account = await disconnect_account(session, principal.tenant_id)
    await session.commit()
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="payment_account.disconnect",
        resource_type="tenant_payment_account",
        resource_id=principal.tenant_id,
        ip_address=client_ip(request),
        details={"provider": "mercadopago"},
    )
    await session.commit()
    return _connection_response(account)


@router.post(
    "/webhook",
    summary="Recebe notificações do Mercado Pago (pagamentos e assinaturas)",
)
async def webhook_endpoint(
    request: Request,
    x_signature: str = Header(default="", alias="x-signature"),
    x_request_id: str = Header(default="", alias="x-request-id"),
    data_id: str = Query(default="", alias="data.id"),
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    try:
        payload: Any = json.loads(await request.body())
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payload inválido",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Payload inválido",
        )
    effective_data_id = data_id or str(
        payload.get("data", {}).get("id", "")
        if isinstance(payload.get("data"), dict)
        else payload.get("resource", "")
    )
    try:
        result = await process_webhook(
            session,
            payload=payload,
            data_id=effective_data_id,
            x_signature=x_signature,
            x_request_id=x_request_id,
        )
        await session.commit()
    except WebhookSignatureError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Assinatura inválida",
        ) from exc
    except MercadoPagoError:
        await session.rollback()
        logger.warning("Webhook Mercado Pago falhou ao consultar a API")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Falha ao consultar o Mercado Pago",
        ) from None
    except Exception:
        await session.rollback()
        logger.exception("Erro ao processar webhook do Mercado Pago")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Erro ao processar webhook",
        ) from None
    return {"status": result}
