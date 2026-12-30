"""Cobrança da mensalidade SaaS pelo Mercado Pago (console do provedor)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.system import require_system_admin
from app.api.schemas.mercadopago import (
    SystemMercadoPagoChargeResponse,
    SystemMercadoPagoPixRequest,
    SystemMercadoPagoPreapprovalRequest,
    SystemMercadoPagoPreapprovalResponse,
    SystemMercadoPagoStatusResponse,
)
from app.core.audit import client_ip, record_audit
from app.core.config import settings
from app.core.system_step_up import StepUpClaims, require_system_step_up
from app.db.rls import set_tenant_context
from app.db.session import get_system_session
from app.integrations.mercadopago import MercadoPagoError
from app.models import PlatformPaymentCharge, Tenant, TenantBilling
from app.modules.billing.service import BillingValidationError
from app.modules.billing.system_queries import get_system_tenant
from app.modules.payments.mercadopago_service import (
    MercadoPagoNotConfiguredError,
    MercadoPagoValidationError,
    create_platform_pix_charge,
    create_platform_preapproval,
    oauth_configured,
    platform_configured,
    webhook_secret_configured,
    webhook_url,
)
from app.modules.payments.service import qr_code_data_uri
from app.modules.payments.webhook import sync_platform_charge

router = APIRouter(prefix="/system/billing", tags=["system-billing"])

_STEP_UP_TENANT_PAYMENT = require_system_step_up("tenant.payment")


def _charge_response(
    charge: PlatformPaymentCharge,
) -> SystemMercadoPagoChargeResponse:
    return SystemMercadoPagoChargeResponse(
        id=charge.id,
        tenant_id=charge.tenant_id,
        amount=charge.amount,
        status=charge.status,
        pix_copy_paste=charge.pix_payload or "",
        qr_code_data_uri=(
            qr_code_data_uri(charge.pix_payload) if charge.pix_payload else ""
        ),
        expires_at=charge.expires_at,
        paid_at=charge.paid_at,
        created_at=charge.created_at,
    )


async def _get_tenant_or_404(
    session: AsyncSession,
    tenant_id: UUID,
) -> Tenant:
    tenant = await get_system_tenant(session, tenant_id)
    if tenant is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Empresa não encontrada",
        )
    return tenant


@router.get(
    "/mercadopago/status",
    response_model=SystemMercadoPagoStatusResponse,
    summary="Estado da integração Mercado Pago do provedor",
)
async def mercadopago_status(
    _token: str = Depends(require_system_admin),
) -> SystemMercadoPagoStatusResponse:
    return SystemMercadoPagoStatusResponse(
        configured=platform_configured() and webhook_secret_configured(),
        oauth_configured=oauth_configured(),
        pix_enabled=platform_configured(),
        preapproval_enabled=platform_configured() and webhook_secret_configured(),
        webhook_url=webhook_url(),
    )


@router.post(
    "/tenants/{tenant_id}/mercadopago/pix",
    response_model=SystemMercadoPagoChargeResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Gera cobrança Pix avulsa da mensalidade no Mercado Pago",
)
async def create_tenant_mercadopago_pix(
    tenant_id: UUID,
    body: SystemMercadoPagoPixRequest,
    request: Request,
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_PAYMENT),
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> SystemMercadoPagoChargeResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    billing = await session.get(TenantBilling, tenant_id)
    amount = body.amount if body.amount is not None else (
        billing.monthly_price if billing is not None else None
    )
    if amount is None or amount <= 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Defina a mensalidade da clínica ou informe um valor.",
        )
    plan_label = billing.plan_name if billing and billing.plan_name else "Mensalidade"
    description = (
        body.description
        or f"{plan_label} - {tenant.name} - Major Studio"
    )
    try:
        charge, _qr = await create_platform_pix_charge(
            session,
            tenant=tenant,
            amount=amount,
            description=description,
            created_by=None,
            expires_minutes=30,
        )
    except MercadoPagoNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except MercadoPagoValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except MercadoPagoError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Mercado Pago recusou a geração do Pix.",
        ) from exc
    await session.commit()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action="system.billing.mercadopago_pix",
        resource_type="platform_payment_charge",
        resource_id=charge.id,
        ip_address=client_ip(request),
        details={
            "source": "system_admin",
            "provider": "mercadopago",
            "amount": str(charge.amount),
        },
    )
    await session.commit()
    return _charge_response(charge)


@router.get(
    "/tenants/{tenant_id}/mercadopago/charges/{charge_id}",
    response_model=SystemMercadoPagoChargeResponse,
    summary="Consulta/reconcilia uma cobrança Pix SaaS",
)
async def get_tenant_mercadopago_charge(
    tenant_id: UUID,
    charge_id: UUID,
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> SystemMercadoPagoChargeResponse:
    await _get_tenant_or_404(session, tenant_id)
    charge = await session.scalar(
        select(PlatformPaymentCharge).where(
            PlatformPaymentCharge.tenant_id == tenant_id,
            PlatformPaymentCharge.id == charge_id,
        )
    )
    if charge is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Cobrança não encontrada",
        )
    await sync_platform_charge(session, charge)
    await session.commit()
    await set_tenant_context(session, tenant_id)
    refreshed = await session.get(PlatformPaymentCharge, charge_id)
    return _charge_response(refreshed or charge)


@router.post(
    "/tenants/{tenant_id}/mercadopago/preapproval",
    response_model=SystemMercadoPagoPreapprovalResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cria assinatura recorrente da mensalidade no Mercado Pago",
)
async def create_tenant_mercadopago_preapproval(
    tenant_id: UUID,
    body: SystemMercadoPagoPreapprovalRequest,
    request: Request,
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_PAYMENT),
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> SystemMercadoPagoPreapprovalResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    billing = await session.get(TenantBilling, tenant_id)
    if billing is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Configure a mensalidade da clínica antes de cobrar.",
        )
    try:
        record = await create_platform_preapproval(
            session,
            tenant=tenant,
            billing=billing,
            payer_email=str(body.payer_email),
            back_url=f"{settings.web_base_url.rstrip('/')}/sistema?mercadopago=preapproval",
            created_by=None,
            amount=body.amount,
        )
    except MercadoPagoNotConfiguredError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except (MercadoPagoValidationError, BillingValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except MercadoPagoError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Mercado Pago recusou a criação da assinatura.",
        ) from exc
    await session.commit()
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action="system.billing.mercadopago_preapproval",
        resource_type="payment_preapproval",
        resource_id=record.id,
        ip_address=client_ip(request),
        details={
            "source": "system_admin",
            "provider": "mercadopago",
            "amount": str(record.amount),
        },
    )
    await session.commit()
    return SystemMercadoPagoPreapprovalResponse(
        id=record.id,
        status=record.status,
        checkout_url=record.checkout_url,
        amount=record.amount,
        payer_email=record.payer_email,
        created_at=record.created_at,
    )
