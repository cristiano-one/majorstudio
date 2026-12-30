"""Testes da integração Meta: segredo não vai na URL e logs de httpx silenciados."""

import logging
from typing import ClassVar

import pytest
from app.core.config import settings
from app.core.logging import configure_logging
from app.integrations import meta_whatsapp

pytestmark = pytest.mark.security


class _FakeResponse:
    is_success = True
    status_code = 200

    def json(self) -> dict[str, str]:
        return {"access_token": "token-de-teste"}


class _FakeClient:
    captured: ClassVar[dict[str, object]] = {}

    def __init__(self, timeout: float | None = None) -> None:
        self.timeout = timeout

    async def __aenter__(self) -> "_FakeClient":
        return self

    async def __aexit__(self, exc_type: object, exc: object, tb: object) -> None:
        return None

    async def post(self, url: str, **kwargs: object) -> _FakeResponse:
        type(self).captured = {"url": url, "kwargs": kwargs}
        return _FakeResponse()


async def test_exchange_code_keeps_client_secret_out_of_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "whatsapp_app_id", "app-id")
    monkeypatch.setattr(settings, "whatsapp_app_secret", "super-secret")
    monkeypatch.setattr(meta_whatsapp.httpx, "AsyncClient", _FakeClient)

    token = await meta_whatsapp.exchange_code_for_token("code-123")

    assert token == "token-de-teste"
    captured = _FakeClient.captured
    assert "client_secret" not in str(captured["url"])
    assert "super-secret" not in str(captured["url"])
    kwargs = captured["kwargs"]
    assert isinstance(kwargs, dict)
    data = kwargs["data"]
    assert isinstance(data, dict)
    assert data["client_secret"] == "super-secret"
    assert data["code"] == "code-123"


def test_configure_logging_silences_httpx_request_urls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Não deixa o basicConfig(force=True) remover o handler do caplog do pytest.
    monkeypatch.setattr(logging, "basicConfig", lambda **kwargs: None)
    configure_logging()

    assert logging.getLogger("httpx").level >= logging.WARNING
    assert logging.getLogger("httpcore").level >= logging.WARNING
