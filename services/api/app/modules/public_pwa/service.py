"""Serviços do canal público PWA: convidado, agendamento e chat determinístico."""

import hashlib
import json
import logging
import secrets
from datetime import UTC, date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.agenda import AvailabilityResponse
from app.api.schemas.public_booking import (
    PublicProfessionalResponse,
    PublicServiceResponse,
)
from app.api.schemas.public_pwa import (
    PublicChatMessageCreateRequest,
    PublicChatMessageResponse,
    PublicChatMessagesResponse,
    PublicChatSessionResponse,
    PublicGuestAppointmentCreateRequest,
    PublicGuestAppointmentResponse,
    PublicGuestBookingResponse,
    PublicGuestContextResponse,
    PublicInfoResponse,
)
from app.core.audit import record_audit
from app.core.config import settings
from app.core.rate_limit import enforce_rate_limit
from app.core.redis import tenant_key
from app.db.rls import set_tenant_context
from app.integrations.mercadopago import MercadoPagoError
from app.models import (
    AiConversation,
    AiMessage,
    Appointment,
    AppointmentStatus,
    Client,
    ConversationStatus,
    MessageDirection,
    PaymentStatus,
    Service,
    Tenant,
    TenantSettings,
    User,
)
from app.modules.agenda.public_service import (
    PaymentNotFoundError,
    PublicAppointmentNotFoundError,
    PublicBookingConflictError,
    PublicBookingError,
    PublicTenantNotFoundError,
    _add_public_booking_consent,
    _client_by_phone,
    _eligible_professionals,
    _lock_public_client_phone,
    _public_professional,
    _public_service,
    _tenant_id_by_slug,
    canonical_phone,
)
from app.modules.agenda.service import (
    _as_utc,
    _compute_slots,
    _insert_appointment,
    _rotate_checkin_token,
    _total_minutes,
    expire_pending_deposits,
    professional_is_free,
    resolve_deposit_amount,
)
from app.modules.ai.llm import LLM_INTENTS, compose_reply
from app.modules.ai.service import (
    APPROVAL_MARKERS,
    BOOKING_MARKERS,
    CANCELLATION_MARKERS,
    GREETING_MARKERS,
    HUMAN_MARKERS,
    INJECTION_MARKERS,
    LOCATION_MARKERS,
    MY_APPOINTMENT_MARKERS,
    PRICE_MARKERS,
    _normalize_text,
    _price_reply,
    _should_attempt_whatsapp_agent,
)
from app.modules.ai.whatsapp_agent import run_whatsapp_agent
from app.modules.billing.access import is_tenant_access_blocked
from app.modules.payments.providers import PaymentProviderError
from app.modules.payments.service import (
    confirm_payment,
    expire_payment,
    get_payment,
    get_payment_for_appointment,
    payment_response,
    sync_payment_with_provider,
)
from app.modules.tenants.settings import (
    DEFAULT_LOCALE,
    DEFAULT_THEME_COLOR,
    get_tenant_settings,
)

GUEST_BLOCKED_MESSAGE = (
    "Não foi possível concluir o agendamento. Fale com a recepção."
)
GENERIC_CONFIRM_ERROR = "Não foi possível confirmar este agendamento."
MAX_PUBLIC_CHAT_HISTORY = 100
MAX_PUBLIC_CHAT_MESSAGES = 100

logger = logging.getLogger(__name__)


class PublicChatSessionError(Exception):
    """Sessão de chat ausente, inválida, expirada ou de outro tenant."""


class PublicChatClosedError(Exception):
    """Conversa encerrada não aceita novas mensagens."""


def _hash_opaque_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def _resolve_active_tenant(
    session: AsyncSession,
    slug: str,
) -> tuple[UUID, Tenant]:
    tenant_id = await _tenant_id_by_slug(session, slug)
    if tenant_id is None:
        raise PublicTenantNotFoundError
    await set_tenant_context(session, tenant_id)
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None or await is_tenant_access_blocked(session, tenant):
        raise PublicTenantNotFoundError
    return tenant_id, tenant


async def _enforce_rate_limit(
    redis: Redis,
    *,
    tenant_id: UUID,
    scope: str,
    ip_address: str | None,
    limit: int,
) -> None:
    """Aplica rate limit tenant-scoped usando apenas hash do IP."""
    await enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope=scope,
        identities=(ip_address or "unknown",),
        limit=limit,
        window_seconds=settings.public_rate_limit_window_seconds,
    )


async def get_public_info(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    ip_address: str | None = None,
) -> PublicInfoResponse:
    """Identidade visual pública da clínica (whitelist mínima)."""
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="info",
        ip_address=ip_address,
        limit=settings.public_rate_limit_max_requests,
    )
    tenant_settings = await get_tenant_settings(session, tenant_id)
    return PublicInfoResponse(
        tenant_name=tenant.name,
        tenant_slug=tenant.slug,
        theme_primary_color=(
            tenant_settings.theme_primary_color
            if tenant_settings is not None
            else DEFAULT_THEME_COLOR
        ),
        locale=(
            tenant_settings.locale
            if tenant_settings is not None
            else DEFAULT_LOCALE
        ),
        booking_enabled=True,
        chat_enabled=True,
    )


async def get_guest_context(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    ip_address: str | None = None,
) -> PublicGuestContextResponse:
    """Contexto do convidado sem cliente, planos ou assinatura."""
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_context",
        ip_address=ip_address,
        limit=settings.public_rate_limit_max_requests,
    )
    tenant_settings = await get_tenant_settings(session, tenant_id)
    services = (
        await session.scalars(
            select(Service).where(Service.is_active).order_by(Service.name)
        )
    ).all()
    professionals = await _eligible_professionals(session)
    return PublicGuestContextResponse(
        tenant_name=tenant.name,
        tenant_slug=tenant.slug,
        theme_primary_color=(
            tenant_settings.theme_primary_color
            if tenant_settings is not None
            else DEFAULT_THEME_COLOR
        ),
        locale=(
            tenant_settings.locale
            if tenant_settings is not None
            else DEFAULT_LOCALE
        ),
        services=[
            PublicServiceResponse(
                id=service.id,
                name=service.name,
                duration_minutes=service.duration_minutes,
                price=service.price if service.show_average_price else None,
            )
            for service in services
        ],
        professionals=[
            PublicProfessionalResponse(id=user.id, full_name=user.full_name)
            for user in professionals
        ],
    )


async def get_guest_availability(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    service_id: UUID,
    collaborator_id: UUID | None,
    day: date,
    ip_address: str | None = None,
) -> AvailabilityResponse:
    """Disponibilidade pública sem token e sem dados de terceiros."""
    tenant_id, _ = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_availability",
        ip_address=ip_address,
        limit=settings.public_rate_limit_max_requests,
    )
    service = await _public_service(session, service_id)
    professionals: list[User] = (
        [await _public_professional(session, collaborator_id)]
        if collaborator_id is not None
        else await _eligible_professionals(session)
    )
    response_collaborator_id = (
        professionals[0].id if collaborator_id is not None and professionals else None
    )
    all_slots: set[str] = set()
    for professional in professionals:
        result = await _compute_slots(
            session,
            collaborator=professional,
            service=service,
            day=day,
        )
        all_slots.update(result.available_slots)
    return AvailabilityResponse(
        collaborator_id=response_collaborator_id,
        service_id=service.id,
        date=day,
        duration_minutes=service.duration_minutes,
        buffer_minutes=service.buffer_minutes,
        available=bool(all_slots),
        available_slots=sorted(all_slots),
    )


async def create_guest_appointment(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    payload: PublicGuestAppointmentCreateRequest,
    ip_address: str | None = None,
) -> PublicGuestAppointmentResponse:
    """Agendamento de convidado: nunca consome cota/assinatura de cliente."""
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_booking_create",
        ip_address=ip_address,
        limit=settings.public_rate_limit_sensitive_max_requests,
    )
    if not payload.consent:
        raise PublicBookingError("Consentimento obrigatório")
    phone = canonical_phone(payload.phone)
    await expire_pending_deposits(session, tenant_id=tenant_id)
    await _lock_public_client_phone(session, tenant_id=tenant_id, phone=phone)
    existing = await _client_by_phone(session, phone)
    if existing is not None:
        # Sem prova de posse do telefone não vinculamos o convidado a um
        # cliente existente (bloqueado ou não recebe o mesmo erro genérico).
        raise PublicBookingConflictError(GUEST_BLOCKED_MESSAGE)
    service = await _public_service(session, payload.service_id)

    start = _as_utc(payload.starts_at)
    if start <= datetime.now(UTC):
        raise PublicBookingError("Horário inválido")
    tz = ZoneInfo(settings.default_tenant_timezone)
    local_start = start.astimezone(tz)
    if local_start.second != 0 or local_start.microsecond != 0:
        raise PublicBookingError("Horário inválido")
    slot_label = local_start.strftime("%H:%M")
    end = start + timedelta(minutes=_total_minutes(service))

    if payload.collaborator_id is None:
        free_professionals: list[User] = []
        for candidate in await _eligible_professionals(session):
            availability = await _compute_slots(
                session,
                collaborator=candidate,
                service=service,
                day=local_start.date(),
            )
            if slot_label not in availability.available_slots:
                continue
            if await professional_is_free(
                session,
                collaborator_id=candidate.id,
                start=start,
                end=end,
            ):
                free_professionals.append(candidate)
        if not free_professionals:
            raise PublicBookingConflictError("Horário indisponível")
        professional = free_professionals[0]
    else:
        professional = await _public_professional(
            session,
            payload.collaborator_id,
        )
        availability = await _compute_slots(
            session,
            collaborator=professional,
            service=service,
            day=local_start.date(),
        )
        if slot_label not in availability.available_slots:
            raise PublicBookingConflictError("Horário indisponível")

    name = payload.full_name.strip()
    if len(name) < 2:
        raise PublicBookingError("Informe seu nome")

    client = Client(
        tenant_id=tenant_id,
        full_name=name,
        phone=phone,
        score=100,
        is_blocked=False,
    )
    session.add(client)
    await session.flush()
    await _add_public_booking_consent(
        session,
        client=client,
        terms_version=payload.consent_terms_version,
        ip_address=ip_address,
    )
    appointment_client_name: str | None = None

    # Segurança/financeiro: convidado não consome cota/assinatura/créditos.
    deposit_amount = await resolve_deposit_amount(
        session,
        tenant_id=tenant_id,
        client=client,
        service=service,
    )
    appointment = await _insert_appointment(
        session,
        redis,
        tenant_id=tenant_id,
        collaborator=professional,
        client=client,
        service=service,
        start=start,
        notes=None,
        created_by=None,
        deposit_amount=deposit_amount,
        subscription=None,
        client_name=appointment_client_name,
    )

    booking_token = secrets.token_urlsafe(32)
    token_hash = _hash_opaque_token(booking_token)
    await redis.set(
        tenant_key(tenant_id, "public", "guest", token_hash),
        json.dumps(
            {
                "appointment_id": str(appointment.id),
                "client_id": str(client.id),
            }
        ),
        ex=settings.public_guest_booking_ttl_seconds,
    )
    payment = await get_payment_for_appointment(session, appointment.id)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action="public.guest.appointment.create",
        resource_type="appointment",
        resource_id=appointment.id,
        ip_address=ip_address,
        details={"channel": "pwa"},
        actor_role="PUBLIC",
    )
    await set_tenant_context(session, tenant_id)
    base = settings.public_booking_base_url.rstrip("/")
    confirmation_url = (
        f"{base}/cliente/{tenant.slug}/agendamento/{booking_token}"
    )
    return PublicGuestAppointmentResponse(
        id=appointment.id,
        starts_at=appointment.starts_at,
        ends_at=appointment.ends_at,
        status=appointment.status,
        service_name=service.name,
        collaborator_name=professional.full_name,
        deposit_amount=appointment.deposit_amount,
        used_subscription=False,
        payment=payment_response(payment) if payment is not None else None,
        booking_token=booking_token,
        confirmation_url=confirmation_url,
    )


async def _guest_booking_ref(
    redis: Redis,
    *,
    tenant_id: UUID,
    booking_token: str,
) -> tuple[UUID, UUID]:
    key = tenant_key(
        tenant_id,
        "public",
        "guest",
        _hash_opaque_token(booking_token),
    )
    raw = await redis.get(key)
    if raw is None:
        raise PublicAppointmentNotFoundError
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("payload inválido")
        appointment_id = UUID(str(data["appointment_id"]))
        client_id = UUID(str(data["client_id"]))
    except (ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise PublicAppointmentNotFoundError from exc
    return appointment_id, client_id


async def _load_guest_appointment(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    appointment_id: UUID,
    client_id: UUID,
    lock: bool = False,
) -> Appointment:
    statement = select(Appointment).where(Appointment.id == appointment_id)
    if lock:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    appointment = await session.scalar(statement)
    if (
        appointment is None
        or appointment.tenant_id != tenant_id
        or appointment.client_id != client_id
    ):
        raise PublicAppointmentNotFoundError
    client = await session.scalar(
        select(Client)
        .where(Client.id == client_id)
        .execution_options(populate_existing=True)
    )
    if client is None or client.is_blocked:
        raise PublicBookingConflictError(GUEST_BLOCKED_MESSAGE)
    return appointment


async def _guest_booking_response(
    session: AsyncSession,
    *,
    tenant: Tenant,
    appointment: Appointment,
) -> PublicGuestBookingResponse:
    payment = await get_payment_for_appointment(session, appointment.id)
    now = datetime.now(UTC)
    can_confirm = (
        appointment.status == AppointmentStatus.SCHEDULED
        and appointment.starts_at > now
    )
    can_pay = (
        appointment.status == AppointmentStatus.PENDING_DEPOSIT
        and payment is not None
        and payment.status == PaymentStatus.PENDING
        and payment.expires_at > now
    )
    return PublicGuestBookingResponse(
        tenant_name=tenant.name,
        client_name=(
            appointment.client_name or appointment.client.full_name
        ),
        service_name=appointment.service.name,
        collaborator_name=appointment.collaborator.full_name,
        starts_at=appointment.starts_at,
        ends_at=appointment.ends_at,
        status=appointment.status,
        deposit_amount=appointment.deposit_amount,
        payment=payment_response(payment) if payment is not None else None,
        can_confirm=can_confirm,
        can_pay=can_pay,
    )


async def get_guest_booking(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    booking_token: str,
    ip_address: str | None = None,
) -> PublicGuestBookingResponse:
    """Consulta o agendamento pelo token opaco (404 genérico se inválido)."""
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_booking_get",
        ip_address=ip_address,
        limit=settings.public_rate_limit_max_requests,
    )
    appointment_id, client_id = await _guest_booking_ref(
        redis,
        tenant_id=tenant_id,
        booking_token=booking_token,
    )
    await expire_pending_deposits(session, tenant_id=tenant_id)
    appointment = await _load_guest_appointment(
        session,
        tenant_id=tenant_id,
        appointment_id=appointment_id,
        client_id=client_id,
    )
    payment = await get_payment_for_appointment(session, appointment.id)
    if payment is not None and payment.provider == "mercadopago":
        try:
            if await sync_payment_with_provider(session, payment):
                await session.commit()
                await set_tenant_context(session, tenant_id)
                appointment = await _load_guest_appointment(
                    session,
                    tenant_id=tenant_id,
                    appointment_id=appointment_id,
                    client_id=client_id,
                )
        except (MercadoPagoError, PaymentProviderError):
            logger.warning(
                "Falha ao sincronizar pagamento Mercado Pago guest tenant_id=%s",
                tenant_id,
            )
    return await _guest_booking_response(
        session,
        tenant=tenant,
        appointment=appointment,
    )


async def confirm_guest_booking(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    booking_token: str,
    ip_address: str | None = None,
) -> PublicGuestBookingResponse:
    """Confirma o agendamento do convidado (idempotente se CONFIRMED)."""
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_booking_confirm",
        ip_address=ip_address,
        limit=settings.public_rate_limit_sensitive_max_requests,
    )
    appointment_id, client_id = await _guest_booking_ref(
        redis,
        tenant_id=tenant_id,
        booking_token=booking_token,
    )
    await expire_pending_deposits(session, tenant_id=tenant_id)
    appointment = await _load_guest_appointment(
        session,
        tenant_id=tenant_id,
        appointment_id=appointment_id,
        client_id=client_id,
        lock=True,
    )
    if appointment.status == AppointmentStatus.CONFIRMED:
        return await _guest_booking_response(
            session,
            tenant=tenant,
            appointment=appointment,
        )
    if appointment.status != AppointmentStatus.SCHEDULED:
        raise PublicBookingConflictError(GENERIC_CONFIRM_ERROR)
    if appointment.starts_at <= datetime.now(UTC):
        raise PublicBookingConflictError(GENERIC_CONFIRM_ERROR)

    appointment.status = AppointmentStatus.CONFIRMED
    await session.commit()
    await set_tenant_context(session, tenant_id)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action="public.booking.confirm",
        resource_type="appointment",
        resource_id=appointment.id,
        ip_address=ip_address,
        details={"channel": "pwa"},
        actor_role="PUBLIC",
    )
    await set_tenant_context(session, tenant_id)
    return await _guest_booking_response(
        session,
        tenant=tenant,
        appointment=appointment,
    )


async def confirm_guest_mock_payment(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    booking_token: str,
    payment_id: UUID,
    ip_address: str | None = None,
) -> PublicGuestBookingResponse:
    """Confirma pagamento mock do agendamento do convidado."""
    if settings.payment_provider != "mock":
        raise PaymentNotFoundError
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="guest_booking_payment",
        ip_address=ip_address,
        limit=settings.public_rate_limit_sensitive_max_requests,
    )
    try:
        appointment_id, client_id = await _guest_booking_ref(
            redis,
            tenant_id=tenant_id,
            booking_token=booking_token,
        )
        appointment = await _load_guest_appointment(
            session,
            tenant_id=tenant_id,
            appointment_id=appointment_id,
            client_id=client_id,
            lock=True,
        )
    except PublicAppointmentNotFoundError as exc:
        raise PaymentNotFoundError from exc

    payment = await get_payment(session, payment_id)
    if (
        payment is None
        or payment.appointment_id != appointment.id
        or payment.client_id != appointment.client_id
        or payment.provider != "mock"
        or payment.subscription_id is not None
    ):
        raise PaymentNotFoundError

    if payment.status == PaymentStatus.PAID:
        return await _guest_booking_response(
            session,
            tenant=tenant,
            appointment=appointment,
        )
    if payment.status != PaymentStatus.PENDING:
        raise PublicBookingConflictError("Pagamento indisponível")

    now = datetime.now(UTC)
    if payment.expires_at <= now:
        expired_appointment, _ = await expire_payment(session, payment)
        if (
            expired_appointment is not None
            and expired_appointment.status == AppointmentStatus.EXPIRED
        ):
            _rotate_checkin_token(expired_appointment)
        await session.commit()
        await set_tenant_context(session, tenant_id)
        raise PublicBookingConflictError("Pagamento expirado")

    if appointment.status not in (
        AppointmentStatus.PENDING_DEPOSIT,
        AppointmentStatus.CONFIRMED,
    ):
        raise PublicBookingConflictError("Pagamento indisponível")

    confirmed_appointment, _ = await confirm_payment(
        session,
        payment,
        now=now,
    )
    if confirmed_appointment is None:
        raise PaymentNotFoundError
    await session.commit()
    await set_tenant_context(session, tenant_id)
    await record_audit(
        session,
        tenant_id=tenant_id,
        actor=None,
        action="public.booking.payment.confirm",
        resource_type="payment_intent",
        resource_id=payment.id,
        ip_address=ip_address,
        details={"channel": "pwa"},
        actor_role="PUBLIC",
    )
    await set_tenant_context(session, tenant_id)
    return await _guest_booking_response(
        session,
        tenant=tenant,
        appointment=confirmed_appointment,
    )


async def create_public_chat_session(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    ip_address: str | None = None,
) -> PublicChatSessionResponse:
    """Cria conversa WEB anônima e devolve token opaco (sem conversation_id)."""
    tenant_id, _ = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope="chat_session",
        ip_address=ip_address,
        limit=settings.public_rate_limit_sensitive_max_requests,
    )
    conversation = AiConversation(
        tenant_id=tenant_id,
        client_id=None,
        phone=None,
        channel="WEB",
        status=ConversationStatus.OPEN,
        last_message_at=datetime.now(UTC),
    )
    session.add(conversation)
    await session.commit()
    await set_tenant_context(session, tenant_id)
    session_token = secrets.token_urlsafe(32)
    ttl = settings.public_chat_session_ttl_seconds
    await redis.set(
        tenant_key(
            tenant_id,
            "public",
            "chat",
            _hash_opaque_token(session_token),
        ),
        str(conversation.id),
        ex=ttl,
    )
    return PublicChatSessionResponse(session_token=session_token, expires_in=ttl)


async def _resolve_chat_session(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    session_token: str | None,
    ip_address: str | None,
    scope: str,
    limit: int,
    lock: bool = False,
) -> tuple[UUID, Tenant, AiConversation, str]:
    tenant_id, tenant = await _resolve_active_tenant(session, slug)
    await _enforce_rate_limit(
        redis,
        tenant_id=tenant_id,
        scope=scope,
        ip_address=ip_address,
        limit=limit,
    )
    if not session_token:
        raise PublicChatSessionError
    key = tenant_key(
        tenant_id,
        "public",
        "chat",
        _hash_opaque_token(session_token),
    )
    raw = await redis.get(key)
    if raw is None:
        raise PublicChatSessionError
    try:
        conversation_id = UUID(str(raw))
    except ValueError as exc:
        raise PublicChatSessionError from exc
    if lock:
        conversation = await session.scalar(
            select(AiConversation)
            .where(AiConversation.id == conversation_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    else:
        conversation = await session.get(AiConversation, conversation_id)
    if (
        conversation is None
        or conversation.tenant_id != tenant_id
        or conversation.channel != "WEB"
    ):
        raise PublicChatSessionError
    return tenant_id, tenant, conversation, key


async def _chat_messages(
    session: AsyncSession,
    conversation_id: UUID,
) -> list[PublicChatMessageResponse]:
    messages = list(
        (
            await session.scalars(
                select(AiMessage)
                .where(AiMessage.conversation_id == conversation_id)
                .order_by(
                    AiMessage.created_at.desc(),
                    AiMessage.id.desc(),
                )
                .limit(MAX_PUBLIC_CHAT_HISTORY)
            )
        ).all()
    )
    messages.reverse()
    return [
        PublicChatMessageResponse(
            id=message.id,
            direction=message.direction,
            content=message.content,
            intent=message.intent,
            created_at=message.created_at,
        )
        for message in messages
    ]


async def get_public_chat_messages(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    session_token: str | None,
    ip_address: str | None = None,
) -> PublicChatMessagesResponse:
    """Histórico da conversa da sessão (sem IDs internos)."""
    _, _, conversation, _ = await _resolve_chat_session(
        session,
        redis,
        slug=slug,
        session_token=session_token,
        ip_address=ip_address,
        scope="chat_messages_get",
        limit=settings.public_rate_limit_chat_messages_max_requests,
    )
    return PublicChatMessagesResponse(
        messages=await _chat_messages(session, conversation.id),
        status=conversation.status,
    )


def _add_chat_message(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    conversation: AiConversation,
    direction: MessageDirection,
    content: str,
    intent: str | None,
) -> AiMessage:
    now = datetime.now(UTC)
    if conversation.last_message_at is not None and now <= conversation.last_message_at:
        now = conversation.last_message_at + timedelta(microseconds=1)
    message = AiMessage(
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        direction=direction,
        content=content,
        intent=intent,
        created_at=now,
    )
    session.add(message)
    conversation.last_message_at = now
    return message


async def _compose_public_chat_reply(
    session: AsyncSession,
    *,
    tenant: Tenant,
    tenant_settings: TenantSettings | None,
    conversation: AiConversation,
    text: str,
) -> tuple[str, str]:
    """Resposta determinística base da MAJOR IA para o chat público.

    Depois desta base, o mesmo agente/LLM configurado para o WhatsApp pode
    reescrever/responder (ver `send_public_chat_message`), preservando os
    guardrails e o PiiVault com escopo próprio do chat web.
    """
    agent_name = (
        tenant_settings.agent_name if tenant_settings is not None else "Major"
    )
    normalized = _normalize_text(text)
    intent = "fallback"
    if any(marker in normalized for marker in INJECTION_MARKERS):
        intent = "guardrail"
        reply = (
            "Posso ajudar com agendamentos, horários e valores dos serviços. "
            "Como posso ajudar?"
        )
    elif any(marker in normalized for marker in MY_APPOINTMENT_MARKERS):
        intent = "my_appointments"
        reply = (
            "Para consultar seus agendamentos, use o link de confirmação "
            "gerado após o agendamento ou fale com a recepção da clínica."
        )
    elif any(marker in normalized for marker in APPROVAL_MARKERS):
        intent = "approval"
        conversation.status = ConversationStatus.HUMAN
        conversation.needs_approval = True
        conversation.approval_note = text.strip()[:500]
        reply = (
            "Entendi. Vou pedir uma aprovação da equipe da clínica e "
            "retorno em seguida."
        )
    elif any(marker in normalized for marker in BOOKING_MARKERS):
        intent = "booking"
        base = settings.public_booking_base_url.rstrip("/")
        link = f"{base}/cliente/{tenant.slug}/agendar"
        reply = f"Claro! Escolha seu horário neste link seguro: {link}"
    elif any(marker in normalized for marker in PRICE_MARKERS):
        intent = "prices"
        reply = await _price_reply(session)
        if tenant_settings is not None and tenant_settings.agent_upsell:
            reply = f"{reply} {tenant_settings.agent_upsell.strip()}"
    elif (
        any(marker in normalized for marker in CANCELLATION_MARKERS)
        and tenant_settings is not None
        and tenant_settings.agent_cancellation_policy
    ):
        intent = "policy"
        reply = tenant_settings.agent_cancellation_policy.strip()
    elif (
        any(marker in normalized for marker in LOCATION_MARKERS)
        and tenant_settings is not None
        and tenant_settings.agent_address_info
    ):
        intent = "location"
        reply = tenant_settings.agent_address_info.strip()
    elif any(marker in normalized for marker in HUMAN_MARKERS):
        intent = "human"
        conversation.status = ConversationStatus.HUMAN
        reply = "Vou chamar a equipe da clínica para continuar seu atendimento."
    elif normalized in GREETING_MARKERS:
        intent = "greeting"
        if (
            tenant_settings is not None
            and tenant_settings.agent_welcome_message
        ):
            reply = tenant_settings.agent_welcome_message.strip()
        else:
            reply = (
                f"Olá! Sou a {agent_name}, atendente virtual da {tenant.name}. "
                "Posso ajudar com agendamento, horários ou valores."
            )
    else:
        reply = (
            f"Sou a {agent_name}. Posso ajudar com agendamento, horários e "
            "valores dos serviços. O que você precisa?"
        )
    return reply, intent


async def _enhance_public_chat_reply(
    session: AsyncSession,
    redis: Redis,
    *,
    tenant_id: UUID,
    tenant: Tenant,
    tenant_settings: TenantSettings | None,
    conversation: AiConversation,
    text: str,
    reply: str,
    intent: str,
) -> str:
    """Usa o mesmo agente/LLM do WhatsApp no chat web, com escopo WEB."""
    if tenant_settings is None:
        return reply
    normalized = _normalize_text(text)
    agent_attempted = False
    if _should_attempt_whatsapp_agent(
        intent=intent,
        normalized=normalized,
        tenant_settings=tenant_settings,
        client=None,
    ):
        agent_attempted = True
        try:
            agent_reply = await run_whatsapp_agent(
                session,
                redis,
                tenant_id=tenant_id,
                tenant_slug=tenant.slug,
                phone="",
                text=text,
                conversation_id=conversation.id,
                client=None,
                tenant=tenant,
                tenant_settings=tenant_settings,
                fallback_reply=reply,
                channel="WEB",
            )
        except Exception as exc:
            logger.warning(
                "MAJOR IA chat web: agente falhou (%s); usando fallback "
                "determinístico (tenant_id=%s)",
                type(exc).__name__,
                tenant_id,
            )
            agent_reply = None
        if agent_reply is not None:
            return agent_reply
    if not agent_attempted and intent in LLM_INTENTS:
        try:
            composed = await compose_reply(
                tenant_name=tenant.name,
                tenant_settings=tenant_settings,
                intent=intent,
                user_text=text,
                base_reply=reply,
                redis=redis,
                conversation_id=conversation.id,
                client=None,
                channel="WEB",
            )
        except Exception as exc:
            logger.warning(
                "MAJOR IA chat web: LLM falhou (%s); usando fallback "
                "determinístico (tenant_id=%s)",
                type(exc).__name__,
                tenant_id,
            )
            composed = None
        if composed is not None:
            return composed
    return reply


async def send_public_chat_message(
    session: AsyncSession,
    redis: Redis,
    *,
    slug: str,
    session_token: str | None,
    payload: PublicChatMessageCreateRequest,
    ip_address: str | None = None,
) -> PublicChatMessagesResponse:
    """Grava mensagem do visitante e responde de forma determinística."""
    tenant_id, tenant, conversation, key = await _resolve_chat_session(
        session,
        redis,
        slug=slug,
        session_token=session_token,
        ip_address=ip_address,
        scope="chat_messages_post",
        limit=settings.public_rate_limit_chat_messages_max_requests,
        lock=True,
    )
    if conversation.status == ConversationStatus.CLOSED:
        raise PublicChatClosedError("Conversa encerrada")
    cleaned = payload.text.strip()
    if not cleaned:
        raise PublicBookingError("Mensagem inválida")
    message_count = int(
        await session.scalar(
            select(func.count(AiMessage.id)).where(
                AiMessage.conversation_id == conversation.id
            )
        )
        or 0
    )
    if message_count >= MAX_PUBLIC_CHAT_MESSAGES:
        raise PublicBookingConflictError(
            "Limite de mensagens da conversa atingido"
        )

    _add_chat_message(
        session,
        tenant_id=tenant_id,
        conversation=conversation,
        direction=MessageDirection.INBOUND,
        content=cleaned,
        intent=None,
    )
    if conversation.status != ConversationStatus.HUMAN:
        tenant_settings = await session.get(TenantSettings, tenant_id)
        reply, intent = await _compose_public_chat_reply(
            session,
            tenant=tenant,
            tenant_settings=tenant_settings,
            conversation=conversation,
            text=cleaned,
        )
        reply = await _enhance_public_chat_reply(
            session,
            redis,
            tenant_id=tenant_id,
            tenant=tenant,
            tenant_settings=tenant_settings,
            conversation=conversation,
            text=cleaned,
            reply=reply,
            intent=intent,
        )
        _add_chat_message(
            session,
            tenant_id=tenant_id,
            conversation=conversation,
            direction=MessageDirection.OUTBOUND,
            content=reply,
            intent=intent,
        )
    await session.commit()
    await set_tenant_context(session, tenant_id)
    final_status = ConversationStatus(conversation.status)
    if final_status != ConversationStatus.CLOSED:
        await redis.expire(key, settings.public_chat_session_ttl_seconds)
    return PublicChatMessagesResponse(
        messages=await _chat_messages(session, conversation.id),
        status=conversation.status,
    )
