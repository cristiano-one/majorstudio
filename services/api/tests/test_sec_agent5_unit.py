"""Testes unitários das correções de segurança do Agente 5."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from app.api.routes.public_booking import _map_public_error
from app.api.schemas.public_booking import PublicAppointmentCreateRequest
from app.api.schemas.public_pwa import PublicGuestAppointmentCreateRequest
from app.core.rate_limit import RateLimitExceededError
from app.modules.agenda.public_service import canonical_phone
from fastapi import HTTPException

pytestmark = [pytest.mark.security]


def test_canonical_phone_strips_brazilian_ddi() -> None:
    assert canonical_phone("+55 (11) 91234-5678") == "11912345678"
    assert canonical_phone("5511912345678") == "11912345678"
    assert canonical_phone("11912345678") == "11912345678"


def test_public_booking_schemas_accept_consent_aliases() -> None:
    starts_at = datetime.now(UTC)
    base = {
        "service_id": uuid4(),
        "starts_at": starts_at,
        "full_name": "Pessoa Teste",
    }
    magic = PublicAppointmentCreateRequest.model_validate(
        {**base, "accept_terms": True, "terms_version": "2026-01"}
    )
    assert magic.consent is True
    assert magic.consent_terms_version == "2026-01"
    guest = PublicGuestAppointmentCreateRequest.model_validate(
        {
            **base,
            "phone": "11912345678",
            "lgpd_consent": True,
        }
    )
    assert guest.consent is True


def test_rate_limit_error_maps_to_429_with_retry_after() -> None:
    exc = _map_public_error(RateLimitExceededError(42))
    assert isinstance(exc, HTTPException)
    assert exc.status_code == 429
    assert exc.headers == {"Retry-After": "42"}
