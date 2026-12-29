"""Contratos do console master do provedor."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models import (
    BusinessProfile,
    TaxRegime,
    TenantBillingStatus,
    TenantPaymentMethod,
)


class SystemLoginRequest(BaseModel):
    """Senha master do administrador do sistema."""

    password: str = Field(min_length=1, max_length=200)


class SystemLoginResponse(BaseModel):
    """Sessão temporária do console master."""

    token: str
    expires_in: int


class SystemTenantBillingResponse(BaseModel):
    """Situação de billing SaaS de um tenant."""

    model_config = ConfigDict(from_attributes=True)

    plan_name: str
    monthly_price: Decimal
    due_day: int
    closing_day: int | None
    grace_days: int
    paid_until: date | None
    access_override_until: date | None
    contract_started_on: date | None
    contract_ends_on: date | None
    status: TenantBillingStatus
    blocked_at: datetime | None
    blocked_reason: str | None


class SystemTenantResponse(BaseModel):
    """Tenant visível para o administrador do sistema."""

    id: UUID
    name: str
    slug: str
    tax_regime: TaxRegime
    business_profile: BusinessProfile
    is_active: bool
    created_at: datetime
    billing: SystemTenantBillingResponse


class SystemProfileUpdateRequest(BaseModel):
    """Novo perfil de negócio do tenant."""

    business_profile: BusinessProfile


class SystemTenantBillingUpdateRequest(BaseModel):
    """Configuração de mensalidade e carência do tenant."""

    plan_name: str = Field(max_length=120)
    monthly_price: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    due_day: int = Field(ge=1, le=31)
    closing_day: int | None = Field(default=None, ge=1, le=31)
    grace_days: int = Field(ge=0, le=120)
    paid_until: date | None = None
    contract_started_on: date | None = None
    contract_ends_on: date | None = None


class SystemPaymentCreateRequest(BaseModel):
    """Registro manual de pagamento da mensalidade."""

    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    paid_at: date
    paid_until: date
    method: TenantPaymentMethod
    reference: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


class SystemPaymentResponse(BaseModel):
    """Pagamento de mensalidade registrado no console master."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    amount: Decimal
    paid_at: date
    method: TenantPaymentMethod
    reference: str | None
    notes: str | None
    period_start: date | None
    period_end: date | None
    created_at: datetime


class SystemBillingBlockRequest(BaseModel):
    """Motivo do bloqueio manual do tenant."""

    reason: str = Field(min_length=1, max_length=255)


class SystemBillingCancelRequest(BaseModel):
    """Motivo opcional do cancelamento do tenant."""

    reason: str | None = Field(default=None, max_length=255)


class SystemBillingAccessRequest(BaseModel):
    """Liberação manual opcional até uma data (desbloqueio/reativação)."""

    access_override_until: date | None = None
