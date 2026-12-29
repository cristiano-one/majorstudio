"""Presets por perfil de negócio (fonte única no backend)."""

from dataclasses import dataclass
from decimal import Decimal

from app.models.tenant import BusinessProfile, supports_medical_records

CAPABILITY_KEYS = (
    "medical_records",
    "packages",
    "subscriptions",
    "waiting_room",
    "inventory",
    "fiscal",
    "cash_register",
    "commissions",
    "payroll",
    "major_ai",
    "automations",
    "payments",
    "public_booking",
)


@dataclass(frozen=True)
class StarterServicePreset:
    """Sugestão de serviço inicial exibida ao proprietário."""

    name: str
    description: str
    duration_minutes: int
    price: Decimal
    buffer_minutes: int = 0
    cost: Decimal = Decimal("0.00")


@dataclass(frozen=True)
class BusinessProfilePreset:
    """Conjunto de padrões e capacidades de um perfil de negócio."""

    business_profile: BusinessProfile
    theme_primary_color: str
    agent_tone: str
    agent_welcome_message: str
    capabilities: dict[str, bool]
    terminology: dict[str, str]
    starter_services: tuple[StarterServicePreset, ...]


def _capabilities(profile: BusinessProfile) -> dict[str, bool]:
    clinical = supports_medical_records(profile)
    is_medical_clinic = profile is BusinessProfile.MEDICAL_CLINIC
    return {
        "medical_records": clinical,
        "packages": not is_medical_clinic,
        "subscriptions": not is_medical_clinic,
        "waiting_room": clinical,
        "inventory": True,
        "fiscal": True,
        "cash_register": True,
        "commissions": True,
        "payroll": True,
        "major_ai": True,
        "automations": True,
        "payments": True,
        "public_booking": True,
    }


def _terminology(profile: BusinessProfile) -> dict[str, str]:
    clinical = supports_medical_records(profile)
    return {
        "service_term": "PROCEDURE" if clinical else "SERVICE",
        "customer_term": (
            "PATIENT"
            if profile in (BusinessProfile.MEDICAL_CLINIC, BusinessProfile.PODOLOGY)
            else "CLIENT"
        ),
        "business_term": profile.value,
    }


def _service(
    name: str,
    description: str,
    duration_minutes: int,
    price: str,
) -> StarterServicePreset:
    return StarterServicePreset(
        name=name,
        description=description,
        duration_minutes=duration_minutes,
        price=Decimal(price),
    )


_PRESETS: dict[BusinessProfile, BusinessProfilePreset] = {
    BusinessProfile.MEDICAL_CLINIC: BusinessProfilePreset(
        business_profile=BusinessProfile.MEDICAL_CLINIC,
        theme_primary_color="#2563eb",
        agent_tone="formal",
        agent_welcome_message=(
            "Olá! Sou a Major, assistente da clínica médica. Posso ajudar com "
            "agendamento de consultas, avaliações e retornos. Em que posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.MEDICAL_CLINIC),
        terminology=_terminology(BusinessProfile.MEDICAL_CLINIC),
        starter_services=(
            _service(
                "Consulta clínica",
                "Consulta médica com avaliação e orientação inicial.",
                30,
                "250.00",
            ),
            _service(
                "Avaliação inicial",
                "Avaliação clínica completa para início de acompanhamento.",
                45,
                "300.00",
            ),
            _service(
                "Retorno",
                "Retorno para revisão de exames e acompanhamento.",
                30,
                "150.00",
            ),
            _service(
                "Procedimento ambulatorial",
                "Pequeno procedimento realizado em consultório.",
                60,
                "380.00",
            ),
        ),
    ),
    BusinessProfile.AESTHETICS: BusinessProfilePreset(
        business_profile=BusinessProfile.AESTHETICS,
        theme_primary_color="#db2777",
        agent_tone="acolhedor",
        agent_welcome_message=(
            "Olá! Sou a Major, assistente do estúdio de estética. Posso ajudar "
            "com procedimentos, agendamentos e horários disponíveis. Em que "
            "posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.AESTHETICS),
        terminology=_terminology(BusinessProfile.AESTHETICS),
        starter_services=(
            _service(
                "Limpeza de pele",
                "Higienização profunda com extração e hidratação.",
                60,
                "180.00",
            ),
            _service(
                "Design de sobrancelhas",
                "Modelagem e design personalizado das sobrancelhas.",
                30,
                "60.00",
            ),
            _service(
                "Hidratação facial",
                "Hidratação intensiva para revitalizar a pele.",
                60,
                "150.00",
            ),
            _service(
                "Massagem modeladora",
                "Massagem corporal com foco em modelagem e bem-estar.",
                60,
                "170.00",
            ),
        ),
    ),
    BusinessProfile.PODOLOGY: BusinessProfilePreset(
        business_profile=BusinessProfile.PODOLOGY,
        theme_primary_color="#0d9488",
        agent_tone="acolhedor",
        agent_welcome_message=(
            "Olá! Sou a Major, assistente da clínica de podologia. Posso ajudar "
            "com atendimentos, avaliações e agendamentos. Em que posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.PODOLOGY),
        terminology=_terminology(BusinessProfile.PODOLOGY),
        starter_services=(
            _service(
                "Avaliação podológica",
                "Avaliação completa da saúde dos pés.",
                30,
                "90.00",
            ),
            _service(
                "Podologia clínica",
                "Atendimento clínico para cuidados com unhas e pele.",
                60,
                "150.00",
            ),
            _service(
                "Órtese ungueal",
                "Aplicação de órtese para correção de unha encravada.",
                45,
                "120.00",
            ),
            _service(
                "Reflexologia podal",
                "Massagem terapêutica nos pontos reflexos dos pés.",
                50,
                "110.00",
            ),
        ),
    ),
    BusinessProfile.SALON: BusinessProfilePreset(
        business_profile=BusinessProfile.SALON,
        theme_primary_color="#7c3aed",
        agent_tone="descontraído",
        agent_welcome_message=(
            "Olá! Sou a Major, assistente do salão. Posso ajudar com serviços, "
            "horários disponíveis e agendamentos. Em que posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.SALON),
        terminology=_terminology(BusinessProfile.SALON),
        starter_services=(
            _service(
                "Corte feminino",
                "Corte personalizado com finalização.",
                60,
                "90.00",
            ),
            _service(
                "Escova",
                "Escova modeladora com secagem e finalização.",
                45,
                "60.00",
            ),
            _service(
                "Coloração",
                "Coloração completa com aplicação e finalização.",
                120,
                "220.00",
            ),
            _service(
                "Manicure",
                "Cuidado completo das unhas das mãos.",
                45,
                "50.00",
            ),
        ),
    ),
    BusinessProfile.BARBERSHOP: BusinessProfilePreset(
        business_profile=BusinessProfile.BARBERSHOP,
        theme_primary_color="#b45309",
        agent_tone="descontraído",
        agent_welcome_message=(
            "Olá! Sou a Major, assistente da barbearia. Posso ajudar com corte, "
            "barba, horários disponíveis e agendamentos. Em que posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.BARBERSHOP),
        terminology=_terminology(BusinessProfile.BARBERSHOP),
        starter_services=(
            _service(
                "Corte masculino",
                "Corte de cabelo masculino com acabamento.",
                30,
                "45.00",
            ),
            _service(
                "Barba",
                "Modelagem e cuidado completo da barba.",
                30,
                "35.00",
            ),
            _service(
                "Corte + barba",
                "Combo de corte masculino e barba.",
                45,
                "70.00",
            ),
            _service(
                "Pigmentação",
                "Pigmentação de barba ou cabelo para preencher falhas.",
                45,
                "60.00",
            ),
        ),
    ),
    BusinessProfile.GENERAL: BusinessProfilePreset(
        business_profile=BusinessProfile.GENERAL,
        theme_primary_color="#4f46e5",
        agent_tone="acolhedor",
        agent_welcome_message=(
            "Olá! Sou a Major, sua assistente virtual. Posso ajudar com "
            "agendamentos, serviços e horários disponíveis. Em que posso ajudar?"
        ),
        capabilities=_capabilities(BusinessProfile.GENERAL),
        terminology=_terminology(BusinessProfile.GENERAL),
        starter_services=(
            _service(
                "Atendimento padrão",
                "Atendimento geral para serviços do dia a dia.",
                30,
                "80.00",
            ),
            _service(
                "Avaliação",
                "Avaliação inicial para entender a necessidade do cliente.",
                45,
                "120.00",
            ),
            _service(
                "Serviço expresso",
                "Atendimento rápido para demandas simples.",
                20,
                "50.00",
            ),
        ),
    ),
}


def get_business_profile_preset(
    profile: BusinessProfile | str | None,
) -> BusinessProfilePreset:
    """Retorna o preset do perfil, com fallback para GENERAL."""
    if isinstance(profile, BusinessProfile):
        return _PRESETS[profile]
    if isinstance(profile, str):
        try:
            return _PRESETS[BusinessProfile(profile)]
        except ValueError:
            return _PRESETS[BusinessProfile.GENERAL]
    return _PRESETS[BusinessProfile.GENERAL]
