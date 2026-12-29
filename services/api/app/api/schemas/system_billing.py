"""Contratos do dashboard de gestão de billing do provedor."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.models import TenantBillingStatus, TenantPaymentMethod

DashboardStatusFilter = Literal[
    "ALL",
    "ACTIVE",
    "PAST_DUE",
    "BLOCKED",
    "CANCELED",
    "UNCONFIGURED",
]
EffectiveBillingStatus = Literal[
    "ACTIVE",
    "PAST_DUE",
    "BLOCKED",
    "CANCELED",
    "UNCONFIGURED",
]


class SystemBillingDashboardSummary(BaseModel):
    """KPIs globais do período selecionado."""

    total_tenants: int
    configured_tenants: int
    unconfigured_tenants: int
    active_tenants: int
    past_due_tenants: int
    blocked_tenants: int
    canceled_tenants: int
    paying_tenants_in_period: int
    payments_count_in_period: int
    total_paid_in_period: Decimal
    average_ticket_in_period: Decimal
    mrr: Decimal
    overdue_amount: Decimal
    contracts_ending_soon: int


class SystemBillingStatusCount(BaseModel):
    """Contagem de clínicas por status efetivo."""

    status: EffectiveBillingStatus
    count: int


class SystemBillingMonthlyPoint(BaseModel):
    """Série mensal de pagamentos do período."""

    month: str
    paid_amount: Decimal
    payments_count: int
    paying_tenants: int


class SystemBillingPaymentMethodTotal(BaseModel):
    """Totais de pagamentos agrupados por forma."""

    method: TenantPaymentMethod
    amount: Decimal
    count: int


class SystemBillingTopClinic(BaseModel):
    """Clínica com maior valor pago no período."""

    tenant_id: UUID
    name: str
    slug: str
    paid_amount: Decimal
    payments_count: int


class SystemBillingClinicRow(BaseModel):
    """Linha detalhada de uma clínica no dashboard."""

    tenant_id: UUID
    name: str
    slug: str
    is_active: bool
    plan_name: str
    monthly_price: Decimal
    due_day: int
    closing_day: int | None
    grace_days: int
    paid_until: date | None
    access_override_until: date | None
    contract_started_on: date | None
    contract_ends_on: date | None
    status: EffectiveBillingStatus
    stored_status: TenantBillingStatus
    blocked_at: datetime | None
    blocked_reason: str | None
    last_payment_at: date | None
    last_payment_amount: Decimal | None
    paid_in_period: bool
    paid_amount_in_period: Decimal
    payments_count_in_period: int
    overdue_days: int
    contract_ends_soon: bool


class SystemBillingDashboardResponse(BaseModel):
    """Resposta consolidada do painel de gestão do provedor."""

    generated_at: datetime
    period_from: date
    period_to: date
    today: date
    summary: SystemBillingDashboardSummary
    status_distribution: list[SystemBillingStatusCount]
    monthly_series: list[SystemBillingMonthlyPoint]
    payment_methods: list[SystemBillingPaymentMethodTotal]
    top_clinics: list[SystemBillingTopClinic]
    clinics: list[SystemBillingClinicRow]
