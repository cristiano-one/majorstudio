"""URLs assinadas do S3 passam pela API e carregam metadados do anexo."""

from uuid import uuid4

import pytest
from app.core.config import settings
from app.core.storage import S3Storage

pytestmark = pytest.mark.security


def _configure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "storage_bucket", "major-private")
    monkeypatch.setattr(settings, "storage_region", "us-east-1")
    monkeypatch.setattr(settings, "storage_endpoint", "http://seaweedfs:8333")
    monkeypatch.setattr(settings, "storage_public_endpoint", "https://storage.major.example/")
    monkeypatch.setattr(settings, "storage_access_key_id", "major_storage")
    monkeypatch.setattr(
        settings,
        "storage_secret_access_key",
        "test-secret-123456",
    )


def test_presign_returns_api_grant_with_attachment_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    storage = S3Storage()
    attachment_id = uuid4()
    tenant_id = uuid4()
    user_id = uuid4()
    key = "tenant/t1/clients/c1/records/r1/a1/foto.jpg"

    upload = storage.presign_upload(
        key,
        "image/jpeg",
        60,
        attachment_id=attachment_id,
        tenant_id=tenant_id,
        user_id=user_id,
        auth_version=3,
    )
    download = storage.presign_download(
        key,
        60,
        attachment_id=attachment_id,
        tenant_id=tenant_id,
        user_id=user_id,
        auth_version=3,
    )

    assert upload.startswith("/api/v1/storage/upload/")
    assert download.startswith("/api/v1/storage/download/")
    assert "seaweedfs" not in upload
    assert "storage.major.example" not in upload
    assert "X-Amz-Signature" not in upload

    upload_grant = storage.verify_upload(upload.rsplit("/", 1)[-1])
    assert upload_grant.key == key
    assert upload_grant.content_type == "image/jpeg"
    assert upload_grant.max_size == settings.storage_max_attachment_bytes
    assert upload_grant.attachment_id == attachment_id
    assert upload_grant.tenant_id == tenant_id
    assert upload_grant.user_id == user_id
    assert upload_grant.auth_version == 3
    assert upload_grant.grant_id

    download_grant = storage.verify_download(download.rsplit("/", 1)[-1])
    assert download_grant.key == key
    assert download_grant.action == "d"


def test_download_grant_does_not_embed_storage_credentials(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    storage = S3Storage()
    url = storage.presign_download("tenant/t1/arquivo.pdf", 60)

    assert url.startswith("/api/v1/storage/download/")
    assert "X-Amz-Credential" not in url
    assert "test-secret" not in url


def test_presign_upload_binds_configured_max_attachment_size(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch)
    monkeypatch.setattr(settings, "storage_max_attachment_bytes", 4096)
    storage = S3Storage()

    url = storage.presign_upload("tenant/t1/anexo.pdf", "application/pdf", 60)
    grant = storage.verify_upload(url.rsplit("/", 1)[-1])

    assert grant.max_size == 4096
