"""Conexões Mercado Pago por clínica, assinaturas e cobranças do provedor."""

import enum
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MercadoPagoAccountStatus(enum.StrEnum):
    """Estado da conexão da clínica com o Mercado Pago."""

    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    ERROR = "ERROR"


class MercadoPagoConnectionType(enum.StrEnum):
    """Como a conta Mercado Pago foi conectada."""

    OAUTH = "OAUTH"
    MANUAL = "MANUAL"


class PaymentPreapprovalScope(enum.StrEnum):
    """Origem da assinatura recorrente no Mercado Pago."""

    CLIENT_PLAN = "CLIENT_PLAN"
    PLATFORM_BILLING = "PLATFORM_BILLING"


class PaymentPreapprovalStatus(enum.StrEnum):
    """Status de uma assinatura (preapproval) no Mercado Pago."""

    PENDING = "PENDING"
    AUTHORIZED = "AUTHORIZED"
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"


class PlatformChargeStatus(enum.StrEnum):
    """Status de uma cobrança Pix avulsa da mensalidade SaaS."""

    PENDING = "PENDING"
    PAID = "PAID"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"


class TenantPaymentAccount(Base):
    """Conta Mercado Pago conectada por uma clínica (tokens cifrados)."""

    __tablename__ = "tenant_payment_accounts"
    __table_args__ = (
        UniqueConstraint(
            "mp_user_id",
            name="uq_tenant_payment_accounts_mp_user_id",
        ),
        CheckConstraint(
            "status <> 'CONNECTED' OR "
            "(mp_user_id IS NOT NULL AND access_token_encrypted IS NOT NULL)",
            name="ck_tenant_payment_accounts_connected_fields",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    provider: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="mercadopago",
        server_default=text("'mercadopago'"),
    )
    status: Mapped[MercadoPagoAccountStatus] = mapped_column(
        Enum(
            MercadoPagoAccountStatus,
            name="mp_account_status",
            native_enum=False,
            length=20,
        ),
        nullable=False,
        default=MercadoPagoAccountStatus.DISCONNECTED,
        server_default=text("'DISCONNECTED'"),
    )
    connection_type: Mapped[MercadoPagoConnectionType | None] = mapped_column(
        Enum(
            MercadoPagoConnectionType,
            name="mp_connection_type",
            native_enum=False,
            length=20,
        ),
        nullable=True,
    )
    mp_user_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    access_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    webhook_secret_encrypted: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    connected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    connected_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class PaymentPreapproval(Base):
    """Assinatura recorrente criada no Mercado Pago (cliente ou mensalidade)."""

    __tablename__ = "payment_preapprovals"
    __table_args__ = (
        UniqueConstraint(
            "external_id",
            name="uq_payment_preapprovals_external_id",
        ),
        CheckConstraint("amount > 0", name="ck_payment_preapprovals_amount"),
        CheckConstraint(
            "frequency_months BETWEEN 1 AND 12",
            name="ck_payment_preapprovals_frequency",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scope: Mapped[PaymentPreapprovalScope] = mapped_column(
        Enum(
            PaymentPreapprovalScope,
            name="payment_preapproval_scope",
            native_enum=False,
            length=24,
        ),
        nullable=False,
    )
    reference_id: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=True,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="mercadopago",
        server_default=text("'mercadopago'"),
    )
    external_id: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[PaymentPreapprovalStatus] = mapped_column(
        Enum(
            PaymentPreapprovalStatus,
            name="payment_preapproval_status",
            native_enum=False,
            length=20,
        ),
        nullable=False,
        default=PaymentPreapprovalStatus.PENDING,
        server_default=text("'PENDING'"),
    )
    checkout_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    frequency_months: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    payer_email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    external_reference: Mapped[str] = mapped_column(String(100), nullable=False)
    created_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


class PlatformPaymentCharge(Base):
    """Cobrança Pix avulsa do provedor para a mensalidade de uma clínica."""

    __tablename__ = "platform_payment_charges"
    __table_args__ = (
        UniqueConstraint(
            "external_reference",
            name="uq_platform_payment_charges_external_reference",
        ),
        UniqueConstraint(
            "external_id",
            name="uq_platform_payment_charges_external_id",
        ),
        CheckConstraint("amount > 0", name="ck_platform_payment_charges_amount"),
        CheckConstraint(
            "kind IN ('PIX')",
            name="ck_platform_payment_charges_kind",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
        server_default=text("gen_random_uuid()"),
    )
    tenant_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="mercadopago",
        server_default=text("'mercadopago'"),
    )
    kind: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="PIX",
        server_default=text("'PIX'"),
    )
    status: Mapped[PlatformChargeStatus] = mapped_column(
        Enum(
            PlatformChargeStatus,
            name="platform_charge_status",
            native_enum=False,
            length=20,
        ),
        nullable=False,
        default=PlatformChargeStatus.PENDING,
        server_default=text("'PENDING'"),
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    external_reference: Mapped[str] = mapped_column(String(64), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pix_payload: Mapped[str | None] = mapped_column(Text, nullable=True)
    checkout_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_by: Mapped[UUID | None] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
