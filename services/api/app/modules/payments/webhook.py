"""Processamento idempotente dos webhooks do Mercado Pago."""

from __future__ import annotations

import calendar
import logging
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from app.core.config import settings
from app.core.crypto import decrypt_text
from app.db.rls import set_tenant_context
from app.integrations.mercadopago import (
    MercadoPagoClient,
    MercadoPagoError,
    MercadoPagoWebhookEvent,
    parse_webhook_event,
    verify_webhook_signature,
)
from app.models import (
    AuditLog,
    ClientSubscription,
    ClientSubscriptionStatus,
    PaymentIntent,
    PaymentPreapproval,
    PaymentPreapprovalScope,
    PaymentPreapprovalStatus,
    PaymentStatus,
    PlatformChargeStatus,
    PlatformPaymentCharge,
    Tenant,
    TenantBilling,
    TenantPayment,
    TenantPaymentAccount,
    TenantPaymentMethod,
)
from app.modules.billing.service import record_tenant_payment
from app.modules.payments.mercadopago_service import (
    get_tenant_access_token,
    map_preapproval_status,
)
from app.modules.payments.service import confirm_payment, expire_payment
from app.modules.subscriptions.service import period_end
from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class WebhookSignatureError(Exception):
    """Assinatura do webhook ausente ou inválida."""


def _add_months(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _billing_today() -> date:
    return datetime.now(ZoneInfo(settings.default_tenant_timezone)).date()


def _next_paid_until(current: date | None, today: date) -> date:
    base = current if current is not None and current >= today else today
    return _add_months(base, 1)


def _payment_method_from_mp(payment: dict[str, Any]) -> TenantPaymentMethod:
    payment_type = str(payment.get("payment_type_id") or "").strip().lower()
    payment_method = str(payment.get("payment_method_id") or "").strip().lower()
    joined = f"{payment_type} {payment_method}"
    if "pix" in joined:
        return TenantPaymentMethod.PIX
    if "credit_card" in joined or "debit_card" in joined:
        return TenantPaymentMethod.CARD
    if "account_money" in joined:
        return TenantPaymentMethod.OTHER
    return TenantPaymentMethod.OTHER


async def _resolve_tenant_by_function(
    session: AsyncSession,
    *,
    function_name: str,
    value: str,
) -> UUID | None:
    if not value:
        return None
    raw = await session.scalar(
        text(f"SELECT public.{function_name}(:value)"),
        {"value": value},
    )
    if raw is None:
        return None
    try:
        return UUID(str(raw))
    except ValueError:
        return None


def _tenant_id_from_reference(external_reference: str) -> UUID | None:
    if not external_reference.startswith("tenant_billing:"):
        return None
    raw = external_reference.split(":", 1)[1].strip()
    try:
        return UUID(hex=raw) if len(raw) == 32 else UUID(raw)
    except ValueError:
        return None


async def _tenant_webhook_secret(
    session: AsyncSession,
    tenant_id: UUID,
) -> str | None:
    account = await session.get(TenantPaymentAccount, tenant_id)
    if account is None or not account.webhook_secret_encrypted:
        return None
    try:
        return decrypt_text(account.webhook_secret_encrypted)
    except ValueError:
        return None


async def _record_platform_payment(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    amount: Decimal,
    method: TenantPaymentMethod,
    external_id: str,
    reference: str,
    notes: str,
) -> bool:
    existing = await session.scalar(
        select(TenantPayment).where(
            TenantPayment.tenant_id == tenant_id,
            TenantPayment.provider == "mercadopago",
            TenantPayment.external_id == external_id,
        )
    )
    if existing is not None:
        return False
    tenant = await session.get(Tenant, tenant_id)
    if tenant is None:
        return False
    billing = await session.get(TenantBilling, tenant_id)
    today = _billing_today()
    paid_until = _next_paid_until(billing.paid_until if billing else None, today)
    payment, _billing = await record_tenant_payment(
        session,
        tenant,
        amount=amount,
        paid_at=today,
        paid_until=paid_until,
        method=method,
        reference=reference,
        notes=notes,
        provider="mercadopago",
        external_id=external_id,
    )
    # Adiciona ao mesmo transaction (não usa record_audit, que faz commit e
    # encerraria o contexto RLS antes de o chamador atualizar a cobrança).
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=None,
            actor_role="SYSTEM",
            action="system.billing.payment_recorded",
            resource_type="tenant_payment",
            resource_id=str(payment.id),
            ip_address=None,
            details={
                "source": "mercadopago_webhook",
                "provider": "mercadopago",
                "external_id": external_id,
                "amount": str(amount),
                "method": method.value,
                "paid_until": paid_until.isoformat(),
            },
        )
    )
    return True


async def _apply_client_subscription_payment(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    subscription_id: UUID,
    payment_id: str,
    amount: Decimal,
) -> bool:
    existing = await session.scalar(
        select(PaymentIntent).where(
            PaymentIntent.tenant_id == tenant_id,
            PaymentIntent.provider == "mercadopago",
            PaymentIntent.external_id == payment_id,
        )
    )
    if existing is not None:
        return False
    subscription = await session.scalar(
        select(ClientSubscription)
        .where(
            ClientSubscription.tenant_id == tenant_id,
            ClientSubscription.id == subscription_id,
        )
        .with_for_update()
    )
    if subscription is None:
        return False
    now = datetime.now(UTC)
    session.add(
        PaymentIntent(
            id=uuid4(),
            tenant_id=tenant_id,
            client_id=subscription.client_id,
            subscription_id=subscription.id,
            amount=amount,
            status=PaymentStatus.PAID,
            provider="mercadopago",
            external_id=payment_id,
            pix_payload="",
            expires_at=now,
            paid_at=now,
        )
    )
    if subscription.status == ClientSubscriptionStatus.PENDING_PAYMENT:
        subscription.status = ClientSubscriptionStatus.ACTIVE
        subscription.started_at = now
        subscription.current_period_start = now
        subscription.current_period_end = period_end(subscription.plan, now)
    elif subscription.status == ClientSubscriptionStatus.ACTIVE:
        next_start = subscription.current_period_end
        subscription.current_period_start = next_start
        subscription.current_period_end = period_end(subscription.plan, next_start)
    await session.flush()
    return True


async def _handle_tenant_payment(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    mp_payment: dict[str, Any],
    mp_id: str,
) -> str:
    status = str(mp_payment.get("status") or "").strip().lower()
    external_reference = str(mp_payment.get("external_reference") or "").strip()
    payment_intent: PaymentIntent | None = None
    try:
        reference_uuid = UUID(hex=external_reference) if len(external_reference) == 32 else None
    except ValueError:
        reference_uuid = None
    conditions = [PaymentIntent.external_id == mp_id]
    if reference_uuid is not None:
        conditions.append(PaymentIntent.id == reference_uuid)
    payment_intent = await session.scalar(
        select(PaymentIntent).where(
            PaymentIntent.tenant_id == tenant_id,
            PaymentIntent.provider == "mercadopago",
            or_(*conditions),
        )
    )
    if payment_intent is not None:
        if payment_intent.status != PaymentStatus.PENDING:
            return "already_processed"
        if status == "approved":
            await confirm_payment(session, payment_intent)
            return "payment_confirmed"
        if status in {"cancelled", "rejected", "expired"}:
            await expire_payment(session, payment_intent)
            return "payment_expired"
        return "payment_pending"

    if status == "approved" and external_reference.startswith("cs:"):
        raw_subscription = external_reference.split(":", 1)[1].strip()
        try:
            subscription_id = UUID(hex=raw_subscription)
        except ValueError:
            return "ignored_unmapped_payment"
        amount = _parse_amount(mp_payment.get("transaction_amount"))
        if amount is None:
            return "ignored_unmapped_payment"
        changed = await _apply_client_subscription_payment(
            session,
            tenant_id=tenant_id,
            subscription_id=subscription_id,
            payment_id=mp_id,
            amount=amount,
        )
        return "client_subscription_paid" if changed else "already_processed"
    return "ignored_unmapped_payment"


def _parse_amount(value: object) -> Decimal | None:
    if value is None:
        return None
    try:
        amount = Decimal(str(value)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None
    return amount if amount > 0 else None


async def _handle_platform_payment(
    session: AsyncSession,
    *,
    mp_payment: dict[str, Any],
    mp_id: str,
    api: MercadoPagoClient,
    platform_token: str,
) -> str:
    status = str(mp_payment.get("status") or "").strip().lower()
    external_reference = str(mp_payment.get("external_reference") or "").strip()
    if external_reference.startswith("pc:"):
        tenant_id = await _resolve_tenant_by_function(
            session,
            function_name="resolve_tenant_id_by_platform_charge",
            value=external_reference,
        )
        if tenant_id is None:
            return "ignored_unmapped_payment"
        await set_tenant_context(session, tenant_id)
        charge = await session.scalar(
            select(PlatformPaymentCharge)
            .where(
                PlatformPaymentCharge.tenant_id == tenant_id,
                PlatformPaymentCharge.external_reference == external_reference,
            )
            .with_for_update()
        )
        if charge is None:
            return "ignored_unmapped_payment"
        charge.external_id = charge.external_id or mp_id
        if charge.status == PlatformChargeStatus.PAID:
            return "already_processed"
        if status == "approved":
            amount = _parse_amount(mp_payment.get("transaction_amount")) or charge.amount
            recorded = await _record_platform_payment(
                session,
                tenant_id,
                amount=amount,
                method=_payment_method_from_mp(mp_payment),
                external_id=mp_id,
                reference=external_reference,
                notes="Mercado Pago Pix - mensalidade Major Studio",
            )
            charge.status = PlatformChargeStatus.PAID
            charge.paid_at = datetime.now(UTC)
            return "platform_charge_paid" if recorded else "already_processed"
        if status == "cancelled":
            charge.status = PlatformChargeStatus.CANCELLED
            return "platform_charge_cancelled"
        if status == "expired":
            charge.status = PlatformChargeStatus.EXPIRED
            return "platform_charge_expired"
        if status == "rejected":
            charge.status = PlatformChargeStatus.FAILED
            return "platform_charge_failed"
        return "platform_charge_pending"

    if external_reference.startswith("tenant_billing:") and status == "approved":
        tenant_id = _tenant_id_from_reference(external_reference)
        if tenant_id is None:
            tenant_id = await _resolve_tenant_by_function(
                session,
                function_name="resolve_tenant_id_by_mercadopago_preapproval",
                value=str(mp_payment.get("preapproval_id") or ""),
            )
        if tenant_id is None:
            return "ignored_unmapped_payment"
        await set_tenant_context(session, tenant_id)
        parsed_amount = _parse_amount(mp_payment.get("transaction_amount"))
        if parsed_amount is None:
            return "ignored_unmapped_payment"
        method = _payment_method_from_mp(mp_payment)
        # Garante o meio de pagamento consultando o pagamento completo.
        try:
            detail = await api.get_payment(
                access_token=platform_token,
                payment_id=mp_id,
            )
            method = _payment_method_from_mp(detail)
        except MercadoPagoError:
            pass
        recorded = await _record_platform_payment(
            session,
            tenant_id,
            amount=parsed_amount,
            method=method,
            external_id=mp_id,
            reference=f"mp:{external_reference}",
            notes="Mercado Pago assinatura - mensalidade Major Studio",
        )
        return "platform_recurring_paid" if recorded else "already_processed"
    return "ignored_unmapped_payment"


async def _update_preapproval_record(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    preapproval_id: str,
    data: dict[str, Any],
) -> str:
    await set_tenant_context(session, tenant_id)
    record = await session.scalar(
        select(PaymentPreapproval).where(
            PaymentPreapproval.tenant_id == tenant_id,
            PaymentPreapproval.external_id == preapproval_id,
        )
    )
    if record is None:
        return "ignored_unmapped_preapproval"
    new_status = map_preapproval_status(data.get("status"))
    record.status = new_status
    checkout_url = str(data.get("init_point") or "").strip()
    if checkout_url:
        record.checkout_url = checkout_url
    if (
        new_status == PaymentPreapprovalStatus.CANCELLED
        and record.scope == PaymentPreapprovalScope.CLIENT_PLAN
        and record.reference_id is not None
    ):
        subscription = await session.get(ClientSubscription, record.reference_id)
        if subscription is not None and subscription.status in (
            ClientSubscriptionStatus.PENDING_PAYMENT,
            ClientSubscriptionStatus.ACTIVE,
        ):
            subscription.status = ClientSubscriptionStatus.CANCELLED
            subscription.cancelled_at = datetime.now(UTC)
    return f"preapproval_{new_status.value.lower()}"


async def _handle_preapproval_webhook(
    session: AsyncSession,
    *,
    tenant_id: UUID | None,
    preapproval_id: str,
    api: MercadoPagoClient,
    token: str | None,
) -> str:
    if not preapproval_id:
        return "ignored_invalid_id"
    used_token = token
    if tenant_id is not None and used_token is None:
        token_data = await get_tenant_access_token(session, tenant_id, client=api)
        if token_data is None:
            return "ignored_no_account"
        used_token, _account = token_data
    if used_token is None:
        used_token = settings.mercado_pago_platform_access_token.strip()
    if not used_token:
        return "ignored_unconfigured"
    data = await api.get_preapproval(
        access_token=used_token,
        preapproval_id=preapproval_id,
    )
    target_tenant = tenant_id
    if target_tenant is None:
        target_tenant = await _resolve_tenant_by_function(
            session,
            function_name="resolve_tenant_id_by_mercadopago_preapproval",
            value=preapproval_id,
        )
        if target_tenant is None:
            target_tenant = _tenant_id_from_reference(
                str(data.get("external_reference") or "")
            )
    if target_tenant is None:
        return "ignored_unmapped_preapproval"
    return await _update_preapproval_record(
        session,
        tenant_id=target_tenant,
        preapproval_id=preapproval_id,
        data=data,
    )


async def _handle_authorized_payment_webhook(
    session: AsyncSession,
    *,
    tenant_id: UUID | None,
    authorized_payment_id: str,
    api: MercadoPagoClient,
    token: str | None,
) -> str:
    if not authorized_payment_id:
        return "ignored_invalid_id"
    used_token = token
    if tenant_id is not None and used_token is None:
        token_data = await get_tenant_access_token(session, tenant_id, client=api)
        if token_data is None:
            return "ignored_no_account"
        used_token, _account = token_data
    if used_token is None:
        used_token = settings.mercado_pago_platform_access_token.strip()
    if not used_token:
        return "ignored_unconfigured"
    data = await api.get_authorized_payment(
        access_token=used_token,
        authorized_payment_id=authorized_payment_id,
    )
    preapproval_id = str(data.get("preapproval_id") or "").strip()
    if not preapproval_id:
        return "ignored_unmapped_preapproval"
    target_tenant = tenant_id
    if target_tenant is None:
        target_tenant = await _resolve_tenant_by_function(
            session,
            function_name="resolve_tenant_id_by_mercadopago_preapproval",
            value=preapproval_id,
        )
        if target_tenant is None:
            target_tenant = _tenant_id_from_reference(
                str(data.get("external_reference") or "")
            )
    if target_tenant is None:
        return "ignored_unmapped_preapproval"
    await set_tenant_context(session, target_tenant)
    record = await session.scalar(
        select(PaymentPreapproval).where(
            PaymentPreapproval.tenant_id == target_tenant,
            PaymentPreapproval.external_id == preapproval_id,
        )
    )
    if record is None:
        return "ignored_unmapped_preapproval"
    payment = data.get("payment")
    payment_dict = payment if isinstance(payment, dict) else {}
    payment_id = str(payment_dict.get("id") or "").strip()
    payment_status = str(payment_dict.get("status") or "").strip().lower()
    if payment_status != "approved" or not payment_id:
        return "authorized_payment_not_paid"
    amount = _parse_amount(data.get("transaction_amount")) or record.amount

    if record.scope == PaymentPreapprovalScope.PLATFORM_BILLING:
        method = TenantPaymentMethod.CARD
        try:
            full_payment = await api.get_payment(
                access_token=used_token,
                payment_id=payment_id,
            )
            method = _payment_method_from_mp(full_payment)
        except MercadoPagoError:
            pass
        recorded = await _record_platform_payment(
            session,
            target_tenant,
            amount=amount,
            method=method,
            external_id=payment_id,
            reference=f"mp:{preapproval_id}",
            notes="Mercado Pago assinatura - mensalidade Major Studio",
        )
        return "platform_recurring_paid" if recorded else "already_processed"

    if record.reference_id is None:
        return "ignored_unmapped_subscription"
    changed = await _apply_client_subscription_payment(
        session,
        tenant_id=target_tenant,
        subscription_id=record.reference_id,
        payment_id=payment_id,
        amount=amount,
    )
    return "client_subscription_paid" if changed else "already_processed"


async def sync_platform_charge(
    session: AsyncSession,
    charge: PlatformPaymentCharge,
    *,
    client: MercadoPagoClient | None = None,
) -> bool:
    """Reconcilia uma cobrança Pix SaaS pendente consultando o Mercado Pago."""
    if charge.status != PlatformChargeStatus.PENDING or not charge.external_id:
        return False
    token = settings.mercado_pago_platform_access_token.strip()
    if not token:
        return False
    api = client or MercadoPagoClient()
    try:
        mp_payment = await api.get_payment(
            access_token=token,
            payment_id=charge.external_id,
        )
    except MercadoPagoError:
        return False
    previous = charge.status
    await _handle_platform_payment(
        session,
        mp_payment=mp_payment,
        mp_id=charge.external_id,
        api=api,
        platform_token=token,
    )
    refreshed = await session.get(PlatformPaymentCharge, charge.id)
    return refreshed is not None and refreshed.status != previous


async def process_webhook(
    session: AsyncSession,
    *,
    payload: dict[str, Any],
    data_id: str,
    x_signature: str,
    x_request_id: str,
    client: MercadoPagoClient | None = None,
) -> str:
    """Valida assinatura e processa um evento do Mercado Pago."""
    event: MercadoPagoWebhookEvent | None = parse_webhook_event(payload)
    if event is None:
        return "ignored_invalid_event"
    api = client or MercadoPagoClient()
    tenant_by_user = await _resolve_tenant_by_function(
        session,
        function_name="resolve_tenant_id_by_mercadopago_user",
        value=event.user_id or "",
    )
    tenant_secret: str | None = None
    if tenant_by_user is not None:
        await set_tenant_context(session, tenant_by_user)
        tenant_secret = await _tenant_webhook_secret(session, tenant_by_user)
    secret = tenant_secret or settings.mercado_pago_webhook_secret.strip()
    signed_data_id = data_id or event.data_id
    if not verify_webhook_signature(
        x_signature=x_signature,
        x_request_id=x_request_id,
        data_id=signed_data_id,
        secret=secret,
    ):
        raise WebhookSignatureError("Assinatura inválida")

    if event.type == "payment":
        if tenant_by_user is not None:
            token_data = await get_tenant_access_token(
                session,
                tenant_by_user,
                client=api,
            )
            if token_data is None:
                return "ignored_no_account"
            token, _account = token_data
            mp_payment = await api.get_payment(
                access_token=token,
                payment_id=event.data_id,
            )
            return await _handle_tenant_payment(
                session,
                tenant_id=tenant_by_user,
                mp_payment=mp_payment,
                mp_id=event.data_id,
            )
        platform_token = settings.mercado_pago_platform_access_token.strip()
        if not platform_token:
            return "ignored_unconfigured"
        mp_payment = await api.get_payment(
            access_token=platform_token,
            payment_id=event.data_id,
        )
        return await _handle_platform_payment(
            session,
            mp_payment=mp_payment,
            mp_id=event.data_id,
            api=api,
            platform_token=platform_token,
        )

    if event.type == "subscription_preapproval":
        return await _handle_preapproval_webhook(
            session,
            tenant_id=tenant_by_user,
            preapproval_id=event.data_id,
            api=api,
            token=None,
        )

    if event.type == "subscription_authorized_payment":
        return await _handle_authorized_payment_webhook(
            session,
            tenant_id=tenant_by_user,
            authorized_payment_id=event.data_id,
            api=api,
            token=None,
        )

    return "ignored_event_type"
