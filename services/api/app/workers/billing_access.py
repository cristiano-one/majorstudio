"""Worker de acesso por billing: marca PAST_DUE e bloqueia inadimplentes.

Idempotente: percorre apenas billings com ``paid_until`` definido e status
``ACTIVE``/``PAST_DUE``. Transições terminais (``BLOCKED``/``CANCELED``) são
preservadas; a segunda execução no mesmo dia não gera novas transições nem
auditorias.
"""

import asyncio
import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from app.core.audit import record_audit
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import (
    Tenant,
    TenantBilling,
    TenantBillingStatus,
)
from app.modules.billing.service import evaluate_billing_status
from sqlalchemy import select

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BillingAccessResult:
    """Resumo da execução do worker de acesso por billing."""

    tenants_checked: int = 0
    marked_past_due: int = 0
    blocked: int = 0
    reactivated: int = 0
    errors: int = 0


def _paid_until_iso(billing: TenantBilling) -> str | None:
    return (
        billing.paid_until.isoformat()
        if billing.paid_until is not None
        else None
    )


async def run_all(today: date | None = None) -> BillingAccessResult:
    """Avalia o billing dos tenants e persiste as transições de acesso."""
    current = today or datetime.now(
        ZoneInfo(settings.default_tenant_timezone)
    ).date()
    system_engine = create_engine(settings.runtime_system_database_url)
    app_engine = create_engine(settings.database_url)
    system_factory = create_session_factory(system_engine)
    app_factory = create_session_factory(app_engine)
    marked_past_due = blocked = reactivated = errors = 0
    tenant_ids: list[UUID] = []
    try:
        async with system_factory() as system_session:
            tenant_ids = list(
                (
                    await system_session.scalars(
                        select(TenantBilling.tenant_id)
                        .where(
                            TenantBilling.paid_until.is_not(None),
                            TenantBilling.status.in_(
                                (
                                    TenantBillingStatus.ACTIVE,
                                    TenantBillingStatus.PAST_DUE,
                                )
                            ),
                        )
                        .order_by(TenantBilling.tenant_id)
                    )
                ).all()
            )

        async with app_factory() as session:
            for tenant_id in tenant_ids:
                try:
                    await set_tenant_context(session, tenant_id)
                    tenant = await session.get(Tenant, tenant_id)
                    billing = await session.get(TenantBilling, tenant_id)
                    if tenant is None or billing is None:
                        await session.rollback()
                        continue
                    previous = billing.status
                    target = evaluate_billing_status(
                        billing,
                        today=current,
                    )
                    if target == previous:
                        await session.rollback()
                        continue

                    paid_until = _paid_until_iso(billing)
                    if target is TenantBillingStatus.PAST_DUE:
                        billing.status = target
                        await session.flush()
                        await record_audit(
                            session,
                            tenant_id=tenant_id,
                            actor=None,
                            actor_role="SYSTEM",
                            action="system.billing.past_due",
                            resource_type="tenant_billing",
                            resource_id=tenant_id,
                            ip_address=None,
                            details={
                                "source": "scheduler",
                                "previous_status": previous.value,
                                "paid_until": paid_until,
                            },
                        )
                        marked_past_due += 1
                    elif target is TenantBillingStatus.BLOCKED:
                        billing.status = target
                        billing.blocked_at = datetime.now(UTC)
                        billing.blocked_reason = "overdue"
                        tenant.is_active = False
                        await session.flush()
                        await record_audit(
                            session,
                            tenant_id=tenant_id,
                            actor=None,
                            actor_role="SYSTEM",
                            action="system.billing.auto_blocked",
                            resource_type="tenant_billing",
                            resource_id=tenant_id,
                            ip_address=None,
                            details={
                                "source": "scheduler",
                                "previous_status": previous.value,
                                "paid_until": paid_until,
                            },
                        )
                        blocked += 1
                    elif target is TenantBillingStatus.ACTIVE:
                        billing.status = target
                        await session.flush()
                        await record_audit(
                            session,
                            tenant_id=tenant_id,
                            actor=None,
                            actor_role="SYSTEM",
                            action="system.billing.recovered",
                            resource_type="tenant_billing",
                            resource_id=tenant_id,
                            ip_address=None,
                            details={
                                "source": "scheduler",
                                "previous_status": previous.value,
                                "paid_until": paid_until,
                            },
                        )
                        reactivated += 1
                    else:
                        await session.rollback()
                except Exception:
                    errors += 1
                    await session.rollback()
                    logger.exception(
                        "billing_access: falha ao avaliar tenant_id=%s",
                        tenant_id,
                    )
    finally:
        await system_engine.dispose()
        await app_engine.dispose()
    return BillingAccessResult(
        tenants_checked=len(tenant_ids),
        marked_past_due=marked_past_due,
        blocked=blocked,
        reactivated=reactivated,
        errors=errors,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(run_all())
    logger.info(
        "billing_access worker finalizado tenants=%s past_due=%s blocked=%s "
        "reactivated=%s errors=%s",
        result.tenants_checked,
        result.marked_past_due,
        result.blocked,
        result.reactivated,
        result.errors,
    )
    if result.errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
