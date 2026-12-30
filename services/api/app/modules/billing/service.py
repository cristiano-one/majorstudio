"""Regras de cobrança recorrente e controle de acesso dos tenants."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import (
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
    TenantPaymentMethod,
)

DEFAULT_DUE_DAY = 5
DEFAULT_GRACE_DAYS = 5
MAX_MONETARY_VALUE = Decimal("9999999999.99")
_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")


class _UnsetType:
    """Sentinel para distinguir campo omitido de `null` explícito."""

    __slots__ = ()


UNSET = _UnsetType()


class BillingValidationError(Exception):
    """Dados inválidos para configuração ou movimentação de billing."""


def _billing_today() -> date:
    """Data corrente no fuso padrão dos tenants (mesmo critério do worker)."""
    return datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()


def _normalize_money(
    value: Decimal,
    *,
    label: str,
    allow_zero: bool,
) -> Decimal:
    if not isinstance(value, Decimal):
        raise BillingValidationError(f"{label} deve ser um valor decimal")
    if not value.is_finite():
        raise BillingValidationError(f"{label} inválido")
    try:
        normalized = value.quantize(_CENT)
    except InvalidOperation as exc:
        raise BillingValidationError(f"{label} inválido") from exc
    if normalized != value:
        raise BillingValidationError(f"{label} deve ter no máximo 2 casas decimais")
    if normalized > MAX_MONETARY_VALUE:
        raise BillingValidationError(f"{label} excede o limite permitido")
    if allow_zero:
        if normalized < _ZERO:
            raise BillingValidationError(f"{label} não pode ser negativo")
    elif normalized <= _ZERO:
        raise BillingValidationError(f"{label} deve ser maior que zero")
    return normalized


async def get_or_create_tenant_billing(
    session: AsyncSession,
    tenant_id: UUID,
) -> TenantBilling:
    """Retorna o billing do tenant, criando a configuração padrão se ausente."""
    billing = await session.get(TenantBilling, tenant_id)
    if billing is not None:
        return billing
    billing = TenantBilling(
        tenant_id=tenant_id,
        plan_name="",
        monthly_price=_ZERO,
        due_day=DEFAULT_DUE_DAY,
        grace_days=DEFAULT_GRACE_DAYS,
        paid_until=None,
        status=TenantBillingStatus.ACTIVE,
    )
    session.add(billing)
    await session.flush()
    return billing


def evaluate_billing_status(
    billing: TenantBilling,
    *,
    today: date,
) -> TenantBillingStatus:
    """Calcula o status esperado a partir da data paga e da carência."""
    if billing.status not in (
        TenantBillingStatus.ACTIVE,
        TenantBillingStatus.PAST_DUE,
    ):
        return billing.status
    if billing.paid_until is None:
        return billing.status
    if (
        billing.access_override_until is not None
        and today <= billing.access_override_until
    ):
        return TenantBillingStatus.ACTIVE
    if today > billing.paid_until + timedelta(days=billing.grace_days):
        return TenantBillingStatus.BLOCKED
    if today > billing.paid_until:
        return TenantBillingStatus.PAST_DUE
    return TenantBillingStatus.ACTIVE


async def update_tenant_billing(
    session: AsyncSession,
    tenant: Tenant,
    *,
    plan_name: str,
    monthly_price: Decimal,
    due_day: int,
    grace_days: int,
    paid_until: date | None,
    closing_day: int | _UnsetType | None = UNSET,
    contract_started_on: date | _UnsetType | None = UNSET,
    contract_ends_on: date | _UnsetType | None = UNSET,
) -> TenantBilling:
    """Atualiza a configuração de billing e recalcula o status automático."""
    normalized_plan = plan_name.strip()
    if len(normalized_plan) > 120:
        raise BillingValidationError("Nome do plano deve ter no máximo 120 caracteres")
    normalized_price = _normalize_money(
        monthly_price,
        label="Valor mensal",
        allow_zero=True,
    )
    if due_day < 1 or due_day > 31:
        raise BillingValidationError("Dia de vencimento deve estar entre 1 e 31")
    if grace_days < 0 or grace_days > 120:
        raise BillingValidationError("Dias de carência devem estar entre 0 e 120")
    if (
        not isinstance(closing_day, _UnsetType)
        and closing_day is not None
        and (closing_day < 1 or closing_day > 31)
    ):
        raise BillingValidationError("Dia de fechamento deve estar entre 1 e 31")

    billing = await get_or_create_tenant_billing(session, tenant.id)
    effective_start = (
        billing.contract_started_on
        if isinstance(contract_started_on, _UnsetType)
        else contract_started_on
    )
    effective_end = (
        billing.contract_ends_on
        if isinstance(contract_ends_on, _UnsetType)
        else contract_ends_on
    )
    if (
        effective_start is not None
        and effective_end is not None
        and effective_end < effective_start
    ):
        raise BillingValidationError(
            "Data de término do contrato não pode ser anterior à data de início"
        )
    billing.plan_name = normalized_plan
    billing.monthly_price = normalized_price
    billing.due_day = due_day
    billing.grace_days = grace_days
    billing.paid_until = paid_until
    if not isinstance(closing_day, _UnsetType):
        billing.closing_day = closing_day
    if not isinstance(contract_started_on, _UnsetType):
        billing.contract_started_on = contract_started_on
    if not isinstance(contract_ends_on, _UnsetType):
        billing.contract_ends_on = contract_ends_on
    if billing.status in (
        TenantBillingStatus.ACTIVE,
        TenantBillingStatus.PAST_DUE,
    ):
        target_status = evaluate_billing_status(billing, today=_billing_today())
        billing.status = target_status
        if target_status is TenantBillingStatus.BLOCKED:
            billing.blocked_at = datetime.now(UTC)
            billing.blocked_reason = "overdue"
            tenant.is_active = False
        else:
            billing.blocked_at = None
            billing.blocked_reason = None
    await session.flush()
    return billing


async def record_tenant_payment(
    session: AsyncSession,
    tenant: Tenant,
    *,
    amount: Decimal,
    paid_at: date,
    paid_until: date,
    method: TenantPaymentMethod,
    reference: str | None = None,
    notes: str | None = None,
    provider: str | None = None,
    external_id: str | None = None,
) -> tuple[TenantPayment, TenantBilling]:
    """Registra o pagamento da mensalidade e libera o acesso do tenant."""
    normalized_amount = _normalize_money(
        amount,
        label="Valor do pagamento",
        allow_zero=False,
    )
    try:
        normalized_method = TenantPaymentMethod(method)
    except ValueError as exc:
        raise BillingValidationError("Forma de pagamento inválida") from exc
    normalized_reference = reference.strip() if reference is not None else None
    if normalized_reference == "":
        normalized_reference = None
    if normalized_reference is not None and len(normalized_reference) > 255:
        raise BillingValidationError("Referência deve ter no máximo 255 caracteres")
    normalized_notes = notes.strip() if notes is not None else None
    if normalized_notes == "":
        normalized_notes = None
    if normalized_notes is not None and len(normalized_notes) > 1000:
        raise BillingValidationError("Observações devem ter no máximo 1000 caracteres")
    if paid_until < paid_at:
        raise BillingValidationError(
            "Data paga até não pode ser anterior à data do pagamento"
        )
    normalized_provider = provider.strip() if provider else None
    if normalized_provider == "":
        normalized_provider = None
    if normalized_provider is not None and len(normalized_provider) > 30:
        raise BillingValidationError("Provedor deve ter no máximo 30 caracteres")
    normalized_external_id = external_id.strip() if external_id else None
    if normalized_external_id == "":
        normalized_external_id = None
    if normalized_external_id is not None and len(normalized_external_id) > 64:
        raise BillingValidationError("ID externo deve ter no máximo 64 caracteres")
    if normalized_provider and normalized_external_id:
        duplicate = await session.scalar(
            select(TenantPayment.id).where(
                TenantPayment.provider == normalized_provider,
                TenantPayment.external_id == normalized_external_id,
            )
        )
        if duplicate is not None:
            raise BillingValidationError("Pagamento já registrado")

    billing = await get_or_create_tenant_billing(session, tenant.id)
    previous_status = billing.status
    if previous_status is TenantBillingStatus.CANCELED:
        raise BillingValidationError(
            "Contrato cancelado. Reative antes de registrar pagamento."
        )
    previous_paid_until = billing.paid_until
    if previous_paid_until is not None and paid_until < previous_paid_until:
        raise BillingValidationError(
            "Data paga até não pode retroceder o período já pago"
        )
    if previous_paid_until is not None and previous_paid_until < paid_until:
        period_start = previous_paid_until + timedelta(days=1)
    else:
        period_start = paid_until

    payment = TenantPayment(
        tenant_id=tenant.id,
        amount=normalized_amount,
        paid_at=paid_at,
        method=normalized_method.value,
        provider=normalized_provider,
        external_id=normalized_external_id,
        reference=normalized_reference,
        notes=normalized_notes,
        period_start=period_start,
        period_end=paid_until,
    )
    session.add(payment)
    billing.paid_until = paid_until
    billing.access_override_until = None
    billing.blocked_at = None
    billing.blocked_reason = None
    billing.status = TenantBillingStatus.ACTIVE
    target_status = evaluate_billing_status(billing, today=_billing_today())
    billing.status = target_status
    if target_status is TenantBillingStatus.BLOCKED:
        billing.blocked_at = datetime.now(UTC)
        billing.blocked_reason = "overdue"
        tenant.is_active = False
    elif previous_status is TenantBillingStatus.BLOCKED:
        tenant.is_active = True
    await session.flush()
    return payment, billing


async def block_tenant_billing(
    session: AsyncSession,
    tenant: Tenant,
    *,
    reason: str,
    now: datetime | None = None,
) -> TenantBilling:
    """Bloqueia o acesso do tenant por inadimplência ou decisão do provedor."""
    normalized_reason = reason.strip()
    if not normalized_reason:
        raise BillingValidationError("Motivo do bloqueio é obrigatório")
    if len(normalized_reason) > 255:
        raise BillingValidationError("Motivo do bloqueio deve ter no máximo 255 caracteres")
    billing = await get_or_create_tenant_billing(session, tenant.id)
    billing.status = TenantBillingStatus.BLOCKED
    billing.blocked_at = now or datetime.now(UTC)
    billing.blocked_reason = normalized_reason
    billing.access_override_until = None
    tenant.is_active = False
    await session.flush()
    return billing


async def unblock_tenant_billing(
    session: AsyncSession,
    tenant: Tenant,
    *,
    override_until: date | None = None,
) -> TenantBilling:
    """Desbloqueia manualmente o tenant, mantendo a data paga existente."""
    billing = await get_or_create_tenant_billing(session, tenant.id)
    if billing.status is TenantBillingStatus.CANCELED:
        raise BillingValidationError(
            "Contrato cancelado. Use a reativação para restabelecer o acesso."
        )
    if override_until is not None and override_until < _billing_today():
        raise BillingValidationError(
            "Data de liberação manual não pode estar no passado"
        )
    billing.status = TenantBillingStatus.ACTIVE
    billing.blocked_at = None
    billing.blocked_reason = None
    billing.access_override_until = override_until
    tenant.is_active = True
    await session.flush()
    return billing


async def cancel_tenant_billing(
    session: AsyncSession,
    tenant: Tenant,
    *,
    reason: str | None = None,
    now: datetime | None = None,
) -> TenantBilling:
    """Cancela o contrato de billing e desativa o tenant."""
    normalized_reason: str | None = None
    if reason is not None:
        stripped = reason.strip()
        if len(stripped) > 255:
            raise BillingValidationError(
                "Motivo do cancelamento deve ter no máximo 255 caracteres"
            )
        normalized_reason = stripped or None
    billing = await get_or_create_tenant_billing(session, tenant.id)
    billing.status = TenantBillingStatus.CANCELED
    billing.blocked_at = now or datetime.now(UTC)
    billing.blocked_reason = normalized_reason
    billing.access_override_until = None
    tenant.is_active = False
    await session.flush()
    return billing


async def reactivate_tenant_billing(
    session: AsyncSession,
    tenant: Tenant,
    *,
    override_until: date | None = None,
) -> TenantBilling:
    """Reativa um tenant cancelado ou bloqueado manualmente."""
    if override_until is not None and override_until < _billing_today():
        raise BillingValidationError(
            "Data de liberação manual não pode estar no passado"
        )
    billing = await get_or_create_tenant_billing(session, tenant.id)
    billing.status = TenantBillingStatus.ACTIVE
    billing.blocked_at = None
    billing.blocked_reason = None
    billing.access_override_until = override_until
    tenant.is_active = True
    await session.flush()
    return billing


async def list_tenant_payments(
    session: AsyncSession,
    tenant_id: UUID,
) -> list[TenantPayment]:
    """Lista o histórico de pagamentos do tenant do mais recente ao mais antigo."""
    result = await session.scalars(
        select(TenantPayment)
        .where(TenantPayment.tenant_id == tenant_id)
        .order_by(
            TenantPayment.paid_at.desc(),
            TenantPayment.created_at.desc(),
        )
    )
    return list(result.all())
