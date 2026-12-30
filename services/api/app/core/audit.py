"""Registro de auditoria imutável de ações sensíveis."""

import ipaddress
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.dependencies import Principal
from app.core.config import settings
from app.db.rls import set_tenant_context
from app.models import AuditLog

_MAX_FORWARDED_HEADER = 2048
_MAX_FORWARDED_HOPS = 50


def _parse_ip(value: str | None) -> str | None:
    if value is None:
        return None
    candidate = value.strip()
    if not candidate or len(candidate) > 45:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _trusted_networks() -> list[
    ipaddress.IPv4Network | ipaddress.IPv6Network
]:
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for raw in settings.trusted_proxies.split(","):
        item = raw.strip()
        if not item:
            continue
        try:
            networks.append(ipaddress.ip_network(item, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted(
    ip_value: str,
    networks: list[ipaddress.IPv4Network | ipaddress.IPv6Network],
) -> bool:
    try:
        address = ipaddress.ip_address(ip_value)
    except ValueError:
        return False
    return any(address in network for network in networks)


def client_ip(request: Request) -> str | None:
    """Extrai o IP do cliente sem confiar em X-Forwarded-For do atacante.

    Só considera o cabeçalho quando o peer TCP é um proxy confiável
    (``TRUSTED_PROXIES``, lista de IPs/CIDRs) e lê da direita para a esquerda,
    descartando hops também confiáveis até o primeiro IP do cliente. Sem
    proxy confiável configurado, usa apenas ``request.client.host``.
    """
    peer = _parse_ip(request.client.host if request.client else None)
    if peer is None:
        return None
    networks = _trusted_networks()
    if not networks or not _is_trusted(peer, networks):
        return peer

    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded or len(forwarded) > _MAX_FORWARDED_HEADER:
        return peer
    hops = forwarded.split(",")[- _MAX_FORWARDED_HOPS:]
    for raw_hop in reversed(hops):
        hop = _parse_ip(raw_hop)
        if hop is None:
            continue
        if not _is_trusted(hop, networks):
            return hop
    return peer


async def record_audit(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor: Principal | None,
    action: str,
    resource_type: str,
    resource_id: UUID | str | None,
    ip_address: str | None,
    details: dict[str, object] | None = None,
    actor_role: str | None = None,
    actor_user_id: UUID | None = None,
) -> None:
    """Grava o AuditLog (append-only) no tenant atual.

    Reaplica o contexto RLS porque a operação principal normalmente já
    encerrou a transação anterior com commit.
    """
    await set_tenant_context(session, tenant_id)
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=(
                actor.user_id if actor is not None else actor_user_id
            ),
            actor_role=(
                actor.role.value
                if actor is not None
                else (actor_role or "SYSTEM")
            ),
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            ip_address=ip_address,
            details=details,
        )
    )
    await session.commit()
