"""Regras de conexão Mercado Pago, assinaturas e cobranças do provedor."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4

from app.core.config import settings
from app.core.crypto import decrypt_text, encrypt_text
from app.core.redis import tenant_key
from app.integrations.mercadopago import (
    MercadoPagoClient,
    MercadoPagoError,
    build_oauth_authorization_url,
    oauth_redirect_uri,
)
from app.models import (
    BillingCycle,
    ClientSubscription,
    MercadoPagoAccountStatus,
    MercadoPagoConnectionType,
    PaymentPreapproval,
    PaymentPreapprovalScope,
    PaymentPreapprovalStatus,
    PlatformChargeStatus,
    PlatformPaymentCharge,
    Tenant,
    TenantBilling,
    TenantPaymentAccount,
    User,
    UserRole,
)
from redis.asyncio import Redis
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

OAUTH_STATE_TTL_SECONDS = 10 * 60
_PLATFORM_PAYER_FALLBACK = "financeiro@majorstudio.app"


class MercadoPagoNotConfiguredError(Exception):
    """A aplicação/plataforma ainda não tem credenciais do Mercado Pago."""


class MercadoPagoNotConnectedError(Exception):
    """A clínica ainda não conectou uma conta Mercado Pago."""


class MercadoPagoAccountConflictError(Exception):
    """A conta Mercado Pago já está conectada em outra clínica."""


class MercadoPagoOAuthStateError(Exception):
    """State OAuth inválido, expirado ou já utilizado."""


class MercadoPagoValidationError(Exception):
    """Dados inválidos para uma operação Mercado Pago."""


def oauth_configured() -> bool:
    """Indica se client_id/client_secret da aplicação estão presentes."""
    return bool(
        settings.mercado_pago_client_id.strip()
        and settings.mercado_pago_client_secret.strip()
    )


def platform_configured() -> bool:
    """Indica se o token da conta do provedor está configurado."""
    return bool(settings.mercado_pago_platform_access_token.strip())


def webhook_secret_configured() -> bool:
    return bool(settings.mercado_pago_webhook_secret.strip())


def webhook_url() -> str:
    base = settings.public_booking_base_url.rstrip("/")
    return f"{base}/api/v1/payments/mercadopago/webhook"


def _encrypt(value: str) -> str:
    return encrypt_text(value)


def _decrypt(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return decrypt_text(value)
    except ValueError:
        return None


def _normalize_amount(value: Decimal) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise MercadoPagoValidationError("Valor inválido")
    try:
        normalized = value.quantize(Decimal("0.01"))
    except InvalidOperation as exc:
        raise MercadoPagoValidationError("Valor inválido") from exc
    if normalized <= 0:
        raise MercadoPagoValidationError("O valor deve ser maior que zero")
    return normalized


def map_preapproval_status(value: object) -> PaymentPreapprovalStatus:
    normalized = str(value or "").strip().lower()
    if normalized in {"authorized", "active"}:
        return PaymentPreapprovalStatus.AUTHORIZED
    if normalized == "paused":
        return PaymentPreapprovalStatus.PAUSED
    if normalized in {"cancelled", "canceled"}:
        return PaymentPreapprovalStatus.CANCELLED
    return PaymentPreapprovalStatus.PENDING


async def get_payment_account(
    session: AsyncSession,
    tenant_id: UUID,
) -> TenantPaymentAccount | None:
    return await session.get(TenantPaymentAccount, tenant_id)


async def is_mercadopago_connected(
    session: AsyncSession,
    tenant_id: UUID,
) -> bool:
    account = await get_payment_account(session, tenant_id)
    return bool(
        account is not None
        and account.status == MercadoPagoAccountStatus.CONNECTED
        and account.access_token_encrypted
    )


async def get_tenant_access_token(
    session: AsyncSession,
    tenant_id: UUID,
    *,
    client: MercadoPagoClient | None = None,
) -> tuple[str, TenantPaymentAccount] | None:
    """Devolve token válido da clínica, renovando via refresh_token se preciso."""
    account = await get_payment_account(session, tenant_id)
    if (
        account is None
        or account.status != MercadoPagoAccountStatus.CONNECTED
        or not account.access_token_encrypted
    ):
        return None
    token = _decrypt(account.access_token_encrypted)
    if not token:
        return None
    now = datetime.now(UTC)
    margin = timedelta(seconds=settings.mercado_pago_token_refresh_margin_seconds)
    if account.token_expires_at is not None and account.token_expires_at <= now + margin:
        refresh = _decrypt(account.refresh_token_encrypted)
        if not refresh:
            account.status = MercadoPagoAccountStatus.ERROR
            account.last_error = "Token do Mercado Pago expirado. Conecte novamente."
            await session.flush()
            raise MercadoPagoError(
                "Sua conexão com o Mercado Pago expirou. Conecte a conta novamente."
            )
        api = client or MercadoPagoClient()
        try:
            response = await api.refresh_oauth_token(refresh_token=refresh)
        except MercadoPagoError as exc:
            account.status = MercadoPagoAccountStatus.ERROR
            account.last_error = str(exc)[:500]
            await session.flush()
            raise
        new_token = str(response.get("access_token") or "").strip()
        if not new_token:
            raise MercadoPagoError("Mercado Pago não retornou um token renovado.")
        account.access_token_encrypted = _encrypt(new_token)
        new_refresh = str(response.get("refresh_token") or "").strip()
        if new_refresh:
            account.refresh_token_encrypted = _encrypt(new_refresh)
        expires_in = response.get("expires_in")
        if isinstance(expires_in, (int, float, str)):
            try:
                account.token_expires_at = now + timedelta(seconds=int(expires_in))
            except (TypeError, ValueError):
                account.token_expires_at = None
        else:
            account.token_expires_at = None
        account.status = MercadoPagoAccountStatus.CONNECTED
        account.last_error = None
        await session.flush()
        token = new_token
    return token, account


def _state_signature(tenant_id: UUID, nonce: str) -> str:
    message = f"{tenant_id.hex}:{nonce}".encode()
    return hmac.new(
        settings.internal_api_token.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()[:32]


def _build_state(tenant_id: UUID, nonce: str) -> str:
    payload = f"{tenant_id.hex}:{nonce}:{_state_signature(tenant_id, nonce)}"
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _parse_state(state: str) -> tuple[UUID, str] | None:
    try:
        decoded = base64.urlsafe_b64decode(state.encode("ascii")).decode("utf-8")
        tenant_hex, nonce, signature = decoded.split(":", 2)
        tenant_id = UUID(hex=tenant_hex)
    except (ValueError, UnicodeError):
        return None
    expected = _state_signature(tenant_id, nonce)
    if not hmac.compare_digest(signature, expected):
        return None
    return tenant_id, nonce


async def create_oauth_authorization_url(
    redis: Redis,
    *,
    tenant_id: UUID,
    user_id: UUID,
) -> tuple[str, int]:
    """Cria state assinado + registro Redis tenant-scoped e devolve a URL."""
    if not oauth_configured():
        raise MercadoPagoNotConfiguredError(
            "A conexão OAuth com o Mercado Pago ainda não foi configurada."
        )
    nonce = secrets.token_urlsafe(24)
    state = _build_state(tenant_id, nonce)
    key = tenant_key(tenant_id, "payments", "mp", "oauth", nonce)
    await redis.set(key, str(user_id), ex=OAUTH_STATE_TTL_SECONDS)
    url = build_oauth_authorization_url(state=state)
    return url, OAUTH_STATE_TTL_SECONDS


async def consume_oauth_state(
    redis: Redis,
    *,
    state: str,
) -> tuple[UUID, UUID]:
    parsed = _parse_state(state)
    if parsed is None:
        raise MercadoPagoOAuthStateError("Estado OAuth inválido.")
    tenant_id, nonce = parsed
    key = tenant_key(tenant_id, "payments", "mp", "oauth", nonce)
    raw = await redis.get(key)
    await redis.delete(key)
    if not raw:
        raise MercadoPagoOAuthStateError("Estado OAuth expirado ou já utilizado.")
    value = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
    try:
        return tenant_id, UUID(value)
    except ValueError as exc:
        raise MercadoPagoOAuthStateError("Estado OAuth inválido.") from exc


async def _ensure_account_available(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    mp_user_id: str,
) -> None:
    # A RLS esconde contas de outros tenants; a função SECURITY DEFINER
    # devolve apenas o tenant dono do mp_user_id para detectar conflito.
    raw = await session.scalar(
        text("SELECT public.resolve_tenant_id_by_mercadopago_user(:value)"),
        {"value": mp_user_id},
    )
    existing_tenant = UUID(str(raw)) if raw is not None else None
    if existing_tenant is not None and existing_tenant != tenant_id:
        raise MercadoPagoAccountConflictError(
            "Esta conta Mercado Pago já está conectada em outra clínica."
        )


async def _upsert_account(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID | None,
    mp_user_id: str,
    access_token: str,
    refresh_token: str | None,
    token_expires_at: datetime | None,
    connection_type: MercadoPagoConnectionType,
    webhook_secret: str | None = None,
) -> TenantPaymentAccount:
    await _ensure_account_available(
        session,
        tenant_id=tenant_id,
        mp_user_id=mp_user_id,
    )
    account = await get_payment_account(session, tenant_id)
    if account is None:
        account = TenantPaymentAccount(tenant_id=tenant_id)
        session.add(account)
    account.provider = "mercadopago"
    account.status = MercadoPagoAccountStatus.CONNECTED
    account.connection_type = connection_type
    account.mp_user_id = mp_user_id
    account.access_token_encrypted = _encrypt(access_token)
    account.refresh_token_encrypted = (
        _encrypt(refresh_token) if refresh_token else None
    )
    account.token_expires_at = token_expires_at
    account.webhook_secret_encrypted = (
        _encrypt(webhook_secret) if webhook_secret else None
    )
    account.connected_at = datetime.now(UTC)
    account.connected_by = user_id
    account.last_error = None
    try:
        await session.flush()
    except IntegrityError as exc:
        await session.rollback()
        raise MercadoPagoAccountConflictError(
            "Esta conta Mercado Pago já está conectada em outra clínica."
        ) from exc
    return account


async def complete_oauth_connection(
    session: AsyncSession,
    redis: Redis,
    *,
    code: str,
    state: str,
    client: MercadoPagoClient | None = None,
) -> TenantPaymentAccount:
    """Troca o code OAuth e grava os tokens cifrados da clínica."""
    tenant_id, user_id = await consume_oauth_state(redis, state=state)
    # Reaplica o RLS do tenant antes de qualquer leitura/escrita.
    from app.db.rls import set_tenant_context

    await set_tenant_context(session, tenant_id)
    api = client or MercadoPagoClient()
    response = await api.exchange_oauth_code(
        code=code,
        redirect_uri=oauth_redirect_uri(),
    )
    access_token = str(response.get("access_token") or "").strip()
    if not access_token:
        raise MercadoPagoError("Mercado Pago não retornou o access_token.")
    refresh_token = str(response.get("refresh_token") or "").strip() or None
    expiry = None
    expires_in = response.get("expires_in")
    if isinstance(expires_in, (int, float, str)):
        try:
            expiry = datetime.now(UTC) + timedelta(seconds=int(expires_in))
        except (TypeError, ValueError):
            expiry = None
    mp_user_id = str(response.get("user_id") or "").strip()
    if not mp_user_id:
        me = await api.get_me(access_token)
        mp_user_id = str(me.get("id") or "").strip()
    if not mp_user_id:
        raise MercadoPagoError("Não foi possível identificar a conta Mercado Pago.")
    return await _upsert_account(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        mp_user_id=mp_user_id,
        access_token=access_token,
        refresh_token=refresh_token,
        token_expires_at=expiry,
        connection_type=MercadoPagoConnectionType.OAUTH,
    )


async def connect_with_access_token(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    user_id: UUID,
    access_token: str,
    webhook_secret: str | None = None,
    client: MercadoPagoClient | None = None,
) -> TenantPaymentAccount:
    """Conexão manual por access token (útil para testes e contas próprias)."""
    token = access_token.strip()
    if len(token) < 20:
        raise MercadoPagoValidationError("Access token inválido.")
    api = client or MercadoPagoClient()
    me = await api.get_me(token)
    mp_user_id = str(me.get("id") or "").strip()
    if not mp_user_id:
        raise MercadoPagoError("Não foi possível identificar a conta Mercado Pago.")
    secret = (webhook_secret or "").strip() or None
    return await _upsert_account(
        session,
        tenant_id=tenant_id,
        user_id=user_id,
        mp_user_id=mp_user_id,
        access_token=token,
        refresh_token=None,
        token_expires_at=None,
        connection_type=MercadoPagoConnectionType.MANUAL,
        webhook_secret=secret,
    )


async def disconnect_account(
    session: AsyncSession,
    tenant_id: UUID,
) -> TenantPaymentAccount:
    account = await get_payment_account(session, tenant_id)
    if account is None:
        account = TenantPaymentAccount(tenant_id=tenant_id)
        session.add(account)
    account.status = MercadoPagoAccountStatus.DISCONNECTED
    account.connection_type = None
    account.mp_user_id = None
    account.access_token_encrypted = None
    account.refresh_token_encrypted = None
    account.token_expires_at = None
    account.webhook_secret_encrypted = None
    account.last_error = None
    await session.flush()
    return account


async def create_client_subscription_preapproval(
    session: AsyncSession,
    *,
    tenant: Tenant,
    subscription: ClientSubscription,
    payer_email: str,
    back_url: str,
    client: MercadoPagoClient | None = None,
) -> PaymentPreapproval:
    """Cria assinatura recorrente no Mercado Pago da própria clínica."""
    token_data = await get_tenant_access_token(session, tenant.id, client=client)
    if token_data is None:
        raise MercadoPagoNotConnectedError(
            "A clínica ainda não conectou o Mercado Pago."
        )
    access_token, _account = token_data
    plan = subscription.plan
    if plan.price <= 0:
        raise MercadoPagoValidationError("Plano sem valor recorrente.")
    frequency = 3 if plan.billing_cycle == BillingCycle.QUARTERLY else 1
    reason = f"Plano {plan.name} - {tenant.name}"[:60]
    external_reference = f"cs:{subscription.id.hex}"
    api = client or MercadoPagoClient()
    response = await api.create_preapproval(
        access_token=access_token,
        reason=reason,
        external_reference=external_reference,
        payer_email=payer_email,
        amount=plan.price,
        frequency_months=frequency,
        back_url=back_url,
        start_date=datetime.now(UTC),
    )
    external_id = str(response.get("id") or "").strip()
    checkout_url = str(
        response.get("init_point") or response.get("sandbox_init_point") or ""
    ).strip()
    if not external_id or not checkout_url:
        raise MercadoPagoError(
            "Mercado Pago não retornou o link de assinatura."
        )
    record = PaymentPreapproval(
        tenant_id=tenant.id,
        scope=PaymentPreapprovalScope.CLIENT_PLAN,
        reference_id=subscription.id,
        provider="mercadopago",
        external_id=external_id,
        status=map_preapproval_status(response.get("status")),
        checkout_url=checkout_url,
        amount=plan.price,
        frequency_months=frequency,
        payer_email=payer_email,
        external_reference=external_reference,
    )
    session.add(record)
    await session.flush()
    return record


async def create_platform_preapproval(
    session: AsyncSession,
    *,
    tenant: Tenant,
    billing: TenantBilling,
    payer_email: str,
    back_url: str,
    created_by: UUID | None = None,
    amount: Decimal | None = None,
    client: MercadoPagoClient | None = None,
) -> PaymentPreapproval:
    """Cria assinatura recorrente da mensalidade SaaS na conta do provedor."""
    token = settings.mercado_pago_platform_access_token.strip()
    if not token:
        raise MercadoPagoNotConfiguredError(
            "Configure o access token da conta Mercado Pago do provedor."
        )
    effective_amount = _normalize_amount(amount if amount is not None else billing.monthly_price)
    plan_label = billing.plan_name.strip() or "Mensalidade"
    reason = f"{plan_label} - Major Studio"[:60]
    external_reference = f"tenant_billing:{tenant.id.hex}"
    api = client or MercadoPagoClient()
    response = await api.create_preapproval(
        access_token=token,
        reason=reason,
        external_reference=external_reference,
        payer_email=payer_email,
        amount=effective_amount,
        frequency_months=1,
        back_url=back_url,
        start_date=datetime.now(UTC),
    )
    external_id = str(response.get("id") or "").strip()
    checkout_url = str(
        response.get("init_point") or response.get("sandbox_init_point") or ""
    ).strip()
    if not external_id or not checkout_url:
        raise MercadoPagoError(
            "Mercado Pago não retornou o link da assinatura."
        )
    record = PaymentPreapproval(
        tenant_id=tenant.id,
        scope=PaymentPreapprovalScope.PLATFORM_BILLING,
        reference_id=None,
        provider="mercadopago",
        external_id=external_id,
        status=map_preapproval_status(response.get("status")),
        checkout_url=checkout_url,
        amount=effective_amount,
        frequency_months=1,
        payer_email=payer_email,
        external_reference=external_reference,
        created_by=created_by,
    )
    session.add(record)
    await session.flush()
    return record


async def _platform_payer_email(
    session: AsyncSession,
    tenant_id: UUID,
) -> str:
    owner_email = await session.scalar(
        select(User.email)
        .where(User.tenant_id == tenant_id, User.role == UserRole.OWNER)
        .order_by(User.created_at)
        .limit(1)
    )
    return str(owner_email or _PLATFORM_PAYER_FALLBACK)


async def create_platform_pix_charge(
    session: AsyncSession,
    *,
    tenant: Tenant,
    amount: Decimal,
    description: str,
    created_by: UUID | None = None,
    expires_minutes: int = 30,
    client: MercadoPagoClient | None = None,
) -> tuple[PlatformPaymentCharge, str]:
    """Gera Pix avulso da mensalidade SaaS na conta do provedor."""
    token = settings.mercado_pago_platform_access_token.strip()
    if not token:
        raise MercadoPagoNotConfiguredError(
            "Configure o access token da conta Mercado Pago do provedor."
        )
    normalized = _normalize_amount(amount)
    expires_at = datetime.now(UTC) + timedelta(minutes=max(5, expires_minutes))
    charge_id = uuid4()
    external_reference = f"pc:{charge_id.hex}"
    api = client or MercadoPagoClient()
    payer_email = await _platform_payer_email(session, tenant.id)
    response = await api.create_pix_payment(
        access_token=token,
        amount=normalized,
        description=description[:255],
        external_reference=external_reference,
        payer_email=payer_email,
        notification_url=webhook_url(),
        idempotency_key=charge_id.hex,
        expires_at=expires_at,
    )
    external_id = str(response.get("id") or "").strip()
    tx_data = (
        response.get("point_of_interaction", {}).get("transaction_data", {})
        if isinstance(response.get("point_of_interaction"), dict)
        else {}
    )
    qr_code = str(tx_data.get("qr_code") or "").strip() if isinstance(tx_data, dict) else ""
    ticket_url = (
        str(tx_data.get("ticket_url") or "").strip() if isinstance(tx_data, dict) else ""
    )
    if not external_id or not qr_code:
        raise MercadoPagoError("Mercado Pago não retornou o QR Code do Pix.")
    charge = PlatformPaymentCharge(
        id=charge_id,
        tenant_id=tenant.id,
        provider="mercadopago",
        kind="PIX",
        status=PlatformChargeStatus.PENDING,
        amount=normalized,
        description=description[:255],
        external_reference=external_reference,
        external_id=external_id,
        pix_payload=qr_code,
        checkout_url=ticket_url or None,
        expires_at=expires_at,
        created_by=created_by,
    )
    session.add(charge)
    await session.flush()
    return charge, qr_code
