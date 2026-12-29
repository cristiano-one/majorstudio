"""Montagem dos dados do painel de gestão de billing do provedor."""

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import cast
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.system_billing import (
    DashboardStatusFilter,
    EffectiveBillingStatus,
    SystemBillingClinicRow,
    SystemBillingDashboardResponse,
    SystemBillingDashboardSummary,
    SystemBillingMonthlyPoint,
    SystemBillingPaymentMethodTotal,
    SystemBillingStatusCount,
    SystemBillingTopClinic,
)
from app.core.config import settings
from app.models import (
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
    TenantPaymentMethod,
)
from app.modules.billing.service import (
    DEFAULT_DUE_DAY,
    DEFAULT_GRACE_DAYS,
    BillingValidationError,
    evaluate_billing_status,
)

_CENT = Decimal("0.01")
_ZERO = Decimal("0.00")
_CONTRACT_ALERT_DAYS = 30
_EFFECTIVE_STATUS_ORDER: tuple[EffectiveBillingStatus, ...] = (
    "ACTIVE",
    "PAST_DUE",
    "BLOCKED",
    "CANCELED",
    "UNCONFIGURED",
)


@dataclass(frozen=True)
class BillingDashboardContext:
    """Dados calculados do dashboard, reaproveitados na exportação."""

    response: SystemBillingDashboardResponse
    period_payments: list[TenantPayment]
    tenant_names: dict[UUID, str]


def _default_today() -> date:
    return datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_CENT)


def _month_start_shift(reference: date, months: int) -> date:
    """Retorna o primeiro dia do mês deslocado por `months`."""
    total = reference.year * 12 + (reference.month - 1) + months
    year, month_index = divmod(total, 12)
    return date(year, month_index + 1, 1)


def resolve_period(
    *,
    date_from: date | None,
    date_to: date | None,
    today: date,
) -> tuple[date, date]:
    """Aplica o padrão de 12 meses corridos e valida o período."""
    period_to = date_to if date_to is not None else today
    period_from = (
        date_from
        if date_from is not None
        else _month_start_shift(period_to, -11)
    )
    if period_from > period_to:
        raise BillingValidationError(
            "Data inicial não pode ser posterior à data final"
        )
    return period_from, period_to


def _month_keys(start: date, end: date) -> list[str]:
    keys: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        keys.append(f"{year:04d}-{month:02d}")
        month += 1
        if month == 13:
            month = 1
            year += 1
    return keys


def _is_configured(billing: TenantBilling | None) -> bool:
    if billing is None:
        return False
    return not (
        (billing.plan_name or "").strip() == ""
        and billing.monthly_price == _ZERO
        and billing.paid_until is None
        and billing.closing_day is None
        and billing.contract_started_on is None
        and billing.contract_ends_on is None
    )


def _effective_status(
    tenant: Tenant,
    billing: TenantBilling | None,
    *,
    configured: bool,
    today: date,
) -> EffectiveBillingStatus:
    if billing is None:
        return "UNCONFIGURED"
    if not configured and billing.status in (
        TenantBillingStatus.ACTIVE,
        TenantBillingStatus.PAST_DUE,
    ):
        return "UNCONFIGURED"
    if billing.status is TenantBillingStatus.CANCELED:
        return "CANCELED"
    if not tenant.is_active:
        return "BLOCKED"
    evaluated = evaluate_billing_status(billing, today=today)
    return evaluated.value


def _contract_ends_soon(
    contract_ends_on: date | None,
    *,
    today: date,
) -> bool:
    if contract_ends_on is None:
        return False
    return today <= contract_ends_on <= today + timedelta(
        days=_CONTRACT_ALERT_DAYS
    )


def _overdue_days(paid_until: date | None, *, today: date) -> int:
    if paid_until is None or paid_until >= today:
        return 0
    return (today - paid_until).days


async def _load_last_payments(
    session: AsyncSession,
) -> dict[UUID, TenantPayment]:
    rows = (
        await session.scalars(
            select(TenantPayment)
            .ext(distinct_on(TenantPayment.tenant_id))
            .order_by(
                TenantPayment.tenant_id,
                TenantPayment.paid_at.desc(),
                TenantPayment.created_at.desc(),
                TenantPayment.id.desc(),
            )
        )
    ).all()
    return {row.tenant_id: row for row in rows}


async def build_billing_dashboard_context(
    session: AsyncSession,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    status_filter: DashboardStatusFilter = "ALL",
    q: str | None = None,
    contract_ends_before: date | None = None,
    today: date | None = None,
) -> BillingDashboardContext:
    """Carrega tenants/billings/pagamentos e monta a resposta do painel."""
    reference_today = today if today is not None else _default_today()
    period_from, period_to = resolve_period(
        date_from=date_from,
        date_to=date_to,
        today=reference_today,
    )

    tenants = list(
        (
            await session.scalars(
                select(Tenant).order_by(Tenant.name, Tenant.id)
            )
        ).all()
    )
    billing_rows = (await session.scalars(select(TenantBilling))).all()
    billing_by_tenant = {row.tenant_id: row for row in billing_rows}

    period_payments = list(
        (
            await session.scalars(
                select(TenantPayment)
                .where(
                    TenantPayment.paid_at >= period_from,
                    TenantPayment.paid_at <= period_to,
                )
                .order_by(
                    TenantPayment.paid_at,
                    TenantPayment.created_at,
                    TenantPayment.id,
                )
            )
        ).all()
    )
    last_payments = await _load_last_payments(session)

    tenant_names = {tenant.id: tenant.name for tenant in tenants}
    tenant_slugs = {tenant.id: tenant.slug for tenant in tenants}

    period_stats: dict[UUID, list[Decimal | int]] = {}
    method_amounts: dict[str, Decimal] = {}
    method_counts: dict[str, int] = {}
    month_keys = _month_keys(period_from, period_to)
    month_amounts: dict[str, Decimal] = {key: _ZERO for key in month_keys}
    month_counts: dict[str, int] = {key: 0 for key in month_keys}
    month_tenants: dict[str, set[UUID]] = {key: set() for key in month_keys}

    for payment in period_payments:
        previous = period_stats.get(payment.tenant_id)
        if previous is None:
            period_stats[payment.tenant_id] = [
                _quantize(payment.amount),
                1,
            ]
        else:
            previous[0] = cast(Decimal, previous[0]) + payment.amount
            previous[1] = cast(int, previous[1]) + 1

        method = payment.method
        method_amounts[method] = method_amounts.get(method, _ZERO) + payment.amount
        method_counts[method] = method_counts.get(method, 0) + 1

        month_key = payment.paid_at.strftime("%Y-%m")
        if month_key in month_amounts:
            month_amounts[month_key] += payment.amount
            month_counts[month_key] += 1
            month_tenants[month_key].add(payment.tenant_id)

    status_counts: dict[EffectiveBillingStatus, int] = {
        status: 0 for status in _EFFECTIVE_STATUS_ORDER
    }
    configured_tenants = 0
    mrr = _ZERO
    overdue_amount = _ZERO
    contracts_ending_soon = 0
    clinic_rows: list[SystemBillingClinicRow] = []

    for tenant in tenants:
        billing = billing_by_tenant.get(tenant.id)
        configured = _is_configured(billing)
        effective_status = _effective_status(
            tenant,
            billing,
            configured=configured,
            today=reference_today,
        )
        status_counts[effective_status] += 1
        if configured:
            configured_tenants += 1

        if billing is not None:
            plan_name = billing.plan_name
            monthly_price = _quantize(billing.monthly_price)
            due_day = billing.due_day
            closing_day = billing.closing_day
            grace_days = billing.grace_days
            paid_until = billing.paid_until
            access_override_until = billing.access_override_until
            contract_started_on = billing.contract_started_on
            contract_ends_on = billing.contract_ends_on
            stored_status = billing.status
            blocked_at = billing.blocked_at
            blocked_reason = billing.blocked_reason
        else:
            plan_name = ""
            monthly_price = _ZERO
            due_day = DEFAULT_DUE_DAY
            closing_day = None
            grace_days = DEFAULT_GRACE_DAYS
            paid_until = None
            access_override_until = None
            contract_started_on = None
            contract_ends_on = None
            stored_status = TenantBillingStatus.ACTIVE
            blocked_at = None
            blocked_reason = None

        if configured and effective_status in ("ACTIVE", "PAST_DUE"):
            mrr += monthly_price
        if configured and effective_status in ("PAST_DUE", "BLOCKED"):
            overdue_amount += monthly_price
        ends_soon = _contract_ends_soon(
            contract_ends_on,
            today=reference_today,
        )
        if configured and effective_status != "CANCELED" and ends_soon:
            contracts_ending_soon += 1

        stats = period_stats.get(tenant.id)
        if stats is None:
            paid_amount_in_period = _ZERO
            payments_count_in_period = 0
        else:
            paid_amount_in_period = _quantize(cast(Decimal, stats[0]))
            payments_count_in_period = cast(int, stats[1])

        last_payment = last_payments.get(tenant.id)
        clinic_rows.append(
            SystemBillingClinicRow(
                tenant_id=tenant.id,
                name=tenant.name,
                slug=tenant.slug,
                is_active=tenant.is_active,
                plan_name=plan_name,
                monthly_price=monthly_price,
                due_day=due_day,
                closing_day=closing_day,
                grace_days=grace_days,
                paid_until=paid_until,
                access_override_until=access_override_until,
                contract_started_on=contract_started_on,
                contract_ends_on=contract_ends_on,
                status=effective_status,
                stored_status=stored_status,
                blocked_at=blocked_at,
                blocked_reason=blocked_reason,
                last_payment_at=(
                    last_payment.paid_at if last_payment is not None else None
                ),
                last_payment_amount=(
                    _quantize(last_payment.amount)
                    if last_payment is not None
                    else None
                ),
                paid_in_period=payments_count_in_period > 0,
                paid_amount_in_period=paid_amount_in_period,
                payments_count_in_period=payments_count_in_period,
                overdue_days=_overdue_days(
                    paid_until,
                    today=reference_today,
                ),
                contract_ends_soon=ends_soon,
            )
        )

    clinic_rows.sort(
        key=lambda row: (
            row.name.casefold(),
            row.name,
            str(row.tenant_id),
        )
    )
    filtered_clinics = clinic_rows
    if status_filter != "ALL":
        filtered_clinics = [
            row for row in filtered_clinics if row.status == status_filter
        ]
    if q is not None and q.strip():
        needle = q.strip().casefold()
        filtered_clinics = [
            row
            for row in filtered_clinics
            if needle in row.name.casefold()
            or needle in row.slug.casefold()
            or needle in row.plan_name.casefold()
        ]
    if contract_ends_before is not None:
        filtered_clinics = [
            row
            for row in filtered_clinics
            if row.contract_ends_on is not None
            and row.contract_ends_on <= contract_ends_before
        ]

    paying_tenants_in_period = len(period_stats)
    payments_count_in_period = len(period_payments)
    total_paid_in_period = _quantize(
        sum(
            (payment.amount for payment in period_payments),
            _ZERO,
        )
    )
    average_ticket_in_period = (
        _quantize(total_paid_in_period / Decimal(paying_tenants_in_period))
        if paying_tenants_in_period > 0
        else _ZERO
    )

    monthly_series = [
        SystemBillingMonthlyPoint(
            month=month_key,
            paid_amount=_quantize(month_amounts[month_key]),
            payments_count=month_counts[month_key],
            paying_tenants=len(month_tenants[month_key]),
        )
        for month_key in month_keys
    ]

    payment_methods = [
        SystemBillingPaymentMethodTotal(
            method=TenantPaymentMethod(method),
            amount=_quantize(method_amounts[method]),
            count=method_counts[method],
        )
        for method in sorted(
            method_counts,
            key=lambda item: (-method_amounts[item], item),
        )
        if method_counts[method] > 0
    ]

    top_clinics = [
        SystemBillingTopClinic(
            tenant_id=tenant_id,
            name=tenant_names.get(tenant_id, ""),
            slug=tenant_slugs.get(tenant_id, ""),
            paid_amount=_quantize(cast(Decimal, stats[0])),
            payments_count=cast(int, stats[1]),
        )
        for tenant_id, stats in sorted(
            period_stats.items(),
            key=lambda item: (
                -cast(Decimal, item[1][0]),
                tenant_names.get(item[0], "").casefold(),
                str(item[0]),
            ),
        )[:5]
    ]

    response = SystemBillingDashboardResponse(
        generated_at=datetime.now(UTC),
        period_from=period_from,
        period_to=period_to,
        today=reference_today,
        summary=SystemBillingDashboardSummary(
            total_tenants=len(tenants),
            configured_tenants=configured_tenants,
            unconfigured_tenants=len(tenants) - configured_tenants,
            active_tenants=status_counts["ACTIVE"],
            past_due_tenants=status_counts["PAST_DUE"],
            blocked_tenants=status_counts["BLOCKED"],
            canceled_tenants=status_counts["CANCELED"],
            paying_tenants_in_period=paying_tenants_in_period,
            payments_count_in_period=payments_count_in_period,
            total_paid_in_period=total_paid_in_period,
            average_ticket_in_period=average_ticket_in_period,
            mrr=_quantize(mrr),
            overdue_amount=_quantize(overdue_amount),
            contracts_ending_soon=contracts_ending_soon,
        ),
        status_distribution=[
            SystemBillingStatusCount(
                status=effective_status,
                count=status_counts[effective_status],
            )
            for effective_status in _EFFECTIVE_STATUS_ORDER
        ],
        monthly_series=monthly_series,
        payment_methods=payment_methods,
        top_clinics=top_clinics,
        clinics=filtered_clinics,
    )
    return BillingDashboardContext(
        response=response,
        period_payments=period_payments,
        tenant_names=tenant_names,
    )


async def build_billing_dashboard(
    session: AsyncSession,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    status_filter: DashboardStatusFilter = "ALL",
    q: str | None = None,
    contract_ends_before: date | None = None,
) -> SystemBillingDashboardResponse:
    """Atalho para obter apenas a resposta HTTP do dashboard."""
    context = await build_billing_dashboard_context(
        session,
        date_from=date_from,
        date_to=date_to,
        status_filter=status_filter,
        q=q,
        contract_ends_before=contract_ends_before,
    )
    return context.response
