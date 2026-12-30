"""Testes de extração confiável do IP do cliente para auditoria/rate limit."""

import pytest
from app.core.audit import client_ip
from app.core.config import settings
from starlette.requests import Request


def _request(
    peer: str | None,
    forwarded_for: str | None = None,
) -> Request:
    headers: list[tuple[bytes, bytes]] = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode("latin-1")))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/",
        "raw_path": b"/",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "server": ("test", 80),
        "client": (peer, 12345) if peer is not None else None,
    }
    return Request(scope)  # type: ignore[arg-type]


def test_client_ip_ignores_forwarded_for_from_untrusted_peer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "")

    request = _request("198.51.100.7", "203.0.113.10")

    assert client_ip(request) == "198.51.100.7"


def test_client_ip_uses_rightmost_untrusted_hop_for_trusted_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings,
        "trusted_proxies",
        "127.0.0.1/32,10.0.0.0/8",
    )

    request = _request(
        "127.0.0.1",
        "203.0.113.99, 10.0.0.5, 198.51.100.7, 10.0.0.6",
    )

    assert client_ip(request) == "198.51.100.7"


def test_client_ip_ignores_spoofed_first_forwarded_entry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1/32")

    request = _request("127.0.0.1", "203.0.113.99, 198.51.100.8")

    assert client_ip(request) == "198.51.100.8"


def test_client_ip_falls_back_to_peer_on_invalid_forwarded_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1/32")

    request = _request("127.0.0.1", "nao-e-um-ip")

    assert client_ip(request) == "127.0.0.1"


def test_client_ip_falls_back_to_peer_on_oversized_forwarded_header(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "127.0.0.1/32")
    huge = ", ".join(f"203.0.113.{index}" for index in range(1, 255))
    huge = huge + ", " + "x" * 3000

    request = _request("127.0.0.1", huge)

    assert client_ip(request) == "127.0.0.1"


def test_client_ip_returns_none_without_peer() -> None:
    assert client_ip(_request(None, "203.0.113.10")) is None


def test_client_ip_validates_ipv6(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "trusted_proxies", "::1/128")

    request = _request("::1", "2001:db8::10")

    assert client_ip(request) == "2001:db8::10"
