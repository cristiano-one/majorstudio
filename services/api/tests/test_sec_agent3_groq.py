"""Regressões do cliente Groq: limite de resposta e log forjável (Agente 3)."""

from __future__ import annotations

import logging

import httpx
import pytest
from app.integrations.groq import (
    GroqError,
    _error_detail,
    _raise_for_status,
    _send_limited,
)

pytestmark = [pytest.mark.security]


async def test_send_limited_rejects_oversized_response_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(200, content=b"x" * 128)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        with pytest.raises(GroqError, match="limite máximo"):
            await _send_limited(
                client,
                "GET",
                "https://api.groq.com/openai/v1/models",
                headers={},
                max_bytes=64,
            )


async def test_send_limited_reads_small_response() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(
            200,
            json={"ok": True},
            headers={"content-type": "application/json"},
        )

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        response = await _send_limited(
            client,
            "GET",
            "https://api.groq.com/openai/v1/models",
            headers={},
            max_bytes=1024,
        )
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_error_detail_and_log_strip_control_characters(
    caplog: pytest.LogCaptureFixture,
) -> None:
    response = httpx.Response(
        400,
        json={
            "error": {
                "message": "linha1\nFAKE LOG\r\x1b[31mvermelho",
                "code": "bad\ncode",
            }
        },
    )
    detail = _error_detail(response)
    assert "\n" not in detail
    assert "\r" not in detail
    assert "\x1b" not in detail
    assert "linha1 FAKE LOG" in detail

    caplog.set_level(logging.WARNING)
    with pytest.raises(GroqError) as exc_info:
        _raise_for_status(response, "model-x")
    logged = caplog.records[-1].getMessage()
    assert "\n" not in logged
    assert "\r" not in logged
    assert "\x1b" not in logged
    assert "\n" not in str(exc_info.value)


def test_error_detail_sanitizes_raw_text_fallback() -> None:
    response = httpx.Response(502, text="erro\nforjado\r\x1b[2Jtexto")
    detail = _error_detail(response)
    assert "\n" not in detail
    assert "\r" not in detail
    assert "\x1b" not in detail
    assert detail.startswith("erro forjado")
