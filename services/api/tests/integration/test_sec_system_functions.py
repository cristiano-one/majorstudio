"""Integração: funções SECURITY DEFINER lidas pelo runtime major_app."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import (
    BusinessProfile,
    TaxRegime,
    Tenant,
    TenantBilling,
    TenantBillingStatus,
    TenantPayment,
    TenantPaymentMethod,
)
from app.modules.billing.system_queries import (
    WorkerTenant,
    get_system_tenant,
    list_active_worker_tenants,
    list_billing_due_tenant_ids,
    list_system_billings,
    list_system_payments,
    list_system_tenants,
)
from sqlalchemy import select, text

pytestmark = [pytest.mark.security, pytest.mark.integration]


async def _seed_security_functions_dataset(
    database_urls: dict[str, str],
) -> dict[str, UUID]:
    suffix = uuid4().hex[:8]
    ids = {
        "active": uuid4(),
        "past_due": uuid4(),
        "no_billing": uuid4(),
        "blocked": uuid4(),
        "inactive": uuid4(),
        "payment": uuid4(),
    }
    today = datetime.now(UTC).date()
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            session.add_all(
                [
                    Tenant(
                        id=ids["active"],
                        name=f"SecFn Ativo {suffix}",
                        slug=f"secfn-ativo-{suffix}",
                        tax_regime=TaxRegime.MEI,
                        business_profile=BusinessProfile.SALON,
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["past_due"],
                        name=f"SecFn Atraso {suffix}",
                        slug=f"secfn-atraso-{suffix}",
                        business_profile=BusinessProfile.AESTHETICS,
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["no_billing"],
                        name=f"SecFn Sem Billing {suffix}",
                        slug=f"secfn-sem-billing-{suffix}",
                        business_profile=BusinessProfile.GENERAL,
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["blocked"],
                        name=f"SecFn Bloqueado {suffix}",
                        slug=f"secfn-bloqueado-{suffix}",
                        business_profile=BusinessProfile.GENERAL,
                        is_active=True,
                    ),
                    Tenant(
                        id=ids["inactive"],
                        name=f"SecFn Inativo {suffix}",
                        slug=f"secfn-inativo-{suffix}",
                        business_profile=BusinessProfile.GENERAL,
                        is_active=False,
                    ),
                ]
            )
            await session.flush()
            session.add_all(
                [
                    TenantBilling(
                        tenant_id=ids["active"],
                        plan_name="Plano SecFn",
                        monthly_price=Decimal("199.90"),
                        due_day=10,
                        closing_day=15,
                        grace_days=5,
                        paid_until=today + timedelta(days=10),
                        access_override_until=today + timedelta(days=20),
                        contract_started_on=today - timedelta(days=30),
                        contract_ends_on=today + timedelta(days=60),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantBilling(
                        tenant_id=ids["past_due"],
                        plan_name="Plano Atraso",
                        monthly_price=Decimal("50.00"),
                        due_day=5,
                        grace_days=5,
                        paid_until=None,
                        status=TenantBillingStatus.PAST_DUE,
                    ),
                    TenantBilling(
                        tenant_id=ids["blocked"],
                        plan_name="Plano Bloqueado",
                        monthly_price=Decimal("80.00"),
                        due_day=5,
                        grace_days=5,
                        paid_until=today - timedelta(days=10),
                        status=TenantBillingStatus.BLOCKED,
                        blocked_at=datetime.now(UTC),
                        blocked_reason="overdue",
                    ),
                    TenantBilling(
                        tenant_id=ids["inactive"],
                        plan_name="Plano Inativo",
                        monthly_price=Decimal("30.00"),
                        due_day=5,
                        grace_days=5,
                        paid_until=today + timedelta(days=5),
                        status=TenantBillingStatus.ACTIVE,
                    ),
                    TenantPayment(
                        id=ids["payment"],
                        tenant_id=ids["active"],
                        amount=Decimal("199.90"),
                        paid_at=date(2030, 1, 10),
                        method="PIX",
                        reference=f"secfn-{suffix}",
                        notes="pagamento mensal",
                        period_start=date(2030, 1, 10),
                        period_end=date(2030, 2, 10),
                    ),
                ]
            )
            await session.commit()
    finally:
        await engine.dispose()
    return ids


async def test_system_queries_use_restricted_functions_with_major_app(
    migrated_database,
    database_urls,
    app_session,
) -> None:
    ids = await _seed_security_functions_dataset(database_urls)

    role = (
        await app_session.execute(
            text(
                "SELECT current_user AS role_name, "
                "rolbypassrls AS bypass_rls "
                "FROM pg_roles WHERE rolname = current_user"
            )
        )
    ).mappings().one()
    assert role["role_name"] == "major_app"
    assert role["bypass_rls"] is False

    system_role = (
        await app_session.execute(
            text(
                "SELECT rolcanlogin, rolbypassrls FROM pg_roles "
                "WHERE rolname = 'major_system'"
            )
        )
    ).mappings().one()
    assert system_role["rolcanlogin"] is False
    assert system_role["rolbypassrls"] is True

    # major_app sem contexto de tenant não enxerga tenants/billings direto.
    assert list((await app_session.scalars(select(Tenant))).all()) == []
    assert list((await app_session.scalars(select(TenantBilling))).all()) == []
    assert list((await app_session.scalars(select(TenantPayment))).all()) == []

    tenants = await list_system_tenants(app_session)
    assert [
        (tenant.name, tenant.id) for tenant in tenants
    ] == sorted((tenant.name, tenant.id) for tenant in tenants)
    tenants_by_id = {tenant.id: tenant for tenant in tenants}
    active_tenant = tenants_by_id[ids["active"]]
    assert isinstance(active_tenant, Tenant)
    assert active_tenant.slug.startswith("secfn-ativo-")
    assert active_tenant.tax_regime is TaxRegime.MEI
    assert active_tenant.business_profile is BusinessProfile.SALON
    assert active_tenant.is_active is True
    assert active_tenant.created_at is not None
    assert tenants_by_id[ids["inactive"]].is_active is False

    billings = await list_system_billings(app_session)
    assert [billing.tenant_id for billing in billings] == sorted(
        billing.tenant_id for billing in billings
    )
    billings_by_id = {billing.tenant_id: billing for billing in billings}
    active_billing = billings_by_id[ids["active"]]
    assert isinstance(active_billing, TenantBilling)
    assert active_billing.plan_name == "Plano SecFn"
    assert active_billing.monthly_price == Decimal("199.90")
    assert active_billing.status is TenantBillingStatus.ACTIVE
    assert active_billing.closing_day == 15
    assert active_billing.contract_started_on is not None
    assert active_billing.contract_ends_on is not None
    assert billings_by_id[ids["blocked"]].status is TenantBillingStatus.BLOCKED

    payments = await list_system_payments(app_session)
    payment = next(item for item in payments if item.id == ids["payment"])
    assert isinstance(payment, TenantPayment)
    assert payment.tenant_id == ids["active"]
    assert payment.amount == Decimal("199.90")
    assert payment.method is TenantPaymentMethod.PIX
    assert payment.reference.startswith("secfn-")
    assert payment.period_start == date(2030, 1, 10)
    assert payment.period_end == date(2030, 2, 10)

    active_workers = await list_active_worker_tenants(app_session)
    assert all(isinstance(item, WorkerTenant) for item in active_workers)
    assert [item.slug for item in active_workers] == sorted(
        item.slug for item in active_workers
    )
    worker_ids = {item.id for item in active_workers}
    assert {ids["active"], ids["past_due"], ids["no_billing"]} <= worker_ids
    assert ids["blocked"] not in worker_ids
    assert ids["inactive"] not in worker_ids

    due_ids = await list_billing_due_tenant_ids(app_session)
    assert due_ids == sorted(due_ids)
    assert ids["active"] in due_ids
    assert ids["inactive"] in due_ids
    assert ids["blocked"] not in due_ids
    assert ids["past_due"] not in due_ids
    assert ids["no_billing"] not in due_ids


async def test_get_system_tenant_uses_rls_context_of_target_tenant(
    migrated_database,
    database_urls,
    app_session,
) -> None:
    ids = await _seed_security_functions_dataset(database_urls)

    tenant = await get_system_tenant(app_session, ids["active"])
    assert tenant is not None
    assert tenant.id == ids["active"]
    assert tenant.tax_regime is TaxRegime.MEI

    missing = await get_system_tenant(app_session, uuid4())
    assert missing is None

    # Mesmo após buscar um tenant, o contexto RLS não vaza para outro tenant.
    await app_session.rollback()
    await set_tenant_context(app_session, ids["active"])
    foreign = await app_session.get(Tenant, ids["past_due"])
    assert foreign is None
    await app_session.rollback()
