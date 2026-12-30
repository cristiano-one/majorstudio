"""Testes do segredo compartilhado dos endpoints internos."""

import pytest
from app.core.config import settings
from app.core.internal_auth import verify_internal_token
from fastapi import HTTPException

pytestmark = pytest.mark.security


def test_empty_configured_token_fails_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "internal_api_token", "")

    with pytest.raises(HTTPException) as exc:
        verify_internal_token("")

    assert exc.value.status_code == 401


def test_missing_provided_token_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "internal_api_token", "token-interno-forte")

    with pytest.raises(HTTPException) as exc:
        verify_internal_token("")

    assert exc.value.status_code == 401


def test_matching_internal_token_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "internal_api_token", "token-interno-forte")

    verify_internal_token("token-interno-forte")
