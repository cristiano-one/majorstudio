"""Política da janela de atendimento de 24h do WhatsApp."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiConversation

CUSTOMER_SERVICE_WINDOW = timedelta(hours=24)
CUSTOMER_SERVICE_WINDOW_CLOSED_MESSAGE = (
    "Janela de 24 horas encerrada: use um template aprovado."
)


class WhatsAppWindowClosedError(Exception):
    """Texto livre bloqueado fora da janela de atendimento de 24h."""

    def __init__(
        self,
        detail: str = CUSTOMER_SERVICE_WINDOW_CLOSED_MESSAGE,
    ) -> None:
        super().__init__(detail)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_within_customer_service_window(
    last_inbound_at: datetime | None,
    now: datetime | None = None,
) -> bool:
    """Janela aberta somente com inbound e há no máximo 24 horas."""
    if last_inbound_at is None:
        return False
    current = _as_utc(now) if now is not None else datetime.now(UTC)
    return current - _as_utc(last_inbound_at) <= CUSTOMER_SERVICE_WINDOW


async def get_last_inbound_at(
    session: AsyncSession,
    *,
    phone: str,
) -> datetime | None:
    """Último inbound WhatsApp do telefone no tenant atual (RLS aplicada)."""
    # Import tardio evita ciclo: public_service importa automations.service.
    from app.modules.agenda.public_service import (
        PublicBookingError,
        normalize_phone,
    )

    try:
        digits = normalize_phone(phone)
    except PublicBookingError:
        return None
    normalized_phone = func.regexp_replace(
        AiConversation.phone,
        "[^0-9]",
        "",
        "g",
    )
    value = await session.scalar(
        select(func.max(AiConversation.last_inbound_at)).where(
            AiConversation.channel == "WHATSAPP",
            or_(
                AiConversation.phone == digits,
                normalized_phone == digits,
            ),
        )
    )
    if isinstance(value, datetime):
        return _as_utc(value)
    return None
