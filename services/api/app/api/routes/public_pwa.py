"""Endpoints públicos do PWA: info, convidado, agendamento e chat."""

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.agenda import AvailabilityResponse
from app.api.schemas.public_pwa import (
    PublicChatMessageCreateRequest,
    PublicChatMessagesResponse,
    PublicChatSessionResponse,
    PublicGuestAppointmentCreateRequest,
    PublicGuestAppointmentResponse,
    PublicGuestBookingResponse,
    PublicGuestContextResponse,
    PublicInfoResponse,
)
from app.core.audit import client_ip
from app.core.rate_limit import RateLimitExceededError
from app.core.redis import get_redis
from app.db.session import get_session
from app.modules.agenda.public_service import (
    PaymentNotFoundError,
    PublicAppointmentNotFoundError,
    PublicBookingConflictError,
    PublicBookingError,
    PublicTenantNotFoundError,
)
from app.modules.agenda.service import (
    AgendaBusyError,
    InvalidAppointmentError,
    SlotUnavailableError,
)
from app.modules.payments.providers import PaymentProviderError
from app.modules.public_pwa.service import (
    PublicChatClosedError,
    PublicChatSessionError,
    confirm_guest_booking,
    confirm_guest_mock_payment,
    create_guest_appointment,
    create_public_chat_session,
    get_guest_availability,
    get_guest_booking,
    get_guest_context,
    get_public_chat_messages,
    get_public_info,
    send_public_chat_message,
)

router = APIRouter(prefix="/public", tags=["public-pwa"])

_PUBLIC_PWA_ERRORS = (
    RateLimitExceededError,
    PublicChatSessionError,
    PublicTenantNotFoundError,
    PaymentNotFoundError,
    PublicAppointmentNotFoundError,
    PublicChatClosedError,
    PublicBookingConflictError,
    AgendaBusyError,
    SlotUnavailableError,
    PublicBookingError,
    InvalidAppointmentError,
    PaymentProviderError,
)


def _map_error(exc: Exception) -> HTTPException:
    if isinstance(exc, RateLimitExceededError):
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Muitas solicitações. Tente novamente em instantes.",
            headers={"Retry-After": str(exc.retry_after)},
        )
    if isinstance(exc, PublicChatSessionError):
        return HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sessão inválida ou expirada",
        )
    if isinstance(exc, PublicTenantNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Clínica não encontrada",
        )
    if isinstance(exc, PaymentNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pagamento não encontrado",
        )
    if isinstance(exc, PublicAppointmentNotFoundError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Agendamento não encontrado",
        )
    if isinstance(exc, (PublicChatClosedError, PublicBookingConflictError)):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        )
    if isinstance(exc, (AgendaBusyError, SlotUnavailableError)):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Horário indisponível",
        )
    if isinstance(exc, PaymentProviderError):
        return HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Não foi possível gerar a cobrança Pix no momento.",
        )
    if isinstance(exc, (PublicBookingError, InvalidAppointmentError)):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail="Não foi possível concluir a solicitação",
    )


@router.get(
    "/{slug}/info",
    response_model=PublicInfoResponse,
    summary="Informações públicas da clínica para o PWA",
)
async def public_info_endpoint(
    slug: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicInfoResponse:
    try:
        return await get_public_info(
            session,
            redis,
            slug=slug,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{slug}/guest/context",
    response_model=PublicGuestContextResponse,
    summary="Contexto público do convidado (serviços e profissionais)",
)
async def public_guest_context_endpoint(
    slug: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicGuestContextResponse:
    try:
        return await get_guest_context(
            session,
            redis,
            slug=slug,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{slug}/guest/availability",
    response_model=AvailabilityResponse,
    summary="Disponibilidade pública do convidado",
)
async def public_guest_availability_endpoint(
    slug: str,
    request: Request,
    service_id: UUID = Query(...),
    collaborator_id: UUID | None = Query(None),
    day: date = Query(..., alias="date"),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> AvailabilityResponse:
    try:
        return await get_guest_availability(
            session,
            redis,
            slug=slug,
            service_id=service_id,
            collaborator_id=collaborator_id,
            day=day,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.post(
    "/{slug}/guest/appointments",
    response_model=PublicGuestAppointmentResponse,
    summary="Agendamento público de convidado",
)
async def public_guest_appointment_endpoint(
    slug: str,
    payload: PublicGuestAppointmentCreateRequest,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicGuestAppointmentResponse:
    try:
        return await create_guest_appointment(
            session,
            redis,
            slug=slug,
            payload=payload,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{slug}/guest/bookings/{booking_token}",
    response_model=PublicGuestBookingResponse,
    summary="Consulta o agendamento do convidado pelo token opaco",
)
async def public_guest_booking_endpoint(
    slug: str,
    booking_token: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicGuestBookingResponse:
    try:
        return await get_guest_booking(
            session,
            redis,
            slug=slug,
            booking_token=booking_token,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.post(
    "/{slug}/guest/bookings/{booking_token}/confirm",
    response_model=PublicGuestBookingResponse,
    summary="Confirma o agendamento do convidado",
)
async def public_guest_booking_confirm_endpoint(
    slug: str,
    booking_token: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicGuestBookingResponse:
    try:
        return await confirm_guest_booking(
            session,
            redis,
            slug=slug,
            booking_token=booking_token,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.post(
    "/{slug}/guest/bookings/{booking_token}/payments/{payment_id}/mock-confirm",
    response_model=PublicGuestBookingResponse,
    summary="Confirma o pagamento mock do agendamento do convidado",
)
async def public_guest_mock_payment_endpoint(
    slug: str,
    booking_token: str,
    payment_id: UUID,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicGuestBookingResponse:
    try:
        return await confirm_guest_mock_payment(
            session,
            redis,
            slug=slug,
            booking_token=booking_token,
            payment_id=payment_id,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.post(
    "/{slug}/chat/sessions",
    response_model=PublicChatSessionResponse,
    summary="Cria uma sessão anônima do chat público",
)
async def public_chat_session_endpoint(
    slug: str,
    request: Request,
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicChatSessionResponse:
    try:
        return await create_public_chat_session(
            session,
            redis,
            slug=slug,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.get(
    "/{slug}/chat/messages",
    response_model=PublicChatMessagesResponse,
    summary="Histórico do chat público da sessão",
)
async def public_chat_messages_endpoint(
    slug: str,
    request: Request,
    x_public_session: str | None = Header(
        default=None,
        alias="X-Public-Session",
    ),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicChatMessagesResponse:
    try:
        return await get_public_chat_messages(
            session,
            redis,
            slug=slug,
            session_token=x_public_session,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc


@router.post(
    "/{slug}/chat/messages",
    response_model=PublicChatMessagesResponse,
    summary="Envia mensagem no chat público da sessão",
)
async def public_chat_send_message_endpoint(
    slug: str,
    payload: PublicChatMessageCreateRequest,
    request: Request,
    x_public_session: str | None = Header(
        default=None,
        alias="X-Public-Session",
    ),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> PublicChatMessagesResponse:
    try:
        return await send_public_chat_message(
            session,
            redis,
            slug=slug,
            session_token=x_public_session,
            payload=payload,
            ip_address=client_ip(request),
        )
    except _PUBLIC_PWA_ERRORS as exc:
        raise _map_error(exc) from exc
