"""Ciclo de vida dos pagamentos Pix e geração de QR."""

import base64
import io
import logging
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import segno
from app.api.schemas.payments import PublicPaymentResponse
from app.core.config import settings
from app.integrations.mercadopago import MercadoPagoClient, MercadoPagoError
from app.models import (
    Appointment,
    AppointmentStatus,
    Client,
    ClientSubscription,
    ClientSubscriptionStatus,
    PaymentIntent,
    PaymentStatus,
)
from app.modules.payments.mercadopago_service import (
    get_tenant_access_token,
    is_mercadopago_connected,
    webhook_url,
)
from app.modules.payments.providers import (
    PaymentProviderError,
    get_payment_provider,
)
from app.modules.subscriptions.service import period_end
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


def qr_code_data_uri(payload: str) -> str:
    """Gera um PNG do BR Code como data URI (sem serviço externo)."""
    qr = segno.make(payload, error="m")
    buffer = io.BytesIO()
    qr.save(buffer, kind="png", scale=6, border=2)
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def payment_response(payment: PaymentIntent) -> PublicPaymentResponse:
    return PublicPaymentResponse(
        id=payment.id,
        amount=payment.amount,
        status=payment.status,
        provider=payment.provider,
        pix_copy_paste=payment.pix_payload,
        qr_code_data_uri=qr_code_data_uri(payment.pix_payload)
        if payment.pix_payload
        else "",
        expires_at=payment.expires_at,
    )


def _payer_email(client: Client | None, client_id: UUID) -> str:
    if client is not None and client.email and client.email.strip():
        return client.email.strip()
    return f"cliente-{client_id.hex[:12]}@pagamentos.majorstudio.app"


async def _create_mercadopago_pix_intent(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    client_id: UUID,
    amount: Decimal,
    expires_at: datetime,
    appointment_id: UUID | None,
    subscription_id: UUID | None,
    description: str,
    client: MercadoPagoClient | None = None,
) -> PaymentIntent:
    token_data = await get_tenant_access_token(
        session,
        tenant_id,
        client=client,
    )
    if token_data is None:
        raise PaymentProviderError(
            "A clínica ainda não conectou uma conta Mercado Pago para receber Pix."
        )
    access_token, _account = token_data
    payment_id = uuid4()
    customer = await session.get(Client, client_id)
    api = client or MercadoPagoClient()
    try:
        response = await api.create_pix_payment(
            access_token=access_token,
            amount=amount,
            description=description,
            external_reference=payment_id.hex,
            payer_email=_payer_email(customer, client_id),
            notification_url=webhook_url(),
            idempotency_key=payment_id.hex,
            expires_at=expires_at,
        )
    except MercadoPagoError as exc:
        logger.warning(
            "Mercado Pago recusou Pix tenant_id=%s: %s",
            tenant_id,
            exc,
        )
        raise PaymentProviderError(
            "Não foi possível gerar o Pix no Mercado Pago. Tente novamente."
        ) from exc
    external_id = str(response.get("id") or "").strip()
    point = response.get("point_of_interaction")
    tx_data = (
        point.get("transaction_data", {})
        if isinstance(point, dict) and isinstance(point.get("transaction_data"), dict)
        else {}
    )
    qr_code = str(tx_data.get("qr_code") or "").strip()
    if not external_id or not qr_code:
        raise PaymentProviderError(
            "O Mercado Pago não retornou os dados do Pix."
        )
    payment = PaymentIntent(
        id=payment_id,
        tenant_id=tenant_id,
        client_id=client_id,
        appointment_id=appointment_id,
        subscription_id=subscription_id,
        amount=amount,
        status=PaymentStatus.PENDING,
        provider="mercadopago",
        external_id=external_id,
        pix_payload=qr_code,
        expires_at=expires_at,
    )
    session.add(payment)
    return payment


async def create_payment_intent(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    client_id: UUID,
    amount: Decimal,
    expires_at: datetime,
    appointment_id: UUID | None = None,
    subscription_id: UUID | None = None,
    description: str = "Sinal/assinatura Major Studio",
    client: MercadoPagoClient | None = None,
) -> PaymentIntent:
    """Cria a cobrança Pix pendente (commit fica com o chamador).

    Se a clínica conectou Mercado Pago, gera o Pix real na conta dela. Sem
    conexão, usa o provider mock apenas quando ``PAYMENT_PROVIDER=mock``.
    """
    if amount <= 0:
        raise ValueError("amount deve ser positivo")
    if await is_mercadopago_connected(session, tenant_id):
        return await _create_mercadopago_pix_intent(
            session,
            tenant_id=tenant_id,
            client_id=client_id,
            amount=amount,
            expires_at=expires_at,
            appointment_id=appointment_id,
            subscription_id=subscription_id,
            description=description,
            client=client,
        )
    if settings.payment_provider.strip().lower() != "mock":
        raise PaymentProviderError(
            "A clínica ainda não conectou uma conta Mercado Pago para receber Pix."
        )
    reference = appointment_id or subscription_id or uuid4()
    provider = get_payment_provider()
    charge = provider.create_pix_charge(
        amount=amount,
        txid=reference,
        description=description,
    )
    payment = PaymentIntent(
        tenant_id=tenant_id,
        client_id=client_id,
        appointment_id=appointment_id,
        subscription_id=subscription_id,
        amount=amount,
        status=PaymentStatus.PENDING,
        provider=charge.provider,
        pix_payload=charge.payload,
        expires_at=expires_at,
    )
    session.add(payment)
    return payment


async def sync_payment_with_provider(
    session: AsyncSession,
    payment: PaymentIntent,
    *,
    client: MercadoPagoClient | None = None,
) -> bool:
    """Consulta o Mercado Pago e aplica transição em um Pix pendente."""
    if (
        payment.provider != "mercadopago"
        or payment.status != PaymentStatus.PENDING
        or not payment.external_id
    ):
        return False
    api = client or MercadoPagoClient()
    try:
        token_data = await get_tenant_access_token(
            session,
            payment.tenant_id,
            client=api,
        )
        if token_data is None:
            return False
        access_token, _account = token_data
        response = await api.get_payment(
            access_token=access_token,
            payment_id=payment.external_id,
        )
    except MercadoPagoError:
        logger.warning(
            "Falha ao consultar pagamento Mercado Pago tenant_id=%s payment_id=%s",
            payment.tenant_id,
            payment.id,
        )
        return False
    status = str(response.get("status") or "").strip().lower()
    if status == "approved":
        await confirm_payment(session, payment)
        return True
    if status in {"cancelled", "rejected", "expired"}:
        await expire_payment(session, payment)
        return True
    return False


async def get_payment(
    session: AsyncSession,
    payment_id: UUID,
) -> PaymentIntent | None:
    return await session.get(PaymentIntent, payment_id)


async def list_payment_intents(
    session: AsyncSession,
    *,
    status: PaymentStatus | None = None,
    limit: int = 100,
) -> list[tuple[PaymentIntent, str]]:
    """Lista cobranças com o nome do cliente (RLS aplicada na sessão)."""
    query = (
        select(PaymentIntent, Client.full_name)
        .join(Client, Client.id == PaymentIntent.client_id)
        .order_by(PaymentIntent.created_at.desc())
        .limit(limit)
    )
    if status is not None:
        query = query.where(PaymentIntent.status == status)
    rows = (await session.execute(query)).all()
    return [(payment, name) for payment, name in rows]


async def get_payment_for_appointment(
    session: AsyncSession,
    appointment_id: UUID,
) -> PaymentIntent | None:
    return await session.scalar(
        select(PaymentIntent)
        .where(PaymentIntent.appointment_id == appointment_id)
        .order_by(PaymentIntent.created_at.desc())
        .limit(1)
    )


async def get_payment_for_subscription(
    session: AsyncSession,
    subscription_id: UUID,
) -> PaymentIntent | None:
    return await session.scalar(
        select(PaymentIntent)
        .where(PaymentIntent.subscription_id == subscription_id)
        .order_by(PaymentIntent.created_at.desc())
        .limit(1)
    )


def _activate_subscription(
    subscription: ClientSubscription,
    now: datetime,
) -> None:
    subscription.status = ClientSubscriptionStatus.ACTIVE
    subscription.started_at = now
    subscription.current_period_start = now
    subscription.current_period_end = period_end(subscription.plan, now)


async def confirm_payment(
    session: AsyncSession,
    payment: PaymentIntent,
    *,
    now: datetime | None = None,
) -> tuple[Appointment | None, ClientSubscription | None]:
    """Marca pago, confirma o agendamento e ativa a assinatura."""
    moment = now or datetime.now(UTC)
    payment.status = PaymentStatus.PAID
    payment.paid_at = moment

    appointment: Appointment | None = None
    if payment.appointment_id is not None:
        appointment = await session.get(Appointment, payment.appointment_id)
        if (
            appointment is not None
            and appointment.status == AppointmentStatus.PENDING_DEPOSIT
        ):
            appointment.status = AppointmentStatus.CONFIRMED
            appointment.deposit_expires_at = None

    subscription: ClientSubscription | None = None
    if payment.subscription_id is not None:
        subscription = await session.get(
            ClientSubscription,
            payment.subscription_id,
        )
        if (
            subscription is not None
            and subscription.status == ClientSubscriptionStatus.PENDING_PAYMENT
        ):
            _activate_subscription(subscription, moment)
    return appointment, subscription


async def expire_payment(
    session: AsyncSession,
    payment: PaymentIntent,
) -> tuple[Appointment | None, ClientSubscription | None]:
    """Expira a cobrança e libera reserva/assinatura pendentes."""
    payment.status = PaymentStatus.EXPIRED
    appointment: Appointment | None = None
    if payment.appointment_id is not None:
        appointment = await session.get(Appointment, payment.appointment_id)
        if (
            appointment is not None
            and appointment.status == AppointmentStatus.PENDING_DEPOSIT
        ):
            appointment.status = AppointmentStatus.EXPIRED
            appointment.deposit_expires_at = None

    subscription: ClientSubscription | None = None
    if payment.subscription_id is not None:
        subscription = await session.get(
            ClientSubscription,
            payment.subscription_id,
        )
        if (
            subscription is not None
            and subscription.status == ClientSubscriptionStatus.PENDING_PAYMENT
        ):
            subscription.status = ClientSubscriptionStatus.EXPIRED
    return appointment, subscription


async def cancel_pending_payments(
    session: AsyncSession,
    *,
    appointment_id: UUID,
) -> None:
    payments = (
        await session.scalars(
            select(PaymentIntent).where(
                PaymentIntent.appointment_id == appointment_id,
                PaymentIntent.status == PaymentStatus.PENDING,
            )
        )
    ).all()
    for payment in payments:
        payment.status = PaymentStatus.CANCELLED


async def expire_pending_payments(
    session: AsyncSession,
    *,
    appointment_ids: list[UUID],
) -> None:
    if not appointment_ids:
        return
    payments = (
        await session.scalars(
            select(PaymentIntent).where(
                PaymentIntent.appointment_id.in_(appointment_ids),
                PaymentIntent.status == PaymentStatus.PENDING,
            )
        )
    ).all()
    for payment in payments:
        payment.status = PaymentStatus.EXPIRED
