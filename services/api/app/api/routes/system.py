"""Console master do provedor: perfis de negócio e billing dos tenants."""

import hashlib
import hmac
import secrets
from collections.abc import Awaitable
from decimal import Decimal
from typing import cast
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.system import (
    SystemBillingAccessRequest,
    SystemBillingBlockRequest,
    SystemBillingCancelRequest,
    SystemLoginRequest,
    SystemLoginResponse,
    SystemPaymentCreateRequest,
    SystemPaymentResponse,
    SystemProfileUpdateRequest,
    SystemTenantBillingResponse,
    SystemTenantBillingUpdateRequest,
    SystemTenantResponse,
)
from app.core.audit import client_ip, record_audit
from app.core.config import settings
from app.core.redis import get_redis
from app.core.system_step_up import StepUpClaims, require_system_step_up
from app.db.rls import set_tenant_context
from app.db.session import get_system_session
from app.models import (
    Tenant,
    TenantBilling,
    TenantBillingStatus,
)
from app.modules.billing.service import (
    DEFAULT_DUE_DAY,
    DEFAULT_GRACE_DAYS,
    UNSET,
    BillingValidationError,
    block_tenant_billing,
    cancel_tenant_billing,
    list_tenant_payments,
    reactivate_tenant_billing,
    record_tenant_payment,
    unblock_tenant_billing,
    update_tenant_billing,
)
from app.modules.billing.system_queries import (
    get_system_tenant,
    list_system_billings,
    list_system_tenants,
)

router = APIRouter(prefix="/system", tags=["system"])

SESSION_TTL_SECONDS = 30 * 60
MAX_ATTEMPTS = 10
ATTEMPT_WINDOW_SECONDS = 15 * 60
_GLOBAL_ATTEMPTS_KEY = "system:admin:attempts:global"

_STEP_UP_TENANT_PROFILE = require_system_step_up("tenant.profile")
_STEP_UP_TENANT_BILLING = require_system_step_up("tenant.billing")
_STEP_UP_TENANT_PAYMENT = require_system_step_up("tenant.payment")
_STEP_UP_TENANT_BLOCK = require_system_step_up("tenant.block")
_STEP_UP_TENANT_UNBLOCK = require_system_step_up("tenant.unblock")
_STEP_UP_TENANT_CANCEL = require_system_step_up("tenant.cancel")
_STEP_UP_TENANT_REACTIVATE = require_system_step_up("tenant.reactivate")

# Reserva atômica das tentativas (IP + global) antes de comparar a senha.
_ATTEMPTS_SCRIPT = """
local ip_current = redis.call('INCR', KEYS[1])
if ip_current == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
local ip_ttl = redis.call('TTL', KEYS[1])
if ip_ttl < 0 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
    ip_ttl = tonumber(ARGV[1])
end
local global_current = redis.call('INCR', KEYS[2])
if global_current == 1 then
    redis.call('EXPIRE', KEYS[2], ARGV[1])
end
local global_ttl = redis.call('TTL', KEYS[2])
if global_ttl < 0 then
    redis.call('EXPIRE', KEYS[2], ARGV[1])
    global_ttl = tonumber(ARGV[1])
end
return {ip_current, ip_ttl, global_current, global_ttl}
"""


def _session_key(token: str) -> str:
    return f"system:admin:session:{token}"


def _attempts_key(ip: str) -> str:
    return f"system:admin:attempts:{ip}"


def _too_many_master_attempts(retry_after: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail="Muitas tentativas. Tente novamente mais tarde.",
        headers={"Retry-After": str(max(1, retry_after))},
    )


def _session_generation(password: str) -> str:
    """Impressão vinculada à senha master atual (invalida sessões antigas)."""
    return hmac.new(
        password.encode("utf-8"),
        b"major-system-admin-session-v1",
        hashlib.sha256,
    ).hexdigest()


async def require_system_admin(
    token: str = Header(default="", alias="X-System-Token"),
    redis: Redis = Depends(get_redis),
) -> str:
    """Valida a sessão master emitida pelo console do provedor."""
    password = settings.system_admin_password
    if not token or not password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão do sistema inválida ou expirada",
        )
    stored = await redis.get(_session_key(token))
    if stored is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão do sistema inválida ou expirada",
        )
    stored_value = stored.decode("utf-8") if isinstance(stored, bytes) else str(stored)
    if not hmac.compare_digest(stored_value, _session_generation(password)):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão do sistema inválida ou expirada",
        )
    return token


def _default_billing_response() -> SystemTenantBillingResponse:
    return SystemTenantBillingResponse(
        plan_name="",
        monthly_price=Decimal("0.00"),
        due_day=DEFAULT_DUE_DAY,
        closing_day=None,
        grace_days=DEFAULT_GRACE_DAYS,
        paid_until=None,
        access_override_until=None,
        contract_started_on=None,
        contract_ends_on=None,
        status=TenantBillingStatus.ACTIVE,
        blocked_at=None,
        blocked_reason=None,
    )


def _tenant_response(
    tenant: Tenant,
    billing: TenantBilling | None = None,
) -> SystemTenantResponse:
    billing_response = (
        SystemTenantBillingResponse.model_validate(billing)
        if billing is not None
        else _default_billing_response()
    )
    return SystemTenantResponse(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        tax_regime=tenant.tax_regime,
        business_profile=tenant.business_profile,
        is_active=tenant.is_active,
        created_at=tenant.created_at,
        billing=billing_response,
    )


def _billing_error(exc: BillingValidationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=str(exc),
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


async def _audit_billing_action(
    session: AsyncSession,
    request: Request,
    tenant_id: UUID,
    *,
    action: str,
    resource_type: str,
    resource_id: UUID | str,
    details: dict[str, object],
) -> None:
    await set_tenant_context(session, tenant_id)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        ip_address=client_ip(request),
        details={"source": "system_admin", **details},
    )


@router.post(
    "/login",
    response_model=SystemLoginResponse,
    summary="Autentica o administrador do sistema com a senha master",
)
async def system_login(
    body: SystemLoginRequest,
    request: Request,
    redis: Redis = Depends(get_redis),
) -> SystemLoginResponse:
    if not settings.system_admin_password:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Senha master do sistema não configurada",
        )
    ip = client_ip(request) or "unknown"
    attempts_key = _attempts_key(ip)
    raw = await cast(
        Awaitable[object],
        redis.eval(
            _ATTEMPTS_SCRIPT,
            2,
            attempts_key,
            _GLOBAL_ATTEMPTS_KEY,
            str(ATTEMPT_WINDOW_SECONDS),
        ),
    )
    values = list(raw) if isinstance(raw, (list, tuple)) else []
    ip_attempts = int(cast(int | str, values[0])) if len(values) > 0 else 1
    ip_ttl = int(cast(int | str, values[1])) if len(values) > 1 else ATTEMPT_WINDOW_SECONDS
    global_attempts = int(cast(int | str, values[2])) if len(values) > 2 else 1
    global_ttl = (
        int(cast(int | str, values[3]))
        if len(values) > 3
        else ATTEMPT_WINDOW_SECONDS
    )
    if ip_attempts > MAX_ATTEMPTS or global_attempts > MAX_ATTEMPTS:
        raise _too_many_master_attempts(
            max(ip_ttl, global_ttl, ATTEMPT_WINDOW_SECONDS)
        )
    if not hmac.compare_digest(
        body.password,
        settings.system_admin_password,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Senha master inválida",
        )
    await redis.delete(attempts_key, _GLOBAL_ATTEMPTS_KEY)
    token = secrets.token_urlsafe(40)
    await redis.set(
        _session_key(token),
        _session_generation(settings.system_admin_password),
        ex=SESSION_TTL_SECONDS,
    )
    return SystemLoginResponse(token=token, expires_in=SESSION_TTL_SECONDS)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Encerra a sessão master",
)
async def system_logout(
    token: str = Depends(require_system_admin),
    redis: Redis = Depends(get_redis),
) -> None:
    await redis.delete(_session_key(token))


@router.get(
    "/tenants",
    response_model=list[SystemTenantResponse],
    summary="Lista todas as empresas da plataforma",
)
async def list_system_tenants_endpoint(
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> list[SystemTenantResponse]:
    tenants = await list_system_tenants(session)
    billing_rows = await list_system_billings(session)
    billing_by_tenant = {row.tenant_id: row for row in billing_rows}
    return [
        _tenant_response(tenant, billing_by_tenant.get(tenant.id))
        for tenant in tenants
    ]


@router.patch(
    "/tenants/{tenant_id}/profile",
    response_model=SystemTenantResponse,
    summary="Define o perfil de negócio de uma empresa",
)
async def update_tenant_profile(
    tenant_id: UUID,
    body: SystemProfileUpdateRequest,
    request: Request,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_PROFILE),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    billing = await session.get(TenantBilling, tenant.id)
    previous = tenant.business_profile.value
    tenant.business_profile = body.business_profile
    await session.commit()
    await set_tenant_context(session, tenant.id)
    await record_audit(
        session,
        tenant_id=tenant.id,
        actor=None,
        action="system.tenant.profile",
        resource_type="tenant",
        resource_id=tenant.id,
        ip_address=client_ip(request),
        details={
            "from": previous,
            "to": body.business_profile.value,
            "source": "system_admin",
        },
    )
    return _tenant_response(tenant, billing)


@router.patch(
    "/tenants/{tenant_id}/billing",
    response_model=SystemTenantResponse,
    summary="Atualiza plano, mensalidade e carência de uma empresa",
)
async def update_tenant_billing_endpoint(
    tenant_id: UUID,
    body: SystemTenantBillingUpdateRequest,
    request: Request,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_BILLING),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        fields_set = body.model_fields_set
        billing = await update_tenant_billing(
            session,
            tenant,
            plan_name=body.plan_name,
            monthly_price=body.monthly_price,
            due_day=body.due_day,
            grace_days=body.grace_days,
            paid_until=body.paid_until,
            closing_day=(
                body.closing_day if "closing_day" in fields_set else UNSET
            ),
            contract_started_on=(
                body.contract_started_on
                if "contract_started_on" in fields_set
                else UNSET
            ),
            contract_ends_on=(
                body.contract_ends_on if "contract_ends_on" in fields_set else UNSET
            ),
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.update",
        resource_type="tenant_billing",
        resource_id=tenant.id,
        details={
            "plan_name": billing.plan_name,
            "monthly_price": str(billing.monthly_price),
            "due_day": billing.due_day,
            "closing_day": billing.closing_day,
            "grace_days": billing.grace_days,
            "paid_until": (
                billing.paid_until.isoformat()
                if billing.paid_until is not None
                else None
            ),
            "contract_started_on": (
                billing.contract_started_on.isoformat()
                if billing.contract_started_on is not None
                else None
            ),
            "contract_ends_on": (
                billing.contract_ends_on.isoformat()
                if billing.contract_ends_on is not None
                else None
            ),
            "status": billing.status.value,
        },
    )
    return _tenant_response(tenant, billing)


@router.post(
    "/tenants/{tenant_id}/billing/payments",
    response_model=SystemPaymentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Registra um pagamento de mensalidade de uma empresa",
)
async def record_tenant_payment_endpoint(
    tenant_id: UUID,
    body: SystemPaymentCreateRequest,
    request: Request,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_PAYMENT),
    session: AsyncSession = Depends(get_system_session),
) -> SystemPaymentResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        payment, billing = await record_tenant_payment(
            session,
            tenant,
            amount=body.amount,
            paid_at=body.paid_at,
            paid_until=body.paid_until,
            method=body.method,
            reference=body.reference,
            notes=body.notes,
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.payment_recorded",
        resource_type="tenant_payment",
        resource_id=payment.id,
        details={
            "amount": str(payment.amount),
            "paid_at": payment.paid_at.isoformat(),
            "paid_until": (
                billing.paid_until.isoformat()
                if billing.paid_until is not None
                else None
            ),
            "method": payment.method,
            "period_start": (
                payment.period_start.isoformat()
                if payment.period_start is not None
                else None
            ),
            "period_end": (
                payment.period_end.isoformat()
                if payment.period_end is not None
                else None
            ),
        },
    )
    return SystemPaymentResponse.model_validate(payment)


@router.get(
    "/tenants/{tenant_id}/billing/payments",
    response_model=list[SystemPaymentResponse],
    summary="Lista os pagamentos de mensalidade de uma empresa",
)
async def list_tenant_payments_endpoint(
    tenant_id: UUID,
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> list[SystemPaymentResponse]:
    await _get_tenant_or_404(session, tenant_id)
    payments = await list_tenant_payments(session, tenant_id)
    return [SystemPaymentResponse.model_validate(payment) for payment in payments]


@router.post(
    "/tenants/{tenant_id}/billing/block",
    response_model=SystemTenantResponse,
    summary="Bloqueia manualmente o acesso de uma empresa",
)
async def block_tenant_billing_endpoint(
    tenant_id: UUID,
    body: SystemBillingBlockRequest,
    request: Request,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_BLOCK),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        billing = await block_tenant_billing(
            session,
            tenant,
            reason=body.reason,
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.blocked",
        resource_type="tenant_billing",
        resource_id=tenant.id,
        details={
            "reason": billing.blocked_reason,
            "status": billing.status.value,
        },
    )
    return _tenant_response(tenant, billing)


@router.post(
    "/tenants/{tenant_id}/billing/unblock",
    response_model=SystemTenantResponse,
    summary="Desbloqueia manualmente o acesso de uma empresa",
)
async def unblock_tenant_billing_endpoint(
    tenant_id: UUID,
    request: Request,
    body: SystemBillingAccessRequest | None = None,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_UNBLOCK),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        billing = await unblock_tenant_billing(
            session,
            tenant,
            override_until=(
                body.access_override_until if body is not None else None
            ),
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.unblocked",
        resource_type="tenant_billing",
        resource_id=tenant.id,
        details={
            "status": billing.status.value,
            "access_override_until": (
                billing.access_override_until.isoformat()
                if billing.access_override_until is not None
                else None
            ),
        },
    )
    return _tenant_response(tenant, billing)


@router.post(
    "/tenants/{tenant_id}/billing/cancel",
    response_model=SystemTenantResponse,
    summary="Cancela o contrato de uma empresa",
)
async def cancel_tenant_billing_endpoint(
    tenant_id: UUID,
    request: Request,
    body: SystemBillingCancelRequest | None = None,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_CANCEL),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        billing = await cancel_tenant_billing(
            session,
            tenant,
            reason=body.reason if body is not None else None,
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.canceled",
        resource_type="tenant_billing",
        resource_id=tenant.id,
        details={
            "reason": billing.blocked_reason,
            "status": billing.status.value,
        },
    )
    return _tenant_response(tenant, billing)


@router.post(
    "/tenants/{tenant_id}/billing/reactivate",
    response_model=SystemTenantResponse,
    summary="Reativa uma empresa cancelada ou bloqueada",
)
async def reactivate_tenant_billing_endpoint(
    tenant_id: UUID,
    request: Request,
    body: SystemBillingAccessRequest | None = None,
    _token: str = Depends(require_system_admin),
    _step_up: StepUpClaims = Depends(_STEP_UP_TENANT_REACTIVATE),
    session: AsyncSession = Depends(get_system_session),
) -> SystemTenantResponse:
    tenant = await _get_tenant_or_404(session, tenant_id)
    try:
        billing = await reactivate_tenant_billing(
            session,
            tenant,
            override_until=(
                body.access_override_until if body is not None else None
            ),
        )
    except BillingValidationError as exc:
        await session.rollback()
        raise _billing_error(exc) from exc
    await session.commit()
    await _audit_billing_action(
        session,
        request,
        tenant.id,
        action="system.billing.reactivated",
        resource_type="tenant_billing",
        resource_id=tenant.id,
        details={
            "status": billing.status.value,
            "access_override_until": (
                billing.access_override_until.isoformat()
                if billing.access_override_until is not None
                else None
            ),
        },
    )
    return _tenant_response(tenant, billing)
