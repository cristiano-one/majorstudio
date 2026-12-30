"""Contratos da integração Mercado Pago (clínica e console do provedor)."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field

from app.models import (
    MercadoPagoAccountStatus,
    MercadoPagoConnectionType,
    PaymentPreapprovalStatus,
    PlatformChargeStatus,
)


class MercadoPagoConnectionResponse(BaseModel):
    """Estado público da conexão Mercado Pago da clínica (sem tokens)."""

    connected: bool
    status: MercadoPagoAccountStatus
    connection_type: MercadoPagoConnectionType | None = None
    mp_user_id: str | None = None
    connected_at: datetime | None = None
    oauth_available: bool
    webhook_url: str


class MercadoPagoOAuthUrlResponse(BaseModel):
    """URL de autorização OAuth e validade do state."""

    authorization_url: str
    expires_in: int


class MercadoPagoConnectTokenRequest(BaseModel):
    """Conexão manual por access token (modo avançado/testes)."""

    access_token: str = Field(min_length=20, max_length=512)
    webhook_secret: str | None = Field(default=None, max_length=256)


class SystemMercadoPagoStatusResponse(BaseModel):
    """Disponibilidade da integração no console do provedor."""

    configured: bool
    oauth_configured: bool
    pix_enabled: bool
    preapproval_enabled: bool
    webhook_url: str


class SystemMercadoPagoPixRequest(BaseModel):
    """Cobrança Pix avulsa da mensalidade SaaS (valor opcional)."""

    amount: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )
    description: str | None = Field(default=None, max_length=255)


class SystemMercadoPagoChargeResponse(BaseModel):
    """QR Code Pix de uma cobrança da mensalidade SaaS."""

    id: UUID
    tenant_id: UUID
    amount: Decimal
    status: PlatformChargeStatus
    pix_copy_paste: str
    qr_code_data_uri: str
    expires_at: datetime
    paid_at: datetime | None = None
    created_at: datetime


class SystemMercadoPagoPreapprovalRequest(BaseModel):
    """Link de assinatura recorrente para a clínica pagar a mensalidade."""

    payer_email: EmailStr
    amount: Decimal | None = Field(
        default=None,
        gt=0,
        max_digits=12,
        decimal_places=2,
    )


class SystemMercadoPagoPreapprovalResponse(BaseModel):
    """Assinatura recorrente criada no Mercado Pago do provedor."""

    id: UUID
    status: PaymentPreapprovalStatus
    checkout_url: str | None
    amount: Decimal
    payer_email: str | None
    created_at: datetime
