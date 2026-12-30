"""Guia de uso do sistema respondido pela MAJOR IA.

O conteúdo é filtrado por papel (RBAC), por perfil de negócio (capabilities) e
por configurações do tenant antes de chegar ao modelo. Nenhum dado de cliente,
outro tenant ou outro usuário é incluído aqui.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.core.config import settings as app_settings
from app.models import BusinessProfile, TenantSettings, UserRole
from app.modules.tenants.presets import get_business_profile_preset

ALL_ROLES = frozenset({UserRole.OWNER, UserRole.ADMIN, UserRole.COLLABORATOR})
MANAGER_ROLES = frozenset({UserRole.OWNER, UserRole.ADMIN})

_MAX_OUTPUT_CHARS = 6000

_PROFILE_LABEL = {
    BusinessProfile.MEDICAL_CLINIC: "clínica médica",
    BusinessProfile.AESTHETICS: "clínica de estética",
    BusinessProfile.PODOLOGY: "clínica de podologia",
    BusinessProfile.SALON: "salão de beleza",
    BusinessProfile.BARBERSHOP: "barbearia",
    BusinessProfile.GENERAL: "negócio de multisserviços",
}

_ROLE_LABEL = {
    UserRole.OWNER: "Dono/Gestor",
    UserRole.ADMIN: "Administrador",
    UserRole.COLLABORATOR: "Colaborador",
}


@dataclass(frozen=True)
class _HelpSection:
    key: str
    title: str
    keywords: tuple[str, ...]
    roles: frozenset[UserRole]
    content: str


def _normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    ascii_value = "".join(
        char for char in decomposed if not unicodedata.combining(char)
    )
    return re.sub(r"\s+", " ", ascii_value.lower()).strip()


def _compact(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _normalize(value))


def _terms(profile: BusinessProfile) -> tuple[str, str, str, str, str]:
    preset = get_business_profile_preset(profile)
    terminology = preset.terminology
    service = (
        "Procedimento"
        if terminology["service_term"] == "PROCEDURE"
        else "Serviço"
    )
    service_plural = "Procedimentos" if service == "Procedimento" else "Serviços"
    customer = (
        "Paciente" if terminology["customer_term"] == "PATIENT" else "Cliente"
    )
    customer_plural = "Pacientes" if customer == "Paciente" else "Clientes"
    business = _PROFILE_LABEL.get(profile, "negócio")
    return service, service_plural, customer, customer_plural, business


def _build_sections(
    *,
    role: UserRole,
    business_profile: BusinessProfile,
    tenant_settings: TenantSettings | None,
    can_manage_ai_inbox: bool,
) -> list[_HelpSection]:
    preset = get_business_profile_preset(business_profile)
    capabilities = preset.capabilities
    service, service_plural, customer, customer_plural, business = _terms(
        business_profile
    )
    role_label = _ROLE_LABEL.get(role, role.value)
    is_manager = role in MANAGER_ROLES
    is_owner = role is UserRole.OWNER
    cash_enabled = bool(
        tenant_settings is not None and tenant_settings.cash_register_enabled
    )
    fiscal_enabled = bool(
        tenant_settings is not None and tenant_settings.fiscal_enabled
    )
    tithe_enabled = bool(
        tenant_settings is not None
        and tenant_settings.enable_tithe_and_offering
    )
    inbox_access = is_manager or (
        role is UserRole.COLLABORATOR and can_manage_ai_inbox
    )

    sections: list[_HelpSection] = [
        _HelpSection(
            key="visao_geral",
            title="Visão geral e navegação",
            keywords=(
                "visao geral",
                "sistema",
                "usar",
                "navegar",
                "navegacao",
                "menu",
                "painel",
                "tela",
                "onde fica",
                "comecar",
                "iniciante",
                "ajuda",
            ),
            roles=ALL_ROLES,
            content=(
                f"Você está no Major Studio, um sistema de gestão para {business}. "
                f"Seu papel é {role_label}. No site, o menu lateral agrupa as "
                "telas por seção; no aplicativo, as áreas ficam nas abas e no "
                f"hub de gestão. Neste perfil, o catálogo usa o termo "
                f"“{service_plural}” e os contatos usam “{customer_plural}”. "
                "Alguns módulos específicos de outros segmentos não aparecem "
                "no seu menu conforme o perfil de negócio da clínica."
            ),
        ),
        _HelpSection(
            key="agenda",
            title="Agenda e agendamentos",
            keywords=(
                "agenda",
                "agendamento",
                "agendar",
                "horario",
                "horarios",
                "encaixe",
                "encaixar",
                "reagendar",
                "remarcar",
                "cancelar",
                "status",
                "confirmar",
                "sinal",
                "checkin",
                "check-in",
                "faltou",
                "concluir",
                "atendimento",
                "sala de espera",
            ),
            roles=ALL_ROLES,
            content=(
                "Na tela Agenda você vê o calendário por dia/semana, cria "
                "agendamentos escolhendo cliente, serviço/procedimento, "
                "profissional e horário, e altera o status. Status possíveis: "
                "“agendado” (reservado aguardando confirmação), “aguardando "
                "sinal” (o serviço exige sinal Pix), “confirmado”, “concluído” "
                "(atendimento finalizado, gera comissão e faturamento), "
                "“cancelado”, “expirado” e “faltou”. Check-in pode ser feito "
                "pelo link público do cliente; o link mágico do WhatsApp e a "
                "MAJOR IA ajudam a agendar/reagendar/cancelar, sempre com "
                "confirmação antes de gravar. "
                + (
                    "Neste perfil existe também a Sala de espera (TV) com os "
                    "check-ins do dia e nomes abreviados, disponível para "
                    "gestores e para colaboradores com permissão de caixa de "
                    "entrada no site. "
                    if capabilities.get("waiting_room")
                    and (is_manager or can_manage_ai_inbox)
                    else ""
                )
                + (
                    "Como Colaborador, você vê e opera apenas a sua própria "
                    "agenda."
                    if role is UserRole.COLLABORATOR
                    else "Como gestor, você vê a agenda de todos os profissionais."
                )
            ),
        ),
        _HelpSection(
            key="clientes",
            title=(
                f"{customer_plural} e prontuário"
                if capabilities.get("medical_records")
                else f"{customer_plural} e cadastro"
            ),
            keywords=(
                "cliente",
                "clientes",
                "paciente",
                "pacientes",
                "cadastrar cliente",
                "cadastro",
                "score",
                "bloqueio",
                "bloquear",
                "whatsapp opt-in",
                "opt-in",
                "lgpd",
                "consentimento",
                "prontuario",
                "anamnese",
                "foto",
                "fotos",
                "evolucao",
                "documento",
            ),
            roles=ALL_ROLES,
            content=(
                (
                    f"Em {customer_plural} você cadastra, edita e exclui "
                    f"{customer.lower()}s com nome, telefone, e-mail, "
                    "nascimento, endereço e observações, e acompanha score, "
                    "bloqueio, opt-in/pausa de mensagens e consentimentos "
                    "LGPD. "
                    if is_manager
                    else f"Em {customer_plural} você consulta a lista e o "
                    f"cadastro dos {customer.lower()}s para realizar "
                    "atendimentos. Cadastro, edição, exclusão, score, bloqueio "
                    "e exportação são ações de gestores. "
                )
                + (
                    "Este perfil possui Prontuário: use o botão “Prontuário” no "
                    f"{customer.lower()} para anamnese, evoluções, fotos antes/"
                    "depois e anexos; os arquivos ficam em storage privado com "
                    "links temporários. "
                    if capabilities.get("medical_records")
                    else "Este perfil não possui ficha clínica; os dados "
                    f"ficam apenas no cadastro do {customer.lower()}. "
                )
                + (
                    "Colaboradores veem telefone mascarado e não têm acesso à "
                    "exportação completa dos dados."
                    if role is UserRole.COLLABORATOR
                    else "A exportação completa dos dados é exclusiva do Dono."
                )
            ),
        ),
        _HelpSection(
            key="catalogo",
            title=f"Catálogo de {service_plural.lower()} e pacotes",
            keywords=(
                "catalogo",
                "servico",
                "servicos",
                "procedimento",
                "procedimentos",
                "preco",
                "precos",
                "duracao",
                "buffer",
                "sinal",
                "deposito",
                "comissao padrao",
                "pacote",
                "pacotes",
                "link publico",
                "vitrine",
            ),
            roles=ALL_ROLES,
            content=(
                (
                    f"Em Catálogo → {service_plural} você cadastra e edita "
                    f"{service.lower()}s com duração, buffer, preço, custo, "
                    "regra de comissão, sinal exigido e se o preço médio "
                    "aparece no link público. "
                    + (
                        "Em Catálogo → Pacotes você monta combos de "
                        f"{service.lower()}s com preço fechado para vender na "
                        "comanda ou no link público. "
                        if capabilities.get("packages")
                        else "Pacotes não estão disponíveis para o perfil de "
                        "clínica médica. "
                    )
                    if is_manager
                    else f"Em Catálogo → {service_plural} você consulta os "
                    f"{service.lower()}s ativos, duração e preço médio quando "
                    "liberado. Cadastro, edição, preços, custo, comissão e "
                    "pacotes são gerenciados por gestores. "
                )
                + "Você pode consultar serviços e preços também perguntando à "
                "MAJOR IA."
            ),
        ),
        _HelpSection(
            key="comandas",
            title="Comandas e fechamento",
            keywords=(
                "comanda",
                "comandas",
                "fechar comanda",
                "fechamento",
                "venda",
                "vendas",
                "pagamento",
                "pix",
                "dinheiro",
                "cartao",
                "desconto",
                "credito",
                "cliente",
                "produto",
                "nfse",
                "nota",
            ),
            roles=MANAGER_ROLES,
            content=(
                "A Comanda digital fica em Operação → Comandas ou pode ser "
                "aberta a partir de um agendamento. Nela você adiciona "
                f"{service.lower()}s, produtos e pacotes, aplica desconto e "
                "crédito do cliente, escolhe a forma de pagamento e a conta/"
                "caixa e fecha. O fechamento gera lançamento financeiro pago, "
                "apuração de comissão e baixa de estoque dos produtos; a comanda "
                "só pode ser cancelada enquanto aberta. "
                + (
                    "A NFS-e pode ser emitida/cancelada na comanda."
                    if fiscal_enabled
                    else "A emissão de NFS-e está desativada nas configurações."
                )
            ),
        ),
        _HelpSection(
            key="major_ia",
            title="MAJOR IA, comandos e assistente",
            keywords=(
                "major ia",
                "ia",
                "assistente",
                "comando",
                "comandos",
                "voz",
                "agente",
                "rascunho",
                "ajuda",
                "duvida",
                "duvidas",
                "como usar",
                "o que voce faz",
            ),
            roles=ALL_ROLES,
            content=(
                "A MAJOR IA é a assistente do sistema. Você pode falar com ela "
                "pelo ícone flutuante no site e no app"
                + (
                    ", pela aba Comando no app e pela central MAJOR IA. "
                    if is_manager
                    else " e pela aba Comando no app. "
                )
                + "Ela tira dúvidas de uso e executa consultas e operações "
                "conforme o seu papel: consultar agenda e horários, clientes, "
                "serviços e profissionais, aniversariantes, resumo do dia e "
                "comissões. "
                + (
                    "Como gestor, você também pode usar relatórios de "
                    "atendimentos, financeiro/caixa conforme seu papel "
                    "(Dono vê o financeiro completo; Administrador opera "
                    "lançamentos, comissões e vendas) e preparar rascunhos de "
                    "agendamento, reagendamento, cancelamento e despesa "
                    "(Dono qualquer despesa; Administrador apenas saída "
                    "operacional paga do dia de hoje). "
                    if is_manager
                    else "Como Colaborador, você pode preparar rascunhos de "
                    "agendamento, reagendamento e cancelamento na sua própria "
                    "agenda e consultar a sua comissão; lançamento de despesas "
                    "e o financeiro global não estão disponíveis. "
                )
                + "Ações que mudam dados nunca são gravadas direto: a MAJOR IA "
                "mostra um rascunho e só executa após você clicar em "
                "“Confirmar”. Ela respeita seu papel, o isolamento de cada "
                "clínica e a privacidade dos dados. Para usar o modelo de IA, o "
                "Dono precisa configurar o provedor em Configurações → Agente "
                "MAJOR IA."
            ),
        ),
        _HelpSection(
            key="privacidade",
            title="Privacidade, LGPD e segurança",
            keywords=(
                "privacidade",
                "lgpd",
                "seguranca",
                "dados",
                "consentimento",
                "exportar",
                "exportacao",
                "portabilidade",
                "senha",
                "acesso",
                "permissao",
                "permissoes",
            ),
            roles=ALL_ROLES,
            content=(
                "Cada clínica é um tenant isolado por RLS no PostgreSQL. "
                "Colaboradores recebem telefone mascarado e não acessam dados "
                "financeiros globais nem exportação; o Dono pode exportar os "
                "dados da clínica em Configurações → Dados & LGPD. Prontuários "
                "e anexos usam storage privado com URL temporária e as ações "
                "sensíveis geram auditoria. A MAJOR IA trabalha com tokens de "
                "privacidade e nunca deve receber senhas, cartões ou dados "
                "clínicos desnecessários. O perfil de negócio só é alterado "
                "pelo suporte/master da plataforma."
            ),
        ),
        _HelpSection(
            key="link_publico",
            title="Link público e autoatendimento",
            keywords=(
                "link publico",
                "link",
                "agendamento publico",
                "cliente final",
                "autoatendimento",
                "check-in",
                "confirmar horario",
                "cancelar horario",
            ),
            roles=ALL_ROLES,
            content=(
                "O cliente final acessa o link público da clínica (enviado pelo "
                "WhatsApp ou pela MAJOR IA) sem instalar app: escolhe "
                f"{service.lower()}, profissional e horário, informa os dados, "
                "aceita os termos/LGPD e pode confirmar, reagendar, cancelar e "
                "fazer check-in conforme as regras da clínica. Serviços com "
                "sinal mostram a etapa de pagamento Pix antes da confirmação. "
                "Clientes bloqueados ou sem horários disponíveis recebem apenas "
                "resposta neutra, sem exposição de motivo."
            ),
        ),
    ]

    if capabilities.get("subscriptions"):
        sections.append(
            _HelpSection(
                key="assinaturas",
                title="Assinaturas e planos recorrentes",
                keywords=(
                    "assinatura",
                    "assinaturas",
                    "plano",
                    "planos",
                    "clube",
                    "recorrente",
                    "assinante",
                    "assinantes",
                    "cota",
                    "cotas",
                ),
                roles=MANAGER_ROLES,
                content=(
                    "Em Assinaturas você cria planos recorrentes (mensal ou "
                    "trimestral), define os itens/serviços incluídos, cotas por "
                    "ciclo e intervalo mínimo entre usos, cadastra assinantes e "
                    "pode contratar um plano para um cliente. O cliente também "
                    "pode contratar pelo link público. O uso consome cotas "
                    "conforme o plano e o histórico fica em Assinantes."
                ),
            )
        )

    if capabilities.get("inventory"):
        sections.append(
            _HelpSection(
                key="estoque",
                title="Produtos e estoque",
                keywords=(
                    "estoque",
                    "produto",
                    "produtos",
                    "insumo",
                    "insumos",
                    "inventario",
                    "quantidade",
                    "movimentacao",
                    "movimentacoes",
                    "baixa",
                ),
                roles=MANAGER_ROLES,
                content=(
                    "Em Produtos & estoque você cadastra produtos vendáveis e "
                    "insumos com unidade, custo, preço de venda, quantidade e "
                    "estoque mínimo. Entradas, saídas e ajustes geram "
                    "movimentações auditadas; a venda de produto na comanda baixa "
                    "o estoque automaticamente e impede venda sem saldo."
                ),
            )
        )

    sections.append(
        _HelpSection(
            key="equipe",
            title="Equipe, papéis e permissões",
            keywords=(
                "equipe",
                "usuario",
                "usuarios",
                "colaborador",
                "colaboradores",
                "profissional",
                "profissionais",
                "papel",
                "papeis",
                "owner",
                "admin",
                "convidar",
                "convite",
                "senha inicial",
                "inbox",
                "permissao",
                "inbox ia",
            ),
            roles=MANAGER_ROLES,
            content=(
                "Em Equipe o Dono/Administrador cria e gerencia usuários com "
                "papéis: Dono/Gestor (acesso total, inclui financeiro estratégico), "
                "Administrador (operação: agenda, clientes, catálogo, comandas, "
                "lançamentos, comissões e vendas) e Colaborador (própria agenda, "
                "clientes, própria comissão). O Dono pode criar Administradores "
                "e Colaboradores; o Administrador gerencia apenas Colaboradores; "
                "ninguém cria ou rebaixa um Dono. No cadastro você define senha "
                "inicial ou envia convite por e-mail, vínculo CLT/parceiro/MEI, "
                "regra de comissão e permissão de caixa de entrada da MAJOR IA. "
                "Colaboradores não acessam Equipe."
            ),
        )
    )

    sections.append(
        _HelpSection(
            key="comissoes",
            title="Comissões",
            keywords=(
                "comissao",
                "comissoes",
                "percentual",
                "regra de comissao",
                "ranking",
                "minha comissao",
                "receber",
            ),
            roles=ALL_ROLES,
            content=(

                    "Em Regras de comissão você define percentual e base (bruta "
                    "ou líquida) por profissional e por item, com regra mais "
                    "específica vencendo. Em Financeiro → Comissões você consulta "
                    "as comissões apuradas sobre atendimentos concluídos e vendas; "
                    "folha e repasses de parceiros ficam no financeiro do Dono."
                    if is_manager
                    else "Como Colaborador, você acompanha apenas a sua própria "
                    "comissão em Minha comissão ou perguntando à MAJOR IA "
                    "“minha comissão”. A comissão é apurada sobre atendimentos "
                    "concluídos e vendas, conforme a regra cadastrada pelo gestor."

            ),
        )
    )

    if is_owner:
        finance_content = (
            "Como Dono/Gestor você tem acesso ao financeiro completo: "
            "Lançamentos (contas a pagar/receber, competência, data de caixa, "
            "categoria e status), Fluxo de caixa (regime de caixa), DRE "
            "(regime de competência, comissões, dízimo/oferta quando ativo), "
            "Contas e saldos por banco/caixa, Folha & pró-labore, Repasses de "
            "parceiros com CSV, Vendas e exportação CSV em Lançamentos. "
            "Pagamentos e baixas geram lançamentos no caixa/DRE."
        )
        if tithe_enabled:
            finance_content += (
                " O controle de dízimo e oferta está ativo em Financeiro → "
                "Dízimo & oferta."
            )
        if cash_enabled:
            finance_content += (
                " O controle de abertura/fechamento de caixa está ativo em "
                "Financeiro → Caixa do dia."
            )
    elif role is UserRole.ADMIN:
        finance_content = (
            "Como Administrador você opera o financeiro operacional em "
            "Financeiro → Lançamentos, Comissões e Vendas (inclui lançar "
            "despesas/receitas manuais e consultar comissões apuradas e valor "
            "líquido por atendimento). Fluxo de caixa, DRE, contas/saldos, "
            "folha/repasse de parceiros, dízimo/oferta e exportação de dados "
            "são exclusivos do Dono e não ficam disponíveis para o seu papel."
        )
        if cash_enabled:
            finance_content += (
                " O controle de abertura/fechamento de caixa (Financeiro → Caixa "
                "do dia) está ativo e pode ser operado por você."
            )
    else:
        finance_content = (
            "Como Colaborador você não acessa o financeiro global da clínica. "
            "Você pode consultar apenas a sua própria comissão em Minha "
            "comissão ou pedindo à MAJOR IA “minha comissão”. DRE, fluxo de "
            "caixa, contas, lançamentos, folha e exportação não estão "
            "disponíveis para o seu papel."
        )
    sections.append(
        _HelpSection(
            key="financeiro",
            title="Financeiro por papel",
            keywords=(
                "financeiro",
                "dinheiro",
                "faturamento",
                "fluxo de caixa",
                "dre",
                "lucro",
                "conta",
                "contas",
                "saldo",
                "folha",
                "pro-labore",
                "prolabore",
                "repasse",
                "repasses",
                "dizimo",
                "oferta",
                "vendas",
                "lancamento",
                "lancamentos",
                "despesa",
                "receita",
                "exportar",
                "csv",
            ),
            roles=ALL_ROLES,
            content=finance_content,
        )
    )

    if capabilities.get("cash_register") and is_manager:
        sections.append(
            _HelpSection(
                key="caixa",
                title="Abertura e fechamento de caixa",
                keywords=(
                    "caixa",
                    "abrir caixa",
                    "fechar caixa",
                    "abertura de caixa",
                    "fechamento de caixa",
                    "fundo de troca",
                    "contagem",
                    "sobra",
                    "quebra",
                    "sangria",
                    "suprimento",
                ),
                roles=MANAGER_ROLES,
                content=(
                    (
                        "O controle de caixa está ativo. Em Financeiro → Caixa do "
                        "dia você escolhe uma conta do tipo Caixa, informa o fundo "
                        "de troca e abre a sessão. Enquanto o caixa está aberto, "
                        "lançamentos pagos e fechamentos de comanda nessa conta "
                        "ficam vinculados à sessão. Ao fechar, informe a contagem "
                        "física: o sistema calcula o esperado (abertura + "
                        "entradas - saídas) e registra sobra ou quebra. Só existe "
                        "um caixa aberto por conta; lançamentos de caixa fechado "
                        "não podem ser editados/excluídos; feche os caixas antes "
                        "de desativar o recurso."
                        + (
                            " Como Administrador, você pode abrir e fechar o caixa."
                            if role is UserRole.ADMIN
                            else ""
                        )
                    )
                    if cash_enabled
                    else "O controle de abertura e fechamento de caixa é "
                    "opcional e está desativado. O Dono pode ativar em "
                    "Configurações → Financeiro; depois o menu Financeiro → "
                    "Caixa do dia fica disponível para Dono e Administrador."
                ),
            )
        )

    if is_manager:
        sections.append(
            _HelpSection(
                key="fiscal",
                title="NFS-e e configurações fiscais",
                keywords=(
                    "nfse",
                    "nota fiscal",
                    "fiscal",
                    "imposto",
                    "municipio",
                    "servico fiscal",
                ),
                roles=MANAGER_ROLES,
                content=(

                        "A emissão de NFS-e está ativa. Na comanda você pode "
                        "emitir, consultar e cancelar a nota pelo provedor "
                        "configurado (o provedor mock serve para homologação)."
                        if fiscal_enabled
                        else "A emissão de NFS-e está desativada. O Dono pode "
                        "ativar e configurar provedor, município, código de "
                        "serviço e e-mail fiscal em Configurações → Financeiro."

                ),
            )
        )

        sections.append(
            _HelpSection(
                key="configuracoes",
                title="Configurações",
                keywords=(
                    "configuracao",
                    "configuracoes",
                    "ajuste",
                    "ajustes",
                    "aparencia",
                    "tema",
                    "cor",
                    "idioma",
                    "agenda configuracao",
                    "score",
                    "agente",
                    "chave",
                    "provedor",
                    "whatsapp",
                    "automacao",
                    "automacoes",
                    "dados",
                    "perfil de negocio",
                ),
                roles=MANAGER_ROLES,
                content=(
                    "Configurações reúne: Aparência (tema claro/escuro/sistema, "
                    "cor primária e idioma), Agenda & score (score mínimo e sinal), "
                    "Agente MAJOR IA (provedor, modelo, chave — alteração da "
                    "chave/provedor é exclusiva do Dono), Financeiro (Dízimo e "
                    "oferta, NFS-e e abertura/fechamento de caixa — exclusiva do "
                    "Dono), Automações (réguas de mensagens e crédito de "
                    "aniversário), WhatsApp (quando habilitado na plataforma) e "
                    "Dados & LGPD (exportação completa exclusiva do Dono). "
                    "O perfil de negócio (clínica, estética, podologia, salão, "
                    "barbearia) é definido no cadastro e só pode ser alterado "
                    "pelo suporte/master da plataforma."
                ),
            )
        )

    if app_settings.whatsapp_enabled and inbox_access:
        sections.append(
            _HelpSection(
                key="whatsapp",
                title="WhatsApp e central de conversas",
                keywords=(
                    "whatsapp",
                    "conversa",
                    "conversas",
                    "inbox",
                    "central",
                    "atendimento humano",
                    "assumir conversa",
                    "aprovacao",
                    "aprovacoes",
                    "simulador",
                    "agente whatsapp",
                ),
                roles=ALL_ROLES,
                content=(
                    "A MAJOR IA atende no WhatsApp da clínica e registra as "
                    "conversas na central MAJOR IA. "
                    + (
                        "Como gestor, você vê o resumo diário, o feed de "
                        "conversas, pode assumir o atendimento humano, responder, "
                        "aprovar exceções solicitadas pela IA e usar o simulador "
                        "sem enviar mensagem real. "
                        if is_manager
                        else "Você tem permissão de caixa de entrada e pode "
                        "acompanhar e responder conversas conforme liberado. "
                    )
                    + "A conexão oficial do WhatsApp é configurada em "
                    "Configurações → WhatsApp."
                ),
            )
        )

    if capabilities.get("automations") and is_manager:
        sections.append(
            _HelpSection(
                key="automacoes",
                title="Automações e mensagens",
                keywords=(
                    "automacao",
                    "automacoes",
                    "mensagem",
                    "mensagens",
                    "lembrete",
                    "aniversario",
                    "aniversarios",
                    "regua",
                    "crm",
                ),
                roles=MANAGER_ROLES,
                content=(
                    "Em Configurações → Automações você cria réguas de mensagens "
                    "automáticas (confirmação, lembretes, pós-atendimento, "
                    "recuperação e aniversário), ativa/desativa regras e acompanha "
                    "o histórico de execução. O sistema respeita o opt-in e a "
                    "pausa de automação do cliente."
                ),
            )
        )

    return [section for section in sections if role in section.roles]


def _matches(section: _HelpSection, query_compact: str) -> bool:
    if not query_compact:
        return False
    title_compact = _compact(section.title)
    key_compact = _compact(section.key.replace("_", " "))
    if (title_compact and title_compact in query_compact) or (
        key_compact and key_compact in query_compact
    ):
        return True
    return any(
        (keyword_compact := _compact(keyword))
        and keyword_compact in query_compact
        for keyword in section.keywords
    )


def build_system_help(
    *,
    role: UserRole,
    business_profile: BusinessProfile,
    tenant_settings: TenantSettings | None = None,
    can_manage_ai_inbox: bool = False,
    topico: str | None = None,
) -> str:
    """Monta o guia de uso filtrado por papel, perfil e configurações."""
    sections = _build_sections(
        role=role,
        business_profile=business_profile,
        tenant_settings=tenant_settings,
        can_manage_ai_inbox=can_manage_ai_inbox,
    )
    role_label = _ROLE_LABEL.get(role, role.value)
    _, _, _, customer_plural, business = _terms(business_profile)
    header = (
        f"Guia de uso do Major Studio — perfil {business}, papel {role_label}."
    )
    query = _normalize(topico or "")
    query_compact = _compact(topico or "")
    generic_overview = query in {
        "",
        "sistema",
        "usar",
        "uso",
        "ajuda",
        "duvidas",
        "duvida",
        "como usar",
        "como usar o sistema",
        "visao geral",
        "geral",
    }
    if query and not generic_overview:
        matched = [
            section
            for section in sections
            if _matches(section, query_compact)
        ]
        if matched:
            selected = matched[:3]
            body = "\n\n".join(
                f"## {section.title}\n{section.content}" for section in selected
            )
            return f"{header}\n\n{body}"[:_MAX_OUTPUT_CHARS]
    overview = next(
        (section for section in sections if section.key == "visao_geral"),
        sections[0],
    )
    available = ", ".join(section.title for section in sections)
    if role in MANAGER_ROLES:
        examples = (
            "“como funciona a agenda?”, "
            f"“como cadastrar {customer_plural.lower()}?”, "
            "“como fechar uma comanda?”"
        )
    else:
        examples = "“como funciona a agenda?”, “como ver minha comissão?”"
    body = (
        f"## {overview.title}\n{overview.content}\n\n"
        f"Áreas disponíveis para o seu acesso: {available}.\n"
        f"Pergunte sobre uma dessas áreas (ex.: {examples})."
    )
    if query:
        body = (
            "Não encontrei uma área disponível para o seu acesso sobre esse "
            f"assunto.\n\n{body}"
        )
    return f"{header}\n\n{body}"[:_MAX_OUTPUT_CHARS]
