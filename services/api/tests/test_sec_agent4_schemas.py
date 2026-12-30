"""Testes unitários de schemas/regras do Agente 4 (sem banco)."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from app.api.schemas.catalog import (
    ServiceCollaboratorResponse,
    SubscriptionPlanItemInput,
)
from app.api.schemas.clients import ConsentCreateRequest
from app.core.auth.dependencies import Principal
from app.models import User, UserRole
from app.modules.users.service import InvalidRoleChangeError, _validate_update
from pydantic import ValidationError


def _weekdays_payload(days: list[int]) -> SubscriptionPlanItemInput:
    return SubscriptionPlanItemInput(
        service_id=uuid4(),
        uses_per_cycle=1,
        allowed_weekdays=days,
    )


def test_allowed_weekdays_bounded_to_seven_and_unique() -> None:
    assert _weekdays_payload([0, 1, 2, 3, 4, 5, 6]).allowed_weekdays == [
        0,
        1,
        2,
        3,
        4,
        5,
        6,
    ]
    with pytest.raises(ValidationError):
        _weekdays_payload([0, 1, 2, 3, 4, 5, 6, 0])
    with pytest.raises(ValidationError):
        _weekdays_payload([1, 1])
    with pytest.raises(ValidationError):
        _weekdays_payload([7])


def test_consent_purposes_bounded_per_item_and_count() -> None:
    valid = ConsentCreateRequest(
        terms_version="v1",
        purposes=["health_data", "appointment_management"],
    )
    assert valid.purposes == ["health_data", "appointment_management"]
    with pytest.raises(ValidationError):
        ConsentCreateRequest(terms_version="v1", purposes=["a" * 65])
    with pytest.raises(ValidationError):
        ConsentCreateRequest(terms_version="v1", purposes=[""])
    with pytest.raises(ValidationError):
        ConsentCreateRequest(
            terms_version="v1",
            purposes=[f"p{i}" for i in range(11)],
        )


def test_collaborator_service_response_excludes_cost_and_commission() -> None:
    fields = set(ServiceCollaboratorResponse.model_fields)
    assert {"cost", "commission_percentage", "commission_base"}.isdisjoint(
        fields
    )
    assert {"price", "deposit_amount", "requires_deposit"}.issubset(fields)


def _principal(role: UserRole) -> Principal:
    now = datetime.now(UTC)
    return Principal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        role=role,
        jti="jti",
        issued_at=now,
        expires_at=now,
    )


def _target(role: UserRole) -> User:
    return User(
        id=uuid4(),
        tenant_id=uuid4(),
        email="alvo@example.com",
        hashed_password="x",
        full_name="Alvo",
        role=role,
    )


def test_admin_cannot_change_peer_admin_or_owner() -> None:
    admin = _principal(UserRole.ADMIN)
    peer_admin = _target(UserRole.ADMIN)
    owner = _target(UserRole.OWNER)
    with pytest.raises(InvalidRoleChangeError):
        _validate_update(admin, peer_admin, {"is_active": False})
    with pytest.raises(InvalidRoleChangeError):
        _validate_update(admin, peer_admin, {"role": UserRole.COLLABORATOR})
    with pytest.raises(InvalidRoleChangeError):
        _validate_update(admin, owner, {"full_name": "Outro"})


def test_admin_can_change_collaborator_and_owner_can_change_admin() -> None:
    admin = _principal(UserRole.ADMIN)
    collaborator = _target(UserRole.COLLABORATOR)
    _validate_update(admin, collaborator, {"commission_percentage": Decimal("20")})
    owner = _principal(UserRole.OWNER)
    peer_admin = _target(UserRole.ADMIN)
    _validate_update(owner, peer_admin, {"role": UserRole.COLLABORATOR})
    _validate_update(owner, peer_admin, {"is_active": False})
