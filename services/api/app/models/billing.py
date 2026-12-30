"""Mensalidade SaaS da clínica com o provedor e histórico de pagamentos."""

import enum
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TenantBillingStatus(enum.StrEnum):
    """Situação do acesso do tenant conforme a mensalidade."""

    ACTIVE = "ACTIVE"
    PAST_DUE = "PAST_DUE"
    BLOCKED = "BLOCKED"
    CANCELED = "CANCELED"


class TenantPaymentMethod(enum.StrEnum):
    """Forma de pagamento aceita para a mensalidade do provedor."""

    PIX = "PIX"
    BOLETO = "BOLETO"
    CARD = "CARD"
    TRANSFER = "TRANSFER"
    CASH = "CASH"
    OTHER = "OTHER"


class TenantBilling(Base):
    """Configuração e situação de cobrança recorrente de um tenant."""

    __tablename__ = "tenant_billing"
    __table_args__ = (
        CheckConstraint(
            "monthly_price >= 0",
            name="ck_tenant_billing_monthly_price",
        ),
        CheckConstraint(
            "due_day BETWEEN 1 AND 31",
            name="ck_tenant_billing_due_day",
        ),
        CheckConstraint(
            "grace_days BETWEEN 0 AND 120",
            name="ck_tenant_billing_grace_days",
        ),
        CheckConstraint(
            "closing_day IS NULL OR closing_day BETWEEN 1 AND 31",
            name="ck_tenant_billing_closing_day",
        ),
        CheckConstraint(
            "contract_started_on IS NULL OR contract_ends_on IS NULL "
            "OR contract_ends_on >= contract_started_on",
            name="ck_tenant_billing_contract_dates",
        ),
    )

    tenant_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        primary_key=True,
    )
    plan_name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
        default="",
        server_default=text("''"),
    )
    monthly_price: Mapped[Decimal] = mapped_column(
        Numeric(12, 2),
        nullable=False,
        default=Decimal("0.00"),
        server_default=text("0"),
    )
    due_day: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        server_default=text("5"),
    )
    grace_days: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=5,
        server_default=text("5"),
    )
    paid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    closing_day: Mapped[int | None] = mapped_column(Integer, nullable=True)
    access_override_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_started_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    contract_ends_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[TenantBillingStatus] = mapped_column(
        Enum(
            TenantBillingStatus,
            name="tenant_billing_status",
            native_enum=True,
        ),
        nullable=False,
        default=TenantBillingStatus.ACTIVE,
        server_default=text("'ACTIVE'"),
    )
    blocked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    blocked_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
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


class TenantPayment(Base):
    """Pagamento registrado da mensalidade SaaS de um tenant."""

    __tablename__ = "tenant_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_tenant_payments_amount"),
        CheckConstraint(
            "method IN ('PIX', 'BOLETO', 'CARD', 'TRANSFER', 'CASH', 'OTHER')",
            name="ck_tenant_payments_method",
        ),
        Index(
            "ix_tenant_payments_tenant_paid_at",
            "tenant_id",
            "paid_at",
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
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    paid_at: Mapped[date] = mapped_column(Date, nullable=False)
    method: Mapped[str] = mapped_column(String(20), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(30), nullable=True)
    external_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reference: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
