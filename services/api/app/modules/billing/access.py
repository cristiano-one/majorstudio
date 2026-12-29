"""Controle central de acesso dos tenants (billing + is_active).

Fonte única para decidir se um tenant pode acessar a plataforma. Um tenant
está bloqueado quando ``tenant.is_active`` é falso ou quando o billing está em
``BLOCKED``/``CANCELED``. ``PAST_DUE`` é período de carência e continua
permitido; ausência de linha em ``tenant_billing`` (tenant legado/não
configurado) também é permitida.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tenant, TenantBilling, TenantBillingStatus

TENANT_ACCESS_BLOCKED_DETAIL = (
    "Acesso suspenso por pendência financeira. "
    "Regularize o pagamento para restabelecer o acesso."
)

BLOCKING_BILLING_STATUSES = frozenset(
    {
        TenantBillingStatus.BLOCKED,
        TenantBillingStatus.CANCELED,
    }
)


class TenantAccessBlockedError(Exception):
    """Tenant bloqueado/inativo ou com billing BLOCKED/CANCELED."""


async def is_tenant_access_blocked(
    session: AsyncSession,
    tenant: Tenant,
) -> bool:
    """Indica se o tenant está impedido de acessar a plataforma.

    O chamador deve ter aplicado o contexto RLS do tenant antes; a leitura de
    ``tenant_billing`` respeita a política de isolamento do PostgreSQL.
    """
    if not tenant.is_active:
        return True
    billing = await session.get(TenantBilling, tenant.id)
    return billing is not None and billing.status in BLOCKING_BILLING_STATUSES


async def ensure_tenant_access(
    session: AsyncSession,
    tenant: Tenant,
) -> None:
    """Lançar ``TenantAccessBlockedError`` se o tenant estiver bloqueado."""
    if await is_tenant_access_blocked(session, tenant):
        raise TenantAccessBlockedError
