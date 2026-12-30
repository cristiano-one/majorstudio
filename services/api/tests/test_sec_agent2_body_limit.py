"""Testes do middleware ASGI de limite de corpo de requisição."""

import json
from typing import Any

import pytest
from app.core.config import settings
from app.main import RequestBodyLimitMiddleware, app


class _EchoApp:
    def __init__(self) -> None:
        self.called = False
        self.received = b""

    async def __call__(
        self,
        scope: dict[str, Any],
        receive: Any,
        send: Any,
    ) -> None:
        del scope
        self.called = True
        chunks: list[bytes] = []
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            chunks.append(message.get("body", b""))
            if not message.get("more_body", False):
                break
        self.received = b"".join(chunks)
        payload = json.dumps({"size": len(self.received)}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send(
            {
                "type": "http.response.body",
                "body": payload,
                "more_body": False,
            }
        )


async def _invoke(
    app_under_test: Any,
    *,
    path: str,
    chunks: list[bytes],
    headers: list[tuple[bytes, bytes]] | None = None,
) -> tuple[int | None, bytes]:
    messages = [
        {
            "type": "http.request",
            "body": chunk,
            "more_body": index < len(chunks) - 1,
        }
        for index, chunk in enumerate(chunks)
    ] or [{"type": "http.request", "body": b"", "more_body": False}]
    index = 0

    async def receive() -> dict[str, Any]:
        nonlocal index
        if index < len(messages):
            message = messages[index]
            index += 1
            return message
        return {"type": "http.disconnect"}

    status_code: int | None = None
    response_body = bytearray()

    async def send(message: dict[str, Any]) -> None:
        nonlocal status_code
        if message["type"] == "http.response.start":
            status_code = int(message["status"])
        elif message["type"] == "http.response.body":
            response_body.extend(message.get("body", b""))

    scope = {
        "type": "http",
        "method": "POST",
        "path": path,
        "headers": headers or [],
        "client": ("127.0.0.1", 1234),
        "server": ("test", 80),
        "scheme": "http",
        "query_string": b"",
        "root_path": "",
        "http_version": "1.1",
    }
    await app_under_test(scope, receive, send)
    return status_code, bytes(response_body)


def test_app_registers_body_limit_middleware() -> None:
    assert any(
        middleware.cls is RequestBodyLimitMiddleware
        for middleware in app.user_middleware
    )


async def test_rejects_oversized_content_length_before_reading_body(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 100)
    echo = _EchoApp()
    middleware = RequestBodyLimitMiddleware(echo)

    status_code, body = await _invoke(
        middleware,
        path="/api/v1/auth/login",
        chunks=[b"x" * 101],
        headers=[(b"content-length", b"101")],
    )

    assert status_code == 413
    assert b"muito grande" in body
    assert echo.called is False


async def test_rejects_oversized_stream_without_content_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 100)
    echo = _EchoApp()
    middleware = RequestBodyLimitMiddleware(echo)

    status_code, _ = await _invoke(
        middleware,
        path="/api/v1/public/tenant/chat/sessions",
        chunks=[b"a" * 60, b"b" * 60],
    )

    assert status_code == 413
    assert echo.called is False


async def test_rejects_invalid_content_length(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 100)
    echo = _EchoApp()
    middleware = RequestBodyLimitMiddleware(echo)

    status_code, _ = await _invoke(
        middleware,
        path="/api/v1/auth/login",
        chunks=[b"{}"],
        headers=[(b"content-length", b"abc")],
    )

    assert status_code == 400
    assert echo.called is False


async def test_passes_small_body_through_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 100)
    echo = _EchoApp()
    middleware = RequestBodyLimitMiddleware(echo)

    status_code, body = await _invoke(
        middleware,
        path="/api/v1/auth/login",
        chunks=[b"abc", b"def"],
        headers=[(b"content-length", b"6")],
    )

    assert status_code == 200
    assert echo.called is True
    assert echo.received == b"abcdef"
    assert json.loads(body) == {"size": 6}


async def test_upload_path_uses_attachment_limit_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "max_request_body_bytes", 100)
    monkeypatch.setattr(settings, "storage_max_attachment_bytes", 1000)
    echo = _EchoApp()
    middleware = RequestBodyLimitMiddleware(echo)

    status_code, body = await _invoke(
        middleware,
        path="/api/v1/storage/upload/token",
        chunks=[b"a" * 500],
        headers=[(b"content-length", b"500")],
    )

    assert status_code == 200
    assert json.loads(body) == {"size": 500}

    status_code, _ = await _invoke(
        middleware,
        path="/api/v1/storage/upload/token",
        chunks=[b"a" * 1001],
        headers=[(b"content-length", b"1001")],
    )
    assert status_code == 413
