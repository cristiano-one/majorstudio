"""Testes unitários dos presets por perfil de negócio."""

from decimal import Decimal

import pytest
from app.models import BusinessProfile
from app.modules.tenants.presets import (
    CAPABILITY_KEYS,
    get_business_profile_preset,
)

COLORS = {
    BusinessProfile.MEDICAL_CLINIC: "#2563eb",
    BusinessProfile.AESTHETICS: "#db2777",
    BusinessProfile.PODOLOGY: "#0d9488",
    BusinessProfile.SALON: "#7c3aed",
    BusinessProfile.BARBERSHOP: "#b45309",
    BusinessProfile.GENERAL: "#4f46e5",
}

TONES = {
    BusinessProfile.MEDICAL_CLINIC: "formal",
    BusinessProfile.AESTHETICS: "acolhedor",
    BusinessProfile.PODOLOGY: "acolhedor",
    BusinessProfile.SALON: "descontraído",
    BusinessProfile.BARBERSHOP: "descontraído",
    BusinessProfile.GENERAL: "acolhedor",
}

CLINICAL = {
    BusinessProfile.MEDICAL_CLINIC,
    BusinessProfile.AESTHETICS,
    BusinessProfile.PODOLOGY,
}


@pytest.mark.parametrize("profile", list(BusinessProfile))
def test_preset_matrix_for_each_profile(profile: BusinessProfile) -> None:
    preset = get_business_profile_preset(profile)

    assert preset.business_profile is profile
    assert preset.theme_primary_color == COLORS[profile]
    assert preset.agent_tone == TONES[profile]
    assert preset.agent_welcome_message

    assert set(preset.capabilities) == set(CAPABILITY_KEYS)
    assert preset.capabilities["medical_records"] is (profile in CLINICAL)
    assert preset.capabilities["waiting_room"] is (profile in CLINICAL)
    assert preset.capabilities["packages"] is (
        profile is not BusinessProfile.MEDICAL_CLINIC
    )
    assert preset.capabilities["subscriptions"] is (
        profile is not BusinessProfile.MEDICAL_CLINIC
    )
    for key in CAPABILITY_KEYS:
        if key in {
            "medical_records",
            "waiting_room",
            "packages",
            "subscriptions",
        }:
            continue
        assert preset.capabilities[key] is True

    assert preset.terminology == {
        "service_term": "PROCEDURE" if profile in CLINICAL else "SERVICE",
        "customer_term": (
            "PATIENT"
            if profile
            in (BusinessProfile.MEDICAL_CLINIC, BusinessProfile.PODOLOGY)
            else "CLIENT"
        ),
        "business_term": profile.value,
    }


@pytest.mark.parametrize("profile", list(BusinessProfile))
def test_starter_services_are_plausible(profile: BusinessProfile) -> None:
    preset = get_business_profile_preset(profile)

    assert len(preset.starter_services) >= 3
    names = {service.name for service in preset.starter_services}
    assert len(names) == len(preset.starter_services)
    for service in preset.starter_services:
        assert service.name
        assert service.description
        assert service.duration_minutes >= 5
        assert service.buffer_minutes == 0
        assert isinstance(service.price, Decimal)
        assert service.price > 0
        assert service.cost == Decimal("0.00")


@pytest.mark.parametrize("value", [None, "UNKNOWN", "invalid"])
def test_preset_falls_back_to_general(value: object) -> None:
    preset = get_business_profile_preset(value)  # type: ignore[arg-type]
    assert preset == get_business_profile_preset(BusinessProfile.GENERAL)


def test_preset_accepts_profile_string() -> None:
    assert get_business_profile_preset("SALON") == get_business_profile_preset(
        BusinessProfile.SALON
    )
