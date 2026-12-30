"""Conexão WhatsApp Business por tenant (modelo Tech Provider)."""

import logging
import threading
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.crypto import decrypt_text, encrypt_text
from app.core.whatsapp import WhatsAppCredentials
from app.integrations.meta_whatsapp import (
    MetaWhatsAppError,
    exchange_code_for_token,
    fetch_phone_details,
    register_phone_number,
    revoke_access_token,
    subscribe_app_to_waba,
    unsubscribe_app_from_waba,
)
from app.models import (
    TenantWhatsAppAccount,
    WhatsAppConnectionStatus,
    WhatsAppRegistrationStatus,
)

logger = logging.getLogger(__name__)

# Versão em memória da conexão por tenant. Fluxos de envio que guardam
# credenciais decifradas recebem esta versão; ao desconectar/reconectar a
# versão muda e o token em cache deixa de ser utilizável imediatamente.
_credential_versions: dict[UUID, int] = {}
_credential_versions_lock = threading.Lock()


class WhatsAppAlreadyConnectedError(Exception):
    """Número já vinculado a outra clínica."""


class WhatsAppConnectionNotFoundError(Exception):
    """Clínica ainda não possui conexão WhatsApp."""


class _TenantWhatsAppCredentials(WhatsAppCredentials):
    """Credenciais que se invalidam quando a conexão do tenant muda."""

    _tenant_id: UUID
    _token: str
    _version: int
    _session: AsyncSession | None

    def __init__(
        self,
        *,
        tenant_id: UUID,
        phone_number_id: str,
        access_token: str,
        version: int,
        session: AsyncSession | None = None,
    ) -> None:
        object.__setattr__(self, "phone_number_id", phone_number_id)
        object.__setattr__(self, "_tenant_id", tenant_id)
        object.__setattr__(self, "_token", access_token)
        object.__setattr__(self, "_version", version)
        object.__setattr__(self, "_session", session)

    @property
    def access_token(self) -> str:
        if _current_credential_version(self._tenant_id) != self._version:
            return ""
        return self._token

    async def validate(self) -> bool:
        """Revalida no banco antes de cada envio (vale entre processos).

        O endpoint de desconexão pode rodar em outro processo (API vs worker).
        Por isso, além da versão em memória, conferimos o estado atual da
        conta: precisa continuar CONNECTED, com o mesmo número e o mesmo token.
        """
        if _current_credential_version(self._tenant_id) != self._version:
            return False
        if self._session is None:
            return True
        try:
            account = await self._session.scalar(
                select(TenantWhatsAppAccount)
                .where(TenantWhatsAppAccount.tenant_id == self._tenant_id)
                .execution_options(populate_existing=True)
            )
        except Exception:
            return False
        if (
            account is None
            or account.status is not WhatsAppConnectionStatus.CONNECTED
            or not account.phone_number_id
            or not account.access_token_encrypted
            or account.phone_number_id != self.phone_number_id
        ):
            return False
        try:
            return decrypt_text(account.access_token_encrypted) == self._token
        except ValueError:
            return False


def _current_credential_version(tenant_id: UUID) -> int:
    with _credential_versions_lock:
        return _credential_versions.get(tenant_id, 0)


def invalidate_tenant_credentials(tenant_id: UUID) -> None:
    """Invalida credenciais já entregues a fluxos em andamento."""
    with _credential_versions_lock:
        _credential_versions[tenant_id] = (
            _credential_versions.get(tenant_id, 0) + 1
        )


def test_connection_enabled() -> bool:
    """Conexão com número de teste Meta: homologação/dev apenas."""
    return (
        settings.whatsapp_test_number_enabled
        and settings.app_env.strip().lower() not in {"production", "prod"}
    )


async def resolve_tenant_id_by_phone_number_id(
    session: AsyncSession,
    phone_number_id: str,
) -> UUID | None:
    """Resolve o tenant de um webhook sem JWT (função SECURITY DEFINER)."""
    value = await session.scalar(
        text("SELECT public.resolve_tenant_id_by_whatsapp_phone(:phone)"),
        {"phone": phone_number_id},
    )
    if value is None:
        return None
    return value if isinstance(value, UUID) else UUID(str(value))


async def waba_has_other_connected_account(
    session: AsyncSession,
    *,
    waba_id: str,
    tenant_id: UUID,
) -> bool:
    """Indica se outro tenant mantém conta CONECTADA na mesma WABA."""
    value = await session.scalar(
        text(
            "SELECT public.waba_has_other_connected_whatsapp_account("
            ":waba_id, :tenant_id)"
        ),
        {"waba_id": waba_id, "tenant_id": tenant_id},
    )
    return bool(value)


async def get_account(
    session: AsyncSession,
    tenant_id: UUID,
) -> TenantWhatsAppAccount | None:
    """Busca a conexão do tenant atual (RLS aplicada)."""
    return await session.get(TenantWhatsAppAccount, tenant_id)


async def get_credentials_for_tenant(
    session: AsyncSession,
    tenant_id: UUID,
) -> WhatsAppCredentials | None:
    """Decifra o token da clínica; falha fechada se a conexão for inválida."""
    account = await session.scalar(
        select(TenantWhatsAppAccount)
        .where(TenantWhatsAppAccount.tenant_id == tenant_id)
        .execution_options(populate_existing=True)
    )
    if (
        account is None
        or account.status is not WhatsAppConnectionStatus.CONNECTED
        or not account.phone_number_id
        or not account.access_token_encrypted
    ):
        return None
    try:
        token = decrypt_text(account.access_token_encrypted)
    except ValueError:
        logger.error("Token WhatsApp inválido para o tenant %s", tenant_id)
        return None
    return _TenantWhatsAppCredentials(
        tenant_id=tenant_id,
        phone_number_id=account.phone_number_id,
        access_token=token,
        version=_current_credential_version(tenant_id),
        session=session,
    )


def _decrypt_token_best_effort(
    account: TenantWhatsAppAccount,
    tenant_id: UUID,
) -> str | None:
    if not account.access_token_encrypted:
        return None
    try:
        return decrypt_text(account.access_token_encrypted)
    except ValueError:
        logger.error("Token WhatsApp inválido para o tenant %s", tenant_id)
        return None


async def _ensure_phone_not_owned_by_other_tenant(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    phone_number_id: str,
) -> None:
    owner_tenant = await resolve_tenant_id_by_phone_number_id(
        session,
        phone_number_id,
    )
    if owner_tenant is not None and owner_tenant != tenant_id:
        raise WhatsAppAlreadyConnectedError


async def _revoke_token_best_effort(token: str) -> None:
    try:
        await revoke_access_token(token)
    except MetaWhatsAppError:
        logger.warning("Falha ao revogar token WhatsApp na Meta")


async def _maybe_unsubscribe_waba(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    waba_id: str,
    token: str,
    previous_same_waba: bool = False,
) -> None:
    """Desinscreve o app do WABA somente quando coerente com o estado local.

    Em falha de conexão não se remove uma inscrição pré-existente (reconexão
    do mesmo tenant/WABA). Em qualquer caso, se outro tenant conectado usa a
    mesma WABA, a inscrição do app é compartilhada e não pode ser removida.
    """
    if previous_same_waba:
        return
    if await waba_has_other_connected_account(
        session,
        waba_id=waba_id,
        tenant_id=tenant_id,
    ):
        return
    try:
        await unsubscribe_app_from_waba(waba_id, token)
    except MetaWhatsAppError:
        logger.warning(
            "Falha ao remover inscrição do WhatsApp na Meta; "
            "credenciais locais seguem sem uso"
        )


async def connect_tenant(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    code: str,
    waba_id: str,
    phone_number_id: str,
    pin: str,
) -> TenantWhatsAppAccount:
    """Valida o Embedded Signup na Meta e salva a conexão cifrada.

    A ordem importa: primeiro trocamos o code e confirmamos o número na Meta
    (provando o controle do ``phone_number_id``), só depois verificamos
    conflito com outro tenant, inscrevemos o app no WABA e gravamos no banco.
    Assim, um código inválido nunca revela se outro tenant possui o número.
    """
    token = await exchange_code_for_token(code)
    details = await fetch_phone_details(phone_number_id, token)
    await _ensure_phone_not_owned_by_other_tenant(
        session,
        tenant_id=tenant_id,
        phone_number_id=phone_number_id,
    )

    existing_account = await session.get(TenantWhatsAppAccount, tenant_id)
    old_token = (
        _decrypt_token_best_effort(existing_account, tenant_id)
        if existing_account is not None
        else None
    )
    previous_same_waba = (
        existing_account is not None
        and existing_account.status is WhatsAppConnectionStatus.CONNECTED
        and existing_account.waba_id == waba_id
    )

    await subscribe_app_to_waba(waba_id, token)

    now = datetime.now(UTC)
    registration_status = WhatsAppRegistrationStatus.REGISTERED
    registration_error: str | None = None
    registered_at: datetime | None = now
    try:
        await register_phone_number(phone_number_id, token, pin)
    except MetaWhatsAppError as exc:
        registration_status = WhatsAppRegistrationStatus.FAILED
        registration_error = (
            f"Registro na Cloud API não confirmado: {exc}"
        )[:500]
        registered_at = None

    account = existing_account
    if account is None:
        account = TenantWhatsAppAccount(tenant_id=tenant_id)
        session.add(account)
    account.status = WhatsAppConnectionStatus.CONNECTED
    account.waba_id = waba_id
    account.phone_number_id = phone_number_id
    account.display_phone_number = details.display_phone_number
    account.verified_name = details.verified_name
    account.quality_rating = details.quality_rating
    account.access_token_encrypted = encrypt_text(token)
    account.registration_status = registration_status
    account.registration_error = registration_error
    account.registration_pin_encrypted = (
        encrypt_text(pin)
        if registration_status is WhatsAppRegistrationStatus.REGISTERED
        else None
    )
    account.registered_at = registered_at
    account.connected_at = now
    account.connected_by = actor_user_id
    account.last_error = None
    account.is_test_connection = False

    invalidate_tenant_credentials(tenant_id)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        await _maybe_unsubscribe_waba(
            session,
            tenant_id=tenant_id,
            waba_id=waba_id,
            token=token,
            previous_same_waba=previous_same_waba,
        )
        await _revoke_token_best_effort(token)
        raise WhatsAppAlreadyConnectedError from exc

    if old_token and old_token != token:
        await _revoke_token_best_effort(old_token)
    return account


async def connect_test_tenant(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID,
    waba_id: str,
    phone_number_id: str,
    access_token: str,
) -> TenantWhatsAppAccount:
    """Conecta o número de teste da Meta para homologação local.

    Não usa Embedded Signup e não registra o número (o número de teste já é
    ativo na Cloud API). Valida número/token na Graph API antes de verificar
    conflito de tenant e inscrever o app no WABA. Nunca usar em produção.
    """
    details = await fetch_phone_details(phone_number_id, access_token)
    await _ensure_phone_not_owned_by_other_tenant(
        session,
        tenant_id=tenant_id,
        phone_number_id=phone_number_id,
    )

    existing_account = await session.get(TenantWhatsAppAccount, tenant_id)
    old_token = (
        _decrypt_token_best_effort(existing_account, tenant_id)
        if existing_account is not None
        else None
    )
    previous_same_waba = (
        existing_account is not None
        and existing_account.status is WhatsAppConnectionStatus.CONNECTED
        and existing_account.waba_id == waba_id
    )

    await subscribe_app_to_waba(waba_id, access_token)

    now = datetime.now(UTC)
    account = existing_account
    if account is None:
        account = TenantWhatsAppAccount(tenant_id=tenant_id)
        session.add(account)
    account.status = WhatsAppConnectionStatus.CONNECTED
    account.waba_id = waba_id
    account.phone_number_id = phone_number_id
    account.display_phone_number = details.display_phone_number
    account.verified_name = details.verified_name
    account.quality_rating = details.quality_rating
    account.access_token_encrypted = encrypt_text(access_token)
    account.registration_status = WhatsAppRegistrationStatus.REGISTERED
    account.registration_error = None
    account.registration_pin_encrypted = None
    account.registered_at = now
    account.connected_at = now
    account.connected_by = actor_user_id
    account.last_error = None
    account.is_test_connection = True

    invalidate_tenant_credentials(tenant_id)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        await _maybe_unsubscribe_waba(
            session,
            tenant_id=tenant_id,
            waba_id=waba_id,
            token=access_token,
            previous_same_waba=previous_same_waba,
        )
        await _revoke_token_best_effort(access_token)
        raise WhatsAppAlreadyConnectedError from exc

    if old_token and old_token != access_token:
        await _revoke_token_best_effort(old_token)
    return account


async def disconnect_tenant(
    session: AsyncSession,
    *,
    tenant_id: UUID,
) -> TenantWhatsAppAccount:
    """Invalida credenciais locais primeiro e desfaz a inscrição na Meta.

    O estado local é gravado como DISCONNECTED e o token é apagado em uma
    transação commitada antes de qualquer chamada externa. Depois, de forma
    best-effort: remove a inscrição do app no WABA (apenas se nenhum outro
    tenant conectado usa a mesma WABA) e revoga o token na Meta.
    """
    account = await session.get(TenantWhatsAppAccount, tenant_id)
    if account is None:
        raise WhatsAppConnectionNotFoundError

    token = _decrypt_token_best_effort(account, tenant_id)
    waba_id = account.waba_id
    was_connected = account.status is WhatsAppConnectionStatus.CONNECTED

    account.status = WhatsAppConnectionStatus.DISCONNECTED
    account.waba_id = None
    account.phone_number_id = None
    account.access_token_encrypted = None
    account.registration_status = WhatsAppRegistrationStatus.PENDING
    account.registration_error = None
    account.registration_pin_encrypted = None
    account.registered_at = None
    account.connected_at = None
    account.connected_by = None
    account.last_error = None
    account.is_test_connection = False
    invalidate_tenant_credentials(tenant_id)
    await session.commit()

    if token and waba_id:
        if await waba_has_other_connected_account(
            session,
            waba_id=waba_id,
            tenant_id=tenant_id,
        ):
            logger.info(
                "WABA compartilhada por outro tenant; inscrição mantida "
                "tenant=%s",
                tenant_id,
            )
        elif was_connected:
            try:
                await unsubscribe_app_from_waba(waba_id, token)
            except MetaWhatsAppError:
                logger.warning(
                    "Falha ao remover inscrição do WhatsApp na Meta; "
                    "credenciais locais já foram apagadas"
                )
    if token:
        await _revoke_token_best_effort(token)
    return account
