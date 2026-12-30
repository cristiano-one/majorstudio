"""URLs pré-assinadas do S3 usam o endpoint público configurado."""

import pytest
from app.core.config import settings
from app.core.storage import S3Storage

pytestmark = pytest.mark.security


def _configure(monkeypatch: pytest.MonkeyPatch, *, public: str = "") -> None:
    monkeypatch.setattr(settings, "storage_bucket", "major-private")
    monkeypatch.setattr(settings, "storage_region", "us-east-1")
    monkeypatch.setattr(settings, "storage_endpoint", "http://seaweedfs:8333")
    monkeypatch.setattr(settings, "storage_public_endpoint", public)
    monkeypatch.setattr(settings, "storage_access_key_id", "major_storage")
    monkeypatch.setattr(
        settings,
        "storage_secret_access_key",
        "test-secret-123456",
    )


def test_presign_uses_public_endpoint_for_mobile_and_browser(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch, public="https://storage.major.example/")
    storage = S3Storage()

    upload = storage.presign_upload(
        "tenant/t1/clients/c1/records/r1/a1/foto.jpg",
        "image/jpeg",
        60,
    )
    download = storage.presign_download(
        "tenant/t1/clients/c1/records/r1/a1/foto.jpg",
        60,
    )

    assert upload.startswith(
        "https://storage.major.example/major-private/"
        "tenant/t1/clients/c1/records/r1/a1/foto.jpg?"
    )
    assert upload.count("X-Amz-Signature=") == 1
    assert download.startswith(
        "https://storage.major.example/major-private/"
        "tenant/t1/clients/c1/records/r1/a1/foto.jpg?"
    )
    assert "response-content-type=application%2Foctet-stream" in download
    assert "response-content-disposition=attachment" in download
    assert "seaweedfs" not in upload
    assert "seaweedfs" not in download


def test_presign_falls_back_to_internal_endpoint_when_public_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure(monkeypatch, public="")
    storage = S3Storage()
    url = storage.presign_download("tenant/t1/arquivo.pdf", 60)
    assert url.startswith(
        "http://seaweedfs:8333/major-private/tenant/t1/arquivo.pdf?"
    )
