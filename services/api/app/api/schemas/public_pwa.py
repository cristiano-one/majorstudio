"""Contratos públicos do PWA (convidado e chat)."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import AliasChoices, BaseModel, Field

from app.api.schemas.payments import PublicPaymentResponse
from app.api.schemas.public_booking import (
    PublicProfessionalResponse,
    PublicServiceResponse,
)
from app.models import AppointmentStatus, ConversationStatus, MessageDirection


class PublicInfoResponse(BaseModel):
    """Identidade visual e disponibilidade de canais da clínica."""

    tenant_name: str
    tenant_slug: str
    theme_primary_color: str
    locale: str
    booking_enabled: bool = True
    chat_enabled: bool = True


class PublicGuestContextResponse(BaseModel):
    """Contexto público para convidado (sem cliente/plano/assinatura)."""

    tenant_name: str
    tenant_slug: str
    theme_primary_color: str
    locale: str
    services: list[PublicServiceResponse]
    professionals: list[PublicProfessionalResponse]


class PublicGuestAppointmentCreateRequest(BaseModel):
    """Agendamento público de convidado (sem login/link mágico)."""

    service_id: UUID
    collaborator_id: UUID | None = None
    starts_at: datetime
    full_name: str = Field(min_length=2, max_length=255)
    phone: str = Field(min_length=10, max_length=20)
    consent: bool = Field(
        default=False,
        validation_alias=AliasChoices(
            "consent",
            "accept_terms",
            "terms_accepted",
            "lgpd_consent",
            "consent_accepted",
        ),
    )
    consent_terms_version: str | None = Field(
        default=None,
        max_length=50,
        validation_alias=AliasChoices(
            "consent_terms_version",
            "terms_version",
        ),
    )


class PublicGuestAppointmentResponse(BaseModel):
    """Retorno do agendamento de convidado (sem dados internos)."""

    id: UUID
    starts_at: datetime
    ends_at: datetime
    status: AppointmentStatus
    service_name: str
    collaborator_name: str
    deposit_amount: Decimal | None
    used_subscription: bool
    payment: PublicPaymentResponse | None
    booking_token: str
    confirmation_url: str


class PublicGuestBookingResponse(BaseModel):
    """Consulta/ações do próprio agendamento via token opaco."""

    tenant_name: str
    client_name: str
    service_name: str
    collaborator_name: str
    starts_at: datetime
    ends_at: datetime
    status: AppointmentStatus
    deposit_amount: Decimal | None
    payment: PublicPaymentResponse | None
    can_confirm: bool
    can_pay: bool


class PublicChatSessionResponse(BaseModel):
    """Sessão anônima do chat público (sem conversation_id)."""

    session_token: str
    expires_in: int


class PublicChatMessageResponse(BaseModel):
    """Mensagem visível no chat público."""

    id: UUID
    direction: MessageDirection
    content: str
    intent: str | None
    created_at: datetime


class PublicChatMessagesResponse(BaseModel):
    """Histórico e status do chat público da sessão."""

    messages: list[PublicChatMessageResponse]
    status: ConversationStatus


class PublicChatMessageCreateRequest(BaseModel):
    """Texto enviado pelo visitante do chat público."""

    text: str = Field(min_length=1, max_length=2000)
