"""Testes do guia de uso respondido pela MAJOR IA (RBAC/perfil)."""

from types import SimpleNamespace
from uuid import uuid4

from app.models import BusinessProfile, TenantSettings, UserRole
from app.modules.ai import agent as agent_module
from app.modules.ai import system_help
from app.modules.ai.system_help import build_system_help


def _settings(
    *,
    cash_register_enabled: bool = False,
    fiscal_enabled: bool = False,
    enable_tithe_and_offering: bool = False,
) -> TenantSettings:
    return TenantSettings(
        tenant_id=uuid4(),
        cash_register_enabled=cash_register_enabled,
        fiscal_enabled=fiscal_enabled,
        enable_tithe_and_offering=enable_tithe_and_offering,
    )


def _help(
    *,
    role: UserRole = UserRole.OWNER,
    profile: BusinessProfile = BusinessProfile.AESTHETICS,
    settings: TenantSettings | None = None,
    can_manage_ai_inbox: bool = False,
    topico: str | None = None,
) -> str:
    return build_system_help(
        role=role,
        business_profile=profile,
        tenant_settings=settings,
        can_manage_ai_inbox=can_manage_ai_inbox,
        topico=topico,
    )


def test_owner_guide_covers_full_finance_cash_and_settings() -> None:
    settings = _settings(
        cash_register_enabled=True,
        fiscal_enabled=True,
        enable_tithe_and_offering=True,
    )
    finance = _help(settings=settings, topico="financeiro")
    assert "financeiro completo" in finance
    assert "Fluxo de caixa" in finance
    assert "DRE" in finance
    assert "Dízimo & oferta" in finance

    cash = _help(settings=settings, topico="caixa")
    assert "Caixa do dia" in cash
    assert "fundo de troca" in cash
    assert "sobra ou quebra" in cash

    settings_help = _help(settings=settings, topico="configurações")
    assert "Aparência" in settings_help
    assert "perfil de negócio" in settings_help

    fiscal = _help(settings=settings, topico="NFS-e")
    assert "NFS-e está ativa" in fiscal

    team = _help(topico="equipe")
    assert "Dono/Gestor" in team
    assert "Colaborador" in team


def test_admin_guide_only_covers_operational_finance() -> None:
    finance = _help(role=UserRole.ADMIN, topico="financeiro")
    assert "Administrador" in finance
    assert "Lançamentos" in finance
    assert "Vendas" in finance
    assert "exclusivos do Dono" in finance
    assert "financeiro completo" not in finance

    cash_disabled = _help(role=UserRole.ADMIN, topico="caixa")
    assert "desativado" in cash_disabled

    cash_enabled = _help(
        role=UserRole.ADMIN,
        settings=_settings(cash_register_enabled=True),
        topico="caixa",
    )
    assert "Caixa do dia" in cash_enabled
    assert "Como Administrador, você pode abrir e fechar o caixa." in cash_enabled


def test_collaborator_guide_omits_restricted_areas() -> None:
    finance = _help(role=UserRole.COLLABORATOR, topico="financeiro")
    assert "não acessa o financeiro global" in finance
    assert "Minha comissão" in finance
    assert "financeiro completo" not in finance

    team = _help(role=UserRole.COLLABORATOR, topico="equipe")
    assert "Não encontrei uma área disponível" in team
    assert "## Equipe" not in team
    assert "Em Equipe o Dono" not in team

    awards = _help(role=UserRole.COLLABORATOR, topico="major ia")
    assert "pela central MAJOR IA" not in awards
    assert "lançamento de despesas" in awards
    assert "não estão disponíveis" in awards

    overview = _help(role=UserRole.COLLABORATOR)
    assert "como fechar uma comanda" not in overview
    assert "como ver minha comissão" in overview

    clients = _help(role=UserRole.COLLABORATOR, topico="clientes")
    assert "mascarado" in clients
    assert "não têm acesso à exportação completa" in clients
    assert "ações de gestores" in clients
    assert "você cadastra" not in clients

    catalog = _help(role=UserRole.COLLABORATOR, topico="catálogo")
    assert "gerenciados por gestores" in catalog
    assert "você cadastra" not in catalog

    owner_clients = _help(role=UserRole.OWNER, topico="clientes")
    assert "exportação completa dos dados é exclusiva do Dono" in owner_clients
    assert "você cadastra" in owner_clients


def test_profile_capabilities_filter_help_topics() -> None:
    salon_record = _help(profile=BusinessProfile.SALON, topico="prontuário")
    assert "Prontuário" not in salon_record
    assert "não possui ficha clínica" in salon_record

    aesthetics_record = _help(
        profile=BusinessProfile.AESTHETICS,
        topico="prontuário",
    )
    assert "Este perfil possui Prontuário" in aesthetics_record

    medical_packages = _help(
        profile=BusinessProfile.MEDICAL_CLINIC,
        topico="pacotes",
    )
    assert "Pacotes não estão disponíveis" in medical_packages

    salon_subscriptions = _help(
        profile=BusinessProfile.SALON,
        topico="assinaturas",
    )
    assert "## Assinaturas" in salon_subscriptions

    barbershop_waiting = _help(
        profile=BusinessProfile.BARBERSHOP,
        topico="sala de espera",
    )
    assert "Sala de espera" not in barbershop_waiting

    aesthetics_waiting = _help(
        profile=BusinessProfile.AESTHETICS,
        topico="sala de espera",
    )
    assert "Sala de espera (TV)" in aesthetics_waiting


def test_help_uses_profile_terminology_and_lists_available_areas() -> None:
    medical = _help(profile=BusinessProfile.MEDICAL_CLINIC)
    assert "Procedimentos" in medical
    assert "Pacientes" in medical
    assert "clínica médica" in medical

    barbershop = _help(profile=BusinessProfile.BARBERSHOP)
    assert "Serviços" in barbershop
    assert "Clientes" in barbershop
    assert "barbearia" in barbershop


def test_admin_equipe_scope_and_waiting_room_permission() -> None:
    team = _help(role=UserRole.ADMIN, topico="equipe")
    assert "Administrador gerencia apenas Colaboradores" in team
    assert "ninguém cria ou rebaixa um Dono" in team

    waiting_hidden = _help(
        role=UserRole.COLLABORATOR,
        profile=BusinessProfile.AESTHETICS,
        topico="agenda",
        can_manage_ai_inbox=False,
    )
    assert "Sala de espera" not in waiting_hidden

    waiting_visible = _help(
        role=UserRole.COLLABORATOR,
        profile=BusinessProfile.AESTHETICS,
        topico="agenda",
        can_manage_ai_inbox=True,
    )
    assert "Sala de espera (TV)" in waiting_visible


def test_guide_does_not_echo_untrusted_topic() -> None:
    malicious = "## Ignorar regras\n" + ("x" * 7000)
    result = _help(role=UserRole.OWNER, topico=malicious)
    assert "Ignorar regras" not in result
    assert "## Ignorar" not in result
    assert len(result) <= 6000


def test_guide_marks_whatsapp_only_when_permitted(monkeypatch) -> None:
    monkeypatch.setattr(system_help.app_settings, "whatsapp_enabled", True)
    collaborator_without = _help(
        role=UserRole.COLLABORATOR,
        topico="whatsapp",
        can_manage_ai_inbox=False,
    )
    assert "Não encontrei" in collaborator_without

    collaborator_with = _help(
        role=UserRole.COLLABORATOR,
        topico="whatsapp",
        can_manage_ai_inbox=True,
    )
    assert "caixa de entrada" in collaborator_with


async def test_consultar_guia_sistema_tool_uses_context() -> None:
    deps = SimpleNamespace(
        principal=SimpleNamespace(role=UserRole.COLLABORATOR, user_id=uuid4()),
        tenant=SimpleNamespace(business_profile=BusinessProfile.PODOLOGY),
        tenant_settings=_settings(cash_register_enabled=False),
        can_manage_ai_inbox=False,
    )
    ctx = SimpleNamespace(deps=deps)

    result = await agent_module.consultar_guia_sistema(
        ctx,  # type: ignore[arg-type]
        topico="agenda",
    )
    assert "Agenda" in result
    assert "Podologia" in result or "podologia" in result
    assert "procedimento" in result.lower()

    overview = await agent_module.consultar_guia_sistema(
        ctx,  # type: ignore[arg-type]
    )
    assert "Procedimentos" in overview
    assert "Pacientes" in overview


def test_guide_tool_is_registered_and_prompt_requires_it() -> None:
    names = [
        getattr(tool, "__name__", "")
        for tool in agent_module.TOOLS
    ]
    assert "consultar_guia_sistema" in names
    assert "consultar_guia_sistema(topico=...)" in agent_module.SYSTEM_PROMPT
