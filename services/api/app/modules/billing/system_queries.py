"""Consultas cross-tenant do console master/workers via funções restritas.

O runtime conecta apenas com ``major_app`` (NOBYPASSRLS). As leituras globais
do console master e dos workers passam pelas funções SQL ``SECURITY DEFINER``
criadas na migration 0057, cujo owner é a role ``major_system`` (NOLOGIN, sem
senha, com BYPASSRLS) e cujo EXECUTE é concedido somente a ``major_app``.

As funções retornam apenas colunas de tenants/billing/pagamentos (sem tokens,
senhas ou PII clínica). Para operar em um tenant específico, use
``get_system_tenant`` (aplica RLS do próprio tenant) e mantenha as escritas
tenant-scoped com ``set_tenant_context`` na sessão da aplicação.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.rls import set_tenant_context
from app.models import (
    BusinessProfile,
    TaxRegime,
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
    TenantPaymentMethod,
)

_LIST_TENANTS_SQL = text(
    """
    SELECT
        id,
        name,
        slug,
        tax_regime,
        business_profile,
        is_active,
        created_at
    FROM public.system_list_tenants()
    """
)

_LIST_BILLINGS_SQL = text(
    """
    SELECT
        tenant_id,
        plan_name,
        monthly_price,
        due_day,
        grace_days,
        paid_until,
        closing_day,
        access_override_until,
        contract_started_on,
        contract_ends_on,
        status,
        blocked_at,
        blocked_reason,
        created_at,
        updated_at
    FROM public.system_list_tenant_billing()
    """
)

_LIST_PAYMENTS_SQL = text(
    """
    SELECT
        id,
        tenant_id,
        amount,
        paid_at,
        method,
        reference,
        notes,
        period_start,
        period_end,
        created_at
    FROM public.system_list_tenant_payments()
    """
)

_ACTIVE_WORKER_TENANTS_SQL = text(
    """
    SELECT id, slug
    FROM public.system_active_tenants_for_workers()
    """
)

_BILLING_DUE_TENANT_IDS_SQL = text(
    """
    SELECT tenant_id
    FROM public.system_billing_due_tenant_ids()
    """
)


@dataclass(frozen=True)
class WorkerTenant:
    """Identificação mínima de um tenant ativo para os workers."""

    id: UUID
    slug: str


def _uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    return UUID(str(value))


def _decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


def _int(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return int(str(value))


def _bool(value: object) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "t", "yes"}


def _datetime(value: object) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value))


def _optional_datetime(value: object) -> datetime | None:
    if value is None:
        return None
    return _datetime(value)


def _date(value: object) -> date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value))


def _optional_date(value: object) -> date | None:
    if value is None:
        return None
    return _date(value)


def _optional_str(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    return _int(value)


async def list_system_tenants(session: AsyncSession) -> list[Tenant]:
    """Lista todos os tenants para o console master (via função restrita)."""
    result = await session.execute(_LIST_TENANTS_SQL)
    rows = result.mappings().all()
    return [
        Tenant(
            id=_uuid(row["id"]),
            name=str(row["name"]),
            slug=str(row["slug"]),
            tax_regime=TaxRegime(str(row["tax_regime"])),
            business_profile=BusinessProfile(str(row["business_profile"])),
            is_active=_bool(row["is_active"]),
            created_at=_datetime(row["created_at"]),
        )
        for row in rows
    ]


async def list_system_billings(session: AsyncSession) -> list[TenantBilling]:
    """Lista todos os billings para o console/dashboard (função restrita)."""
    result = await session.execute(_LIST_BILLINGS_SQL)
    rows = result.mappings().all()
    return [
        TenantBilling(
            tenant_id=_uuid(row["tenant_id"]),
            plan_name=str(row["plan_name"]),
            monthly_price=_decimal(row["monthly_price"]),
            due_day=_int(row["due_day"]),
            grace_days=_int(row["grace_days"]),
            paid_until=_optional_date(row["paid_until"]),
            closing_day=_optional_int(row["closing_day"]),
            access_override_until=_optional_date(row["access_override_until"]),
            contract_started_on=_optional_date(row["contract_started_on"]),
            contract_ends_on=_optional_date(row["contract_ends_on"]),
            status=TenantBillingStatus(str(row["status"])),
            blocked_at=_optional_datetime(row["blocked_at"]),
            blocked_reason=_optional_str(row["blocked_reason"]),
            created_at=_datetime(row["created_at"]),
            updated_at=_datetime(row["updated_at"]),
        )
        for row in rows
    ]


async def list_system_payments(session: AsyncSession) -> list[TenantPayment]:
    """Lista todos os pagamentos de mensalidade (via função restrita)."""
    result = await session.execute(_LIST_PAYMENTS_SQL)
    rows = result.mappings().all()
    return [
        TenantPayment(
            id=_uuid(row["id"]),
            tenant_id=_uuid(row["tenant_id"]),
            amount=_decimal(row["amount"]),
            paid_at=_date(row["paid_at"]),
            method=TenantPaymentMethod(str(row["method"])),
            reference=_optional_str(row["reference"]),
            notes=_optional_str(row["notes"]),
            period_start=_optional_date(row["period_start"]),
            period_end=_optional_date(row["period_end"]),
            created_at=_datetime(row["created_at"]),
        )
        for row in rows
    ]


async def get_system_tenant(
    session: AsyncSession,
    tenant_id: UUID,
) -> Tenant | None:
    """Busca um tenant sob a RLS do próprio tenant (major_app, sem bypass)."""
    await set_tenant_context(session, tenant_id)
    return await session.get(Tenant, tenant_id)


async def list_active_worker_tenants(
    session: AsyncSession,
) -> list[WorkerTenant]:
    """Tenants ativos com billing ausente/ACTIVE/PAST_DUE, ordenados por slug."""
    result = await session.execute(_ACTIVE_WORKER_TENANTS_SQL)
    return [
        WorkerTenant(id=_uuid(row["id"]), slug=str(row["slug"]))
        for row in result.mappings()
    ]


async def list_billing_due_tenant_ids(session: AsyncSession) -> list[UUID]:
    """Tenants com billing pago até definido e status ACTIVE/PAST_DUE."""
    result = await session.execute(_BILLING_DUE_TENANT_IDS_SQL)
    return [_uuid(row["tenant_id"]) for row in result.mappings()]
