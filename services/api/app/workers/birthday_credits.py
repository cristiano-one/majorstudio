"""Worker de créditos de aniversário (executar via cron/scheduler)."""

import asyncio
import logging
from dataclasses import dataclass

from app.core.audit import record_audit
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.modules.ai.service import create_birthday_credits
from app.modules.billing.system_queries import list_active_worker_tenants

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BirthdayRunResult:
    tenants: int
    created: int
    errors: int


async def run_all() -> BirthdayRunResult:
    """Percorre tenants ativos e gera créditos idempotentes do ano."""
    app_engine = create_engine(settings.database_url)
    app_factory = create_session_factory(app_engine)
    created = 0
    errors = 0
    tenants_count = 0
    try:
        async with app_factory() as enum_session:
            tenants = await list_active_worker_tenants(enum_session)
        tenants_count = len(tenants)

        async with app_factory() as session:
            for tenant in tenants:
                try:
                    await set_tenant_context(session, tenant.id)
                    result = await create_birthday_credits(
                        session,
                        tenant_id=tenant.id,
                    )
                    await record_audit(
                        session,
                        tenant_id=tenant.id,
                        actor=None,
                        actor_role="SYSTEM",
                        action="system.birthday_credits.run",
                        resource_type="client_credit",
                        resource_id=None,
                        ip_address=None,
                        details={
                            "source": "scheduler",
                            "year": result.year,
                            "created": result.created,
                            "total_amount": str(result.total_amount),
                        },
                    )
                    created += result.created
                    logger.info(
                        "birthday credits tenant=%s created=%s",
                        tenant.slug,
                        result.created,
                    )
                except Exception:
                    errors += 1
                    # Rollback limpa a transação/contexto RLS do tenant
                    # com erro antes de processar o próximo tenant.
                    await session.rollback()
                    logger.exception(
                        "falha ao gerar créditos de aniversário tenant=%s",
                        tenant.slug,
                    )
    finally:
        await app_engine.dispose()
    return BirthdayRunResult(
        tenants=tenants_count,
        created=created,
        errors=errors,
    )


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    result = asyncio.run(run_all())
    logger.info(
        "birthday worker finalizado tenants=%s created=%s errors=%s",
        result.tenants,
        result.created,
        result.errors,
    )
    if result.errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
