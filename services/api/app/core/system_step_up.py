"""Tokens step-up de uso único para mutações do console master.

Formato compacto (sem padding base64url):

    base64url(json_payload) . base64url(HMAC-SHA256(secret, body_segment))

O payload JSON contém ``v=1``, ``action``, ``tenant_id``, ``nonce``, ``iat`` e
``exp``. O token é gerado apenas em terminal por ``infra/scripts/system-step-up.sh``
e consumido uma única vez em Redis (``system:step_up:{nonce}``) pela dependência
FastAPI ``require_system_step_up``.

As funções puras deste módulo usam apenas a biblioteca padrão para permitir a
geração do token pela CLI sem carregar dependências da API. FastAPI/Redis são
importados apenas dentro de ``require_system_step_up``.
"""

import base64
import binascii
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from enum import Enum
from typing import Any, Final
from uuid import UUID

STEP_UP_TOKEN_VERSION: Final[int] = 1
DEFAULT_STEP_UP_TTL_SECONDS: Final[int] = 60
MAX_STEP_UP_TTL_SECONDS: Final[int] = 300
MIN_STEP_UP_TTL_SECONDS: Final[int] = 1
MAX_STEP_UP_TOKEN_LENGTH: Final[int] = 1024
MIN_NONCE_LENGTH: Final[int] = 24
MAX_NONCE_LENGTH: Final[int] = 256
MIN_RUNTIME_SECRET_LENGTH: Final[int] = 32
STEP_UP_HEADER: Final[str] = "X-System-Step-Up-Token"
NONCE_KEY_PREFIX: Final[str] = "system:step_up:"

_PLACEHOLDER_MARKERS: Final[tuple[str, ...]] = (
    "CHANGE_ME",
    "CHANGEME",
    "CHANGE-ME",
)
_NONCE_PATTERN = re.compile(
    rf"^[A-Za-z0-9_-]{{{MIN_NONCE_LENGTH},{MAX_NONCE_LENGTH}}}$"
)
_REQUIRED_PAYLOAD_KEYS = frozenset(
    {"v", "action", "tenant_id", "nonce", "iat", "exp"}
)


class SystemStepUpAction(str, Enum):  # noqa: UP042 - CLI roda com python3 >= 3.10 do host
    """Ações sensíveis que exigem step-up no console master."""

    TENANT_PROFILE = "tenant.profile"
    TENANT_BILLING = "tenant.billing"
    TENANT_PAYMENT = "tenant.payment"
    TENANT_BLOCK = "tenant.block"
    TENANT_UNBLOCK = "tenant.unblock"
    TENANT_CANCEL = "tenant.cancel"
    TENANT_REACTIVATE = "tenant.reactivate"


STEP_UP_ACTIONS: Final[frozenset[str]] = frozenset(
    action.value for action in SystemStepUpAction
)
ALLOWED_STEP_UP_ACTIONS: Final[frozenset[str]] = STEP_UP_ACTIONS


class StepUpError(ValueError):
    """Erro interno de step-up; nunca deve ser exposto ao cliente."""


class StepUpConfigurationError(StepUpError):
    """Parâmetro inválido na criação/validação (segredo, action ou TTL)."""


class InvalidStepUpTokenError(StepUpError):
    """Token malformado, com assinatura inválida ou claims divergentes."""


class StepUpTokenExpiredError(InvalidStepUpTokenError):
    """Token step-up expirado."""


class StepUpTokenMismatchError(InvalidStepUpTokenError):
    """Token válido, porém emitido para outra ação ou outro tenant."""


class StepUpTokenReplayError(StepUpError):
    """Nonce já consumido anteriormente."""


@dataclass(frozen=True)
class StepUpClaims:
    """Claims validadas de um token step-up."""

    version: int
    action: str
    tenant_id: UUID
    nonce: str
    issued_at: int
    expires_at: int

    @property
    def iat(self) -> int:
        """Alias do payload JSON para o instante de emissão."""
        return self.issued_at

    @property
    def exp(self) -> int:
        """Alias do payload JSON para o instante de expiração."""
        return self.expires_at


def _require_secret(secret: str) -> str:
    if not isinstance(secret, str) or not secret:
        raise StepUpConfigurationError("segredo de step-up ausente")
    return secret


def _require_action(action: str) -> str:
    if not isinstance(action, str) or action not in STEP_UP_ACTIONS:
        raise StepUpConfigurationError("action de step-up inválida")
    return action


def _canonical_tenant_id(value: UUID | str) -> str:
    try:
        parsed = value if isinstance(value, UUID) else UUID(str(value))
    except (AttributeError, TypeError, ValueError) as exc:
        raise StepUpConfigurationError("tenant_id inválido") from exc
    return str(parsed)


def _current_epoch(now: int | float | None) -> int:
    if now is None:
        return int(time.time())
    if isinstance(now, bool) or not isinstance(now, (int, float)):
        raise StepUpConfigurationError("instante inválido")
    if isinstance(now, float) and not math.isfinite(now):
        raise StepUpConfigurationError("instante inválido")
    return int(now)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    if not segment:
        raise InvalidStepUpTokenError("segmento vazio")
    padding = "=" * (-len(segment) % 4)
    try:
        return base64.b64decode(
            segment + padding,
            altchars=b"-_",
            validate=True,
        )
    except (binascii.Error, ValueError) as exc:
        raise InvalidStepUpTokenError("base64url inválido") from exc


def _signature(secret: str, body_segment: str) -> bytes:
    return hmac.new(
        secret.encode("utf-8"),
        body_segment.encode("ascii"),
        hashlib.sha256,
    ).digest()


def create_step_up_token(
    *,
    secret: str,
    action: str,
    tenant_id: UUID | str,
    ttl_seconds: int = DEFAULT_STEP_UP_TTL_SECONDS,
    now: int | float | None = None,
) -> str:
    """Cria um token step-up assinado e vinculado a ação/tenant."""
    secret_value = _require_secret(secret)
    action_value = _require_action(action)
    tenant_value = _canonical_tenant_id(tenant_id)
    if isinstance(ttl_seconds, bool) or not isinstance(ttl_seconds, int):
        raise StepUpConfigurationError("TTL inválido")
    if (
        ttl_seconds < MIN_STEP_UP_TTL_SECONDS
        or ttl_seconds > MAX_STEP_UP_TTL_SECONDS
    ):
        raise StepUpConfigurationError(
            f"TTL deve estar entre {MIN_STEP_UP_TTL_SECONDS} e "
            f"{MAX_STEP_UP_TTL_SECONDS} segundos"
        )
    issued_at = _current_epoch(now)
    payload = {
        "v": STEP_UP_TOKEN_VERSION,
        "action": action_value,
        "tenant_id": tenant_value,
        "nonce": secrets.token_urlsafe(32),
        "iat": issued_at,
        "exp": issued_at + ttl_seconds,
    }
    body_bytes = json.dumps(
        payload,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    body_segment = _b64url_encode(body_bytes)
    signature_segment = _b64url_encode(_signature(secret_value, body_segment))
    return f"{body_segment}.{signature_segment}"


def verify_step_up_token(
    *,
    secret: str,
    token: str,
    action: str,
    tenant_id: UUID | str,
    now: int | float | None = None,
) -> StepUpClaims:
    """Valida assinatura, formato, expiração e vínculo de ação/tenant."""
    secret_value = _require_secret(secret)
    expected_action = _require_action(action)
    expected_tenant = UUID(_canonical_tenant_id(tenant_id))

    if not isinstance(token, str) or not token:
        raise InvalidStepUpTokenError("token ausente")
    if len(token) > MAX_STEP_UP_TOKEN_LENGTH:
        raise InvalidStepUpTokenError("token demasiado longo")
    parts = token.split(".")
    if len(parts) != 2:
        raise InvalidStepUpTokenError("formato inválido")
    body_segment, signature_segment = parts
    if not body_segment or not signature_segment:
        raise InvalidStepUpTokenError("formato inválido")

    provided_signature = _b64url_decode(signature_segment)
    try:
        expected_signature = _signature(secret_value, body_segment)
    except UnicodeEncodeError as exc:
        raise InvalidStepUpTokenError("formato inválido") from exc
    if len(provided_signature) != len(expected_signature) or not hmac.compare_digest(
        provided_signature,
        expected_signature,
    ):
        raise InvalidStepUpTokenError("assinatura inválida")

    body_bytes = _b64url_decode(body_segment)
    try:
        payload_object = json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise InvalidStepUpTokenError("payload inválido") from exc
    if not isinstance(payload_object, dict):
        raise InvalidStepUpTokenError("payload inválido")
    payload: dict[Any, Any] = payload_object
    if set(payload.keys()) != _REQUIRED_PAYLOAD_KEYS:
        raise InvalidStepUpTokenError("payload inválido")

    version = payload["v"]
    if type(version) is not int or version != STEP_UP_TOKEN_VERSION:
        raise InvalidStepUpTokenError("versão inválida")
    raw_action = payload["action"]
    if not isinstance(raw_action, str) or raw_action not in STEP_UP_ACTIONS:
        raise InvalidStepUpTokenError("action inválida")
    raw_tenant = payload["tenant_id"]
    if not isinstance(raw_tenant, str):
        raise InvalidStepUpTokenError("tenant_id inválido")
    try:
        parsed_tenant = UUID(raw_tenant)
    except ValueError as exc:
        raise InvalidStepUpTokenError("tenant_id inválido") from exc
    if str(parsed_tenant) != raw_tenant:
        raise InvalidStepUpTokenError("tenant_id inválido")
    nonce = payload["nonce"]
    if not isinstance(nonce, str) or not _NONCE_PATTERN.fullmatch(nonce):
        raise InvalidStepUpTokenError("nonce inválido")
    issued_at = payload["iat"]
    expires_at = payload["exp"]
    if type(issued_at) is not int or type(expires_at) is not int:
        raise InvalidStepUpTokenError("timestamps inválidos")
    if issued_at <= 0 or expires_at <= issued_at:
        raise InvalidStepUpTokenError("timestamps inválidos")
    if expires_at - issued_at > MAX_STEP_UP_TTL_SECONDS:
        raise InvalidStepUpTokenError("TTL inválido")

    current = _current_epoch(now)
    if expires_at <= current:
        raise StepUpTokenExpiredError("token expirado")
    if expires_at - current > MAX_STEP_UP_TTL_SECONDS:
        raise InvalidStepUpTokenError("TTL restante inválido")
    if raw_action != expected_action:
        raise StepUpTokenMismatchError("action divergente")
    if parsed_tenant != expected_tenant:
        raise StepUpTokenMismatchError("tenant divergente")

    return StepUpClaims(
        version=version,
        action=raw_action,
        tenant_id=parsed_tenant,
        nonce=nonce,
        issued_at=issued_at,
        expires_at=expires_at,
    )


def is_strong_runtime_secret(secret: str) -> bool:
    """Valida o segredo em runtime sem expor o valor."""
    normalized = secret.strip()
    if len(normalized) < MIN_RUNTIME_SECRET_LENGTH:
        return False
    upper = normalized.upper()
    return not any(marker in upper for marker in _PLACEHOLDER_MARKERS)


def nonce_key(nonce: str) -> str:
    """Chave Redis de uso único do nonce (escopo global do console master)."""
    return f"{NONCE_KEY_PREFIX}{nonce}"


def require_system_step_up(
    action: str,
) -> Callable[..., Awaitable[StepUpClaims]]:
    """Fábrica de dependência FastAPI de step-up para uma ação do console."""
    if action not in STEP_UP_ACTIONS:
        raise ValueError(f"action de step-up desconhecida: {action!r}")

    # Imports tardios: as funções puras acima precisam rodar com python3 puro.
    from fastapi import Depends, Header, HTTPException, Path, status
    from redis.asyncio import Redis

    from app.core.config import (
        is_system_step_up_secret_acceptable,
        settings,
    )
    from app.core.redis import get_redis

    def _invalid_step_up() -> HTTPException:
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Token de autorização inválido ou expirado",
        )

    async def dependency(
        tenant_id: UUID = Path(...),
        x_system_step_up_token: str = Header(
            default="",
            alias=STEP_UP_HEADER,
        ),
        redis: Redis = Depends(get_redis),
    ) -> StepUpClaims:
        secret = settings.system_step_up_secret
        if not is_system_step_up_secret_acceptable(
            secret=secret,
            app_env=settings.app_env,
        ):
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Autorização step-up do sistema indisponível",
            )
        current = int(time.time())
        try:
            claims = verify_step_up_token(
                secret=secret,
                token=x_system_step_up_token,
                action=action,
                tenant_id=tenant_id,
                now=current,
            )
        except StepUpError:
            raise _invalid_step_up() from None

        remaining = claims.expires_at - current
        if remaining <= 0:
            raise _invalid_step_up()
        ttl = max(1, remaining)
        try:
            consumed = await redis.set(
                nonce_key(claims.nonce),
                "1",
                nx=True,
                ex=ttl,
            )
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Serviço de autorização step-up indisponível",
            ) from None
        if not consumed:
            raise _invalid_step_up()
        return claims

    return dependency
