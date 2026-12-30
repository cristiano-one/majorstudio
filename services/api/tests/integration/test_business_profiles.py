"""Presets por perfil de negócio: cadastro, /me, perfil e console master."""

from decimal import Decimal
from uuid import uuid4

import pytest
from app.core.config import settings
from app.models import BusinessProfile, UserRole
from app.modules.tenants.presets import (
    CAPABILITY_KEYS,
    get_business_profile_preset,
)

from tests.integration.system_step_up_helpers import system_step_up_header

pytestmark = [pytest.mark.security, pytest.mark.integration]

TENANTS = "/api/v1/tenants"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
SETTINGS = "/api/v1/tenants/settings"
PROFILE = "/api/v1/tenants/profile"
SERVICES = "/api/v1/services"
SYSTEM_LOGIN = "/api/v1/system/login"
SYSTEM_TENANTS = "/api/v1/system/tenants"

EXPECTED: dict[str, dict[str, str | bool]] = {
    "MEDICAL_CLINIC": {
        "theme": "#2563eb",
        "tone": "formal",
        "welcome_hint": "consultas",
        "medical_records": True,
        "packages": False,
        "subscriptions": False,
        "waiting_room": True,
        "service_term": "PROCEDURE",
        "customer_term": "PATIENT",
    },
    "AESTHETICS": {
        "theme": "#db2777",
        "tone": "acolhedor",
        "welcome_hint": "procedimentos",
        "medical_records": True,
        "packages": True,
        "subscriptions": True,
        "waiting_room": True,
        "service_term": "PROCEDURE",
        "customer_term": "CLIENT",
    },
    "PODOLOGY": {
        "theme": "#0d9488",
        "tone": "acolhedor",
        "welcome_hint": "atendimentos",
        "medical_records": True,
        "packages": True,
        "subscriptions": True,
        "waiting_room": True,
        "service_term": "PROCEDURE",
        "customer_term": "PATIENT",
    },
    "SALON": {
        "theme": "#7c3aed",
        "tone": "descontraído",
        "welcome_hint": "serviços",
        "medical_records": False,
        "packages": True,
        "subscriptions": True,
        "waiting_room": False,
        "service_term": "SERVICE",
        "customer_term": "CLIENT",
    },
    "BARBERSHOP": {
        "theme": "#b45309",
        "tone": "descontraído",
        "welcome_hint": "corte",
        "medical_records": False,
        "packages": True,
        "subscriptions": True,
        "waiting_room": False,
        "service_term": "SERVICE",
        "customer_term": "CLIENT",
    },
    "GENERAL": {
        "theme": "#4f46e5",
        "tone": "acolhedor",
        "welcome_hint": "agendamentos",
        "medical_records": False,
        "packages": True,
        "subscriptions": True,
        "waiting_room": False,
        "service_term": "SERVICE",
        "customer_term": "CLIENT",
    },
}


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _payload(suffix: str, profile: str) -> dict[str, str]:
    return {
        "name": f"Negócio {suffix}",
        "slug": f"negocio-{suffix}",
        "tax_regime": "COMPLETE",
        "business_profile": profile,
        "owner_full_name": f"Owner {suffix}",
        "owner_email": f"owner-{suffix}@example.com",
        "owner_password": "senha-forte-123",
    }


async def _signup_and_login(
    auth_client,
    profile: str,
) -> tuple[dict[str, object], str]:
    suffix = f"{profile.lower().replace('_', '-')}-{uuid4().hex[:8]}"
    payload = _payload(suffix, profile)
    created = await auth_client.post(TENANTS, json=payload)
    assert created.status_code == 201, created.text
    login = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": payload["slug"],
            "email": payload["owner_email"],
            "password": payload["owner_password"],
        },
    )
    assert login.status_code == 200, login.text
    return created.json(), login.json()["access_token"]


async def _tenant_login(auth_client, user) -> str:
    response = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": user.tenant_slug,
            "email": user.email,
            "password": user.password,
        },
    )
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


@pytest.mark.parametrize("profile", list(EXPECTED))
async def test_signup_applies_profile_preset_without_creating_services(
    auth_client,
    profile: str,
) -> None:
    created, token = await _signup_and_login(auth_client, profile)
    headers = _auth(token)
    expected = EXPECTED[profile]
    preset = get_business_profile_preset(BusinessProfile(profile))

    assert created["business_profile"] == profile

    settings_response = await auth_client.get(SETTINGS, headers=headers)
    assert settings_response.status_code == 200, settings_response.text
    settings_data = settings_response.json()
    assert settings_data["theme_primary_color"] == expected["theme"]
    assert settings_data["agent_tone"] == expected["tone"]
    assert settings_data["agent_welcome_message"] == preset.agent_welcome_message
    assert settings_data["agent_welcome_message"]
    assert str(expected["welcome_hint"]) in settings_data["agent_welcome_message"].lower()
    assert settings_data["locale"] == "pt-BR"

    services = await auth_client.get(SERVICES, headers=headers)
    assert services.status_code == 200, services.text
    assert services.json() == []


@pytest.mark.parametrize("profile", list(EXPECTED))
async def test_me_exposes_capabilities_and_terminology_by_profile(
    auth_client,
    profile: str,
) -> None:
    _, token = await _signup_and_login(auth_client, profile)
    expected = EXPECTED[profile]

    response = await auth_client.get(ME, headers=_auth(token))
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["business_profile"] == profile
    capabilities = data["capabilities"]
    assert set(capabilities) == set(CAPABILITY_KEYS)
    assert capabilities["medical_records"] is expected["medical_records"]
    assert capabilities["packages"] is expected["packages"]
    assert capabilities["subscriptions"] is expected["subscriptions"]
    assert capabilities["waiting_room"] is expected["waiting_room"]
    for key in (
        "inventory",
        "fiscal",
        "cash_register",
        "commissions",
        "payroll",
        "major_ai",
        "automations",
        "payments",
        "public_booking",
    ):
        assert capabilities[key] is True

    assert data["terminology"] == {
        "service_term": expected["service_term"],
        "customer_term": expected["customer_term"],
        "business_term": profile,
    }


async def test_profile_endpoint_returns_preset_with_starter_services(
    auth_client,
) -> None:
    _, token = await _signup_and_login(auth_client, "AESTHETICS")
    headers = _auth(token)

    response = await auth_client.get(PROFILE, headers=headers)
    assert response.status_code == 200, response.text
    data = response.json()

    assert data["business_profile"] == "AESTHETICS"
    assert data["capabilities"]["medical_records"] is True
    assert data["capabilities"]["packages"] is True
    assert data["capabilities"]["waiting_room"] is True
    assert data["terminology"] == {
        "service_term": "PROCEDURE",
        "customer_term": "CLIENT",
        "business_term": "AESTHETICS",
    }

    services = data["starter_services"]
    assert len(services) >= 3
    for service in services:
        assert service["name"]
        assert service["description"]
        assert service["duration_minutes"] >= 5
        assert service["buffer_minutes"] == 0
        assert isinstance(service["price"], str)
        assert Decimal(service["price"]) > 0
        assert service["cost"] == "0.00"


async def test_profile_endpoint_requires_owner_or_admin(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    collaborator = tenant_users.users[UserRole.COLLABORATOR]
    owner_token = await _tenant_login(auth_client, owner)
    collaborator_token = await _tenant_login(auth_client, collaborator)

    owner_response = await auth_client.get(PROFILE, headers=_auth(owner_token))
    assert owner_response.status_code == 200, owner_response.text

    forbidden = await auth_client.get(PROFILE, headers=_auth(collaborator_token))
    assert forbidden.status_code == 403

    anonymous = await auth_client.get(PROFILE)
    assert anonymous.status_code == 401


async def test_profile_endpoint_is_isolated_between_tenants(
    auth_client,
) -> None:
    _, salon_token = await _signup_and_login(auth_client, "SALON")
    _, clinic_token = await _signup_and_login(auth_client, "MEDICAL_CLINIC")

    salon = await auth_client.get(PROFILE, headers=_auth(salon_token))
    clinic = await auth_client.get(PROFILE, headers=_auth(clinic_token))
    assert salon.status_code == 200, salon.text
    assert clinic.status_code == 200, clinic.text

    salon_data = salon.json()
    clinic_data = clinic.json()
    assert salon_data["business_profile"] == "SALON"
    assert clinic_data["business_profile"] == "MEDICAL_CLINIC"
    assert salon_data["capabilities"]["medical_records"] is False
    assert clinic_data["capabilities"]["medical_records"] is True
    assert salon_data["terminology"]["service_term"] == "SERVICE"
    assert clinic_data["terminology"]["service_term"] == "PROCEDURE"
    assert {
        service["name"] for service in salon_data["starter_services"]
    }.isdisjoint(
        {service["name"] for service in clinic_data["starter_services"]}
    )


async def test_owner_cannot_change_own_business_profile(
    auth_client,
    tenant_users,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _tenant_login(auth_client, owner)
    headers = _auth(token)

    await auth_client.patch(
        SETTINGS,
        headers=headers,
        json={"business_profile": "GENERAL"},
    )

    me = await auth_client.get(ME, headers=headers)
    assert me.status_code == 200
    assert me.json()["business_profile"] == "AESTHETICS"


async def test_system_profile_change_updates_me_without_overwriting_settings(
    auth_client,
    tenant_users,
    monkeypatch,
) -> None:
    monkeypatch.setattr(settings, "system_admin_password", "master-test-123")
    owner = tenant_users.users[UserRole.OWNER]
    token = await _tenant_login(auth_client, owner)
    headers = _auth(token)

    updated = await auth_client.patch(
        SETTINGS,
        headers=headers,
        json={
            "theme_primary_color": "#123456",
            "agent_tone": "formal",
            "agent_welcome_message": "Boas-vindas personalizadas",
        },
    )
    assert updated.status_code == 200, updated.text

    before = await auth_client.get(ME, headers=headers)
    assert before.status_code == 200
    assert before.json()["business_profile"] == "AESTHETICS"
    assert before.json()["capabilities"]["medical_records"] is True
    assert before.json()["terminology"]["service_term"] == "PROCEDURE"

    system_login = await auth_client.post(
        SYSTEM_LOGIN,
        json={"password": "master-test-123"},
    )
    assert system_login.status_code == 200, system_login.text
    system_headers = {"X-System-Token": system_login.json()["token"]}

    changed = await auth_client.patch(
        f"{SYSTEM_TENANTS}/{tenant_users.tenant_id}/profile",
        headers={
            **system_headers,
            **system_step_up_header(
                "tenant.profile",
                tenant_users.tenant_id,
            ),
        },
        json={"business_profile": "SALON"},
    )
    assert changed.status_code == 200, changed.text

    after = await auth_client.get(ME, headers=headers)
    assert after.status_code == 200, after.text
    data = after.json()
    assert data["business_profile"] == "SALON"
    assert data["capabilities"]["medical_records"] is False
    assert data["capabilities"]["waiting_room"] is False
    assert data["terminology"] == {
        "service_term": "SERVICE",
        "customer_term": "CLIENT",
        "business_term": "SALON",
    }

    settings_after = await auth_client.get(SETTINGS, headers=headers)
    assert settings_after.status_code == 200
    settings_data = settings_after.json()
    assert settings_data["theme_primary_color"] == "#123456"
    assert settings_data["agent_tone"] == "formal"
    assert settings_data["agent_welcome_message"] == "Boas-vindas personalizadas"
