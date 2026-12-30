"""Upload/download privados com URLs assinadas e estado do anexo validado."""

import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import FileResponse
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth.service import get_auth_version
from app.core.file_validation import content_matches_declared_type
from app.core.redis import get_redis, tenant_key
from app.core.storage import (
    LocalStorage,
    StorageGrant,
    StoragePort,
    StorageTokenError,
    StorageTokenExpired,
    get_storage,
)
from app.db.rls import set_tenant_context
from app.db.session import get_session
from app.models import MedicalRecordAttachment, Tenant, User
from app.modules.billing.access import (
    TENANT_ACCESS_BLOCKED_DETAIL,
    TenantAccessBlockedError,
    ensure_tenant_access,
)

router = APIRouter(prefix="/storage", tags=["storage"])

_MAX_FILENAME = 180


def _invalid_grant() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="URL inválida",
    )


def _grant_or_error(
    token: str,
    storage: StoragePort,
    *,
    action: str,
) -> StorageGrant:
    try:
        if action == "u":
            return storage.verify_upload(token)
        return storage.verify_download(token)
    except StorageTokenExpired as exc:
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="URL expirada",
        ) from exc
    except StorageTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="URL inválida",
        ) from exc


def _normalize_content_type(value: str | None) -> str:
    return (value or "").split(";", 1)[0].strip().lower()


def _safe_filename(key: str) -> str:
    name = Path(key).name or "arquivo"
    clean = "".join(
        char for char in name if char.isprintable() and char not in '"\\'
    )
    return (clean or "arquivo")[:_MAX_FILENAME]


def _download_headers(key: str) -> dict[str, str]:
    filename = _safe_filename(key)
    return {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    }


async def _authorize_grant(
    session: AsyncSession,
    redis: Redis,
    grant: StorageGrant,
) -> None:
    """Confere anexo, usuário ativo, versão de sessão e acesso do tenant."""
    if (
        grant.tenant_id is None
        or grant.user_id is None
        or grant.attachment_id is None
        or grant.auth_version is None
        or not grant.grant_id
    ):
        raise _invalid_grant()

    await set_tenant_context(session, grant.tenant_id)
    attachment = await session.get(MedicalRecordAttachment, grant.attachment_id)
    if (
        attachment is None
        or attachment.tenant_id != grant.tenant_id
        or attachment.storage_key != grant.key
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anexo não encontrado",
        )

    user = await session.get(User, grant.user_id)
    if user is None or not user.is_active or user.tenant_id != grant.tenant_id:
        raise _invalid_grant()

    tenant = await session.get(Tenant, grant.tenant_id)
    if tenant is None:
        raise _invalid_grant()
    try:
        await ensure_tenant_access(session, tenant)
    except TenantAccessBlockedError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=TENANT_ACCESS_BLOCKED_DETAIL,
        ) from exc

    current_version = await get_auth_version(
        redis,
        tenant_id=grant.tenant_id,
        user_id=grant.user_id,
    )
    if current_version != grant.auth_version:
        raise _invalid_grant()


async def _consume_upload_grant(redis: Redis, grant: StorageGrant) -> str:
    if grant.tenant_id is None or not grant.grant_id:
        raise _invalid_grant()
    ttl = max(1, grant.expires_at - int(time.time()))
    consumed_key = tenant_key(
        grant.tenant_id,
        "storage",
        "grant_used",
        grant.grant_id,
    )
    consumed = await redis.set(consumed_key, "1", nx=True, ex=ttl)
    if not consumed:
        raise _invalid_grant()
    return consumed_key


@router.put(
    "/upload/{token}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Recebe o upload de uma URL assinada",
)
async def upload_endpoint(
    token: str,
    request: Request,
    storage: StoragePort = Depends(get_storage),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    grant = _grant_or_error(token, storage, action="u")
    if grant.content_type is None or grant.max_size is None:
        raise _invalid_grant()
    await _authorize_grant(session, redis, grant)

    declared = _normalize_content_type(request.headers.get("content-type"))
    if declared != grant.content_type:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Tipo de arquivo divergente",
        )

    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > grant.max_size:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Arquivo acima do limite",
                )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Content-Length inválido",
            ) from exc

    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > grant.max_size:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Arquivo acima do limite",
            )
        chunks.append(chunk)

    data = b"".join(chunks)
    if not data:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Arquivo vazio",
        )
    if not content_matches_declared_type(grant.content_type, data):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Conteúdo do arquivo não corresponde ao tipo declarado",
        )

    consumed_key = await _consume_upload_grant(redis, grant)
    try:
        storage.save(grant.key, data, content_type=grant.content_type)
    except StorageTokenError as exc:
        await redis.delete(consumed_key)
        raise _invalid_grant() from exc
    except OSError as exc:
        await redis.delete(consumed_key)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao persistir anexo",
        ) from exc

    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/download/{token}",
    summary="Baixa um anexo por URL assinada",
)
async def download_endpoint(
    token: str,
    storage: StoragePort = Depends(get_storage),
    session: AsyncSession = Depends(get_session),
    redis: Redis = Depends(get_redis),
) -> Response:
    grant = _grant_or_error(token, storage, action="d")
    await _authorize_grant(session, redis, grant)
    headers = _download_headers(grant.key)

    if isinstance(storage, LocalStorage):
        try:
            path = storage.path_for_read(grant.key)
        except StorageTokenError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Anexo não encontrado",
            ) from exc
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Anexo não encontrado",
            ) from exc
        return FileResponse(
            path,
            media_type="application/octet-stream",
            headers=headers,
        )

    try:
        data = storage.read(grant.key)
    except StorageTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Anexo não encontrado",
        ) from exc
    except OSError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Falha ao ler anexo",
        ) from exc
    return Response(
        content=data,
        media_type="application/octet-stream",
        headers=headers,
    )
