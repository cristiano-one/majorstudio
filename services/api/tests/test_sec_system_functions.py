"""Testes unitários das consultas SECURITY DEFINER e sessão do console."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from app.db.session import get_session, get_system_session
from app.models import (
    BusinessProfile,
    TaxRegime,
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
    TenantPaymentMethod,
)
from app.modules.billing import system_queries
from app.modules.billing.system_queries import (
    WorkerTenant,
    list_active_worker_tenants,
    list_billing_due_tenant_ids,
    list_system_billings,
    list_system_payments,
    list_system_tenants,
)
from sqlalchemy.ext.asyncio import AsyncSession

pytestmark = [pytest.mark.security]


class _FakeMappings:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def all(self) -> list[dict[str, Any]]:
        return self._rows

    def __iter__(self) -> Any:
        return iter(self._rows)


class _FakeResult:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows

    def mappings(self) -> _FakeMappings:
        return _FakeMappings(self._rows)


class _FakeSession:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.executed: list[object] = []

    async def execute(self, statement: object) -> _FakeResult:
        self.executed.append(statement)
        return _FakeResult(self.rows)


class _FakeTenantSession:
    def __init__(self, tenant: Tenant | None) -> None:
        self.tenant = tenant
        self.get_calls: list[tuple[object, UUID]] = []

    async def get(self, model: object, tenant_id: UUID) -> Tenant | None:
        self.get_calls.append((model, tenant_id))
        return self.tenant


async def test_list_system_tenants_maps_enums_and_fields() -> None:
    tenant_id = uuid4()
    session = _FakeSession(
        [
            {
                "id": str(tenant_id),
                "name": "Clínica Funções",
                "slug": "clinica-funcoes",
                "tax_regime": "MEI",
                "business_profile": "SALON",
                "is_active": True,
                "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            }
        ]
    )

    tenants = await list_system_tenants(cast(AsyncSession, session))

    assert len(tenants) == 1
    tenant = tenants[0]
    assert isinstance(tenant, Tenant)
    assert tenant.id == tenant_id
    assert tenant.name == "Clínica Funções"
    assert tenant.slug == "clinica-funcoes"
    assert tenant.tax_regime is TaxRegime.MEI
    assert tenant.business_profile is BusinessProfile.SALON
    assert tenant.is_active is True
    assert tenant.created_at == datetime(2026, 1, 1, tzinfo=UTC)
    assert "public.system_list_tenants()" in str(session.executed[0])


async def test_list_system_billings_maps_all_columns() -> None:
    tenant_id = uuid4()
    session = _FakeSession(
        [
            {
                "tenant_id": str(tenant_id),
                "plan_name": "Plano Pro",
                "monthly_price": "199.90",
                "due_day": 10,
                "grace_days": 7,
                "paid_until": date(2030, 1, 10),
                "closing_day": 15,
                "access_override_until": date(2030, 1, 20),
                "contract_started_on": date(2025, 1, 1),
                "contract_ends_on": date(2030, 12, 31),
                "status": "PAST_DUE",
                "blocked_at": datetime(2030, 1, 11, tzinfo=UTC),
                "blocked_reason": "overdue",
                "created_at": datetime(2026, 1, 1, tzinfo=UTC),
                "updated_at": datetime(2026, 1, 2, tzinfo=UTC),
            }
        ]
    )

    billings = await list_system_billings(cast(AsyncSession, session))

    assert len(billings) == 1
    billing = billings[0]
    assert isinstance(billing, TenantBilling)
    assert billing.tenant_id == tenant_id
    assert billing.plan_name == "Plano Pro"
    assert billing.monthly_price == Decimal("199.90")
    assert billing.due_day == 10
    assert billing.grace_days == 7
    assert billing.paid_until == date(2030, 1, 10)
    assert billing.closing_day == 15
    assert billing.access_override_until == date(2030, 1, 20)
    assert billing.contract_started_on == date(2025, 1, 1)
    assert billing.contract_ends_on == date(2030, 12, 31)
    assert billing.status is TenantBillingStatus.PAST_DUE
    assert billing.blocked_at == datetime(2030, 1, 11, tzinfo=UTC)
    assert billing.blocked_reason == "overdue"
    assert "public.system_list_tenant_billing()" in str(session.executed[0])


async def test_list_system_payments_maps_enum_and_values() -> None:
    payment_id = uuid4()
    tenant_id = uuid4()
    session = _FakeSession(
        [
            {
                "id": str(payment_id),
                "tenant_id": str(tenant_id),
                "amount": "199.90",
                "paid_at": date(2030, 1, 10),
                "method": "PIX",
                "reference": "tx-1",
                "notes": "mensalidade",
                "period_start": date(2030, 1, 10),
                "period_end": date(2030, 2, 10),
                "created_at": datetime(2030, 1, 10, tzinfo=UTC),
            }
        ]
    )

    payments = await list_system_payments(cast(AsyncSession, session))

    assert len(payments) == 1
    payment = payments[0]
    assert isinstance(payment, TenantPayment)
    assert payment.id == payment_id
    assert payment.tenant_id == tenant_id
    assert payment.amount == Decimal("199.90")
    assert payment.paid_at == date(2030, 1, 10)
    assert payment.method is TenantPaymentMethod.PIX
    assert payment.reference == "tx-1"
    assert payment.notes == "mensalidade"
    assert payment.period_start == date(2030, 1, 10)
    assert payment.period_end == date(2030, 2, 10)
    assert "public.system_list_tenant_payments()" in str(session.executed[0])


async def test_worker_queries_call_security_definer_functions() -> None:
    tenant_id = uuid4()
    session = _FakeSession(
        [{"id": str(tenant_id), "slug": "clinica-worker"}]
    )

    tenants = await list_active_worker_tenants(cast(AsyncSession, session))

    assert tenants == [WorkerTenant(id=tenant_id, slug="clinica-worker")]
    assert "public.system_active_tenants_for_workers()" in str(
        session.executed[0]
    )

    due_session = _FakeSession([{"tenant_id": str(tenant_id)}])
    due_ids = await list_billing_due_tenant_ids(
        cast(AsyncSession, due_session)
    )

    assert due_ids == [tenant_id]
    assert "public.system_billing_due_tenant_ids()" in str(
        due_session.executed[0]
    )


async def test_get_system_tenant_applies_tenant_context(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = uuid4()
    tenant = Tenant(
        id=tenant_id,
        name="Clínica RLS",
        slug="clinica-rls",
        business_profile=BusinessProfile.GENERAL,
    )
    session = _FakeTenantSession(tenant)
    events: list[tuple[str, UUID]] = []

    async def fake_set_tenant_context(
        _session: object,
        target_id: UUID,
    ) -> None:
        events.append(("set_tenant_context", target_id))

    monkeypatch.setattr(
        system_queries,
        "set_tenant_context",
        fake_set_tenant_context,
    )

    result = await system_queries.get_system_tenant(
        cast(AsyncSession, session),
        tenant_id,
    )

    assert result is tenant
    assert events == [("set_tenant_context", tenant_id)]
    assert session.get_calls == [(Tenant, tenant_id)]


def test_get_system_session_is_get_session_alias() -> None:
    assert get_system_session is get_session
