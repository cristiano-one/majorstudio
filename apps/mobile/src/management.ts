import type { Me, TenantSettings } from "./api";
import type { Locale } from "./i18n";
import { hasCapability } from "./profiles";
import { isManagerRole } from "./tabs";

export type ManagementModuleKey =
  | "comandas"
  | "waiting_room"
  | "payments"
  | "catalog"
  | "inventory"
  | "team"
  | "commissions"
  | "subscriptions"
  | "finance"
  | "payroll"
  | "partner_payouts"
  | "tithe"
  | "automations"
  | "major"
  | "my_commission";

export type ManagementModuleSection = "operation" | "management";

export type ManagementModuleLabels = {
  title: string;
  subtitle: string;
};

export type ManagementModuleDefinition = {
  key: ManagementModuleKey;
  section: ManagementModuleSection;
  icon: string;
  labels: Record<Locale, ManagementModuleLabels>;
  canAccess: (me: Me, settings: TenantSettings | null) => boolean;
};

export type ManagementHubTextKey =
  | "title"
  | "subtitle"
  | "section.operation"
  | "section.management"
  | "restricted"
  | "settingsError"
  | "retry"
  | "loading"
  | "empty";

const MANAGER_ONLY = (me: Me): boolean => isManagerRole(me.role);
const OWNER_ONLY = (me: Me): boolean => me.role === "OWNER";

export function canAccessManagementHub(me: Pick<Me, "role">): boolean {
  return isManagerRole(me.role);
}

export function canAccessCatalogPackages(
  me: Pick<Me, "role" | "business_profile" | "capabilities">,
): boolean {
  return isManagerRole(me.role) && hasCapability(me, "packages");
}

export const MANAGEMENT_MODULES: ManagementModuleDefinition[] = [
  {
    key: "comandas",
    section: "operation",
    icon: "▣",
    labels: {
      "pt-BR": {
        title: "Comandas",
        subtitle:
          "Cobre serviços, produtos e créditos; feche e lance no caixa.",
      },
      "en-US": {
        title: "Sales slips",
        subtitle:
          "Charge services, products and credits; close and post to cash.",
      },
      "es-ES": {
        title: "Comandas",
        subtitle:
          "Cobre servicios, productos y créditos; cierre y registre en caja.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "waiting_room",
    section: "operation",
    icon: "▤",
    labels: {
      "pt-BR": {
        title: "Sala de espera (TV)",
        subtitle:
          "Check-ins do dia na TV, com nomes abreviados e sem dados clínicos.",
      },
      "en-US": {
        title: "Waiting room (TV)",
        subtitle:
          "Today's check-ins on TV, with shortened names and no clinical data.",
      },
      "es-ES": {
        title: "Sala de espera (TV)",
        subtitle:
          "Check-ins del día en la TV, con nombres abreviados y sin datos clínicos.",
      },
    },
    canAccess: (me) =>
      isManagerRole(me.role) && hasCapability(me, "waiting_room"),
  },
  {
    key: "payments",
    section: "operation",
    icon: "◈",
    labels: {
      "pt-BR": {
        title: "Sinais Pix",
        subtitle: "Conferência manual de sinais Pix pendentes.",
      },
      "en-US": {
        title: "Pix deposits",
        subtitle: "Manual review of pending Pix deposits.",
      },
      "es-ES": {
        title: "Señales Pix",
        subtitle: "Revisión manual de señales Pix pendientes.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "my_commission",
    section: "operation",
    icon: "％",
    labels: {
      "pt-BR": {
        title: "Minha comissão",
        subtitle: "Suas comissões e histórico de produção.",
      },
      "en-US": {
        title: "My commission",
        subtitle: "Your commissions and production history.",
      },
      "es-ES": {
        title: "Mi comisión",
        subtitle: "Sus comisiones e historial de producción.",
      },
    },
    // Disponível para qualquer papel; o hub é que restringe a gestores.
    canAccess: () => true,
  },
  {
    key: "catalog",
    section: "management",
    icon: "◇",
    labels: {
      "pt-BR": {
        title: "Catálogo",
        subtitle: "Serviços e pacotes do estúdio.",
      },
      "en-US": {
        title: "Catalog",
        subtitle: "Studio services and packages.",
      },
      "es-ES": {
        title: "Catálogo",
        subtitle: "Servicios y paquetes del estudio.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "inventory",
    section: "management",
    icon: "▦",
    labels: {
      "pt-BR": {
        title: "Produtos & estoque",
        subtitle:
          "Produtos vendáveis e insumos com custo, margem e movimentações.",
      },
      "en-US": {
        title: "Products & inventory",
        subtitle:
          "Sellable products and supplies with cost, margin and movements.",
      },
      "es-ES": {
        title: "Productos e inventario",
        subtitle:
          "Productos vendibles e insumos con costo, margen y movimientos.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "team",
    section: "management",
    icon: "◈",
    labels: {
      "pt-BR": {
        title: "Equipe",
        subtitle: "Usuários, papéis, atendimento IA e vínculo trabalhista.",
      },
      "en-US": {
        title: "Team",
        subtitle: "Users, roles, AI inbox access and employment type.",
      },
      "es-ES": {
        title: "Equipo",
        subtitle: "Usuarios, roles, atención IA y vínculo laboral.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "commissions",
    section: "management",
    icon: "％",
    labels: {
      "pt-BR": {
        title: "Regras de comissão",
        subtitle:
          "Percentual e base por profissional e item; a regra mais específica vence.",
      },
      "en-US": {
        title: "Commission rules",
        subtitle:
          "Percentage and base per professional and item; the most specific rule wins.",
      },
      "es-ES": {
        title: "Reglas de comisión",
        subtitle:
          "Porcentaje y base por profesional e ítem; gana la regla más específica.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "subscriptions",
    section: "management",
    icon: "☆",
    labels: {
      "pt-BR": {
        title: "Assinaturas",
        subtitle: "Planos recorrentes, assinantes e cotas por ciclo.",
      },
      "en-US": {
        title: "Subscriptions",
        subtitle: "Recurring plans, subscribers and per-cycle quotas.",
      },
      "es-ES": {
        title: "Suscripciones",
        subtitle: "Planes recurrentes, suscriptores y cuotas por ciclo.",
      },
    },
    canAccess: (me) =>
      isManagerRole(me.role) && hasCapability(me, "subscriptions"),
  },
  {
    key: "finance",
    section: "management",
    icon: "◭",
    labels: {
      "pt-BR": {
        title: "Financeiro",
        subtitle: "Lançamentos, comissões e visão financeira da clínica.",
      },
      "en-US": {
        title: "Finance",
        subtitle: "Entries, commissions and the clinic's financial overview.",
      },
      "es-ES": {
        title: "Finanzas",
        subtitle: "Registros, comisiones y visión financiera de la clínica.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "payroll",
    section: "management",
    icon: "◫",
    labels: {
      "pt-BR": {
        title: "Folha & pró-labore",
        subtitle:
          "Salários, adiantamentos, pró-labore e repasses; pagamentos geram despesa.",
      },
      "en-US": {
        title: "Payroll & pro-labore",
        subtitle:
          "Salaries, advances, pro-labore and payouts; payments create expenses.",
      },
      "es-ES": {
        title: "Nómina & pro-labore",
        subtitle:
          "Salarios, adelantos, pro-labore y transferencias; los pagos generan gastos.",
      },
    },
    canAccess: OWNER_ONLY,
  },
  {
    key: "partner_payouts",
    section: "management",
    icon: "⇄",
    labels: {
      "pt-BR": {
        title: "Repasses de parceiros",
        subtitle:
          "Prestação de contas de parceiros e MEI, com comissões e saldo.",
      },
      "en-US": {
        title: "Partner payouts",
        subtitle:
          "Accounting for partners and MEI, with commissions and balance.",
      },
      "es-ES": {
        title: "Pagos a socios",
        subtitle:
          "Rendición de cuentas de socios y MEI, con comisiones y saldo.",
      },
    },
    canAccess: OWNER_ONLY,
  },
  {
    key: "tithe",
    section: "management",
    icon: "✧",
    labels: {
      "pt-BR": {
        title: "Dízimo & oferta",
        subtitle: "Provisão e entregas de dízimo/oferta quando habilitado.",
      },
      "en-US": {
        title: "Tithe & offering",
        subtitle: "Tithe/offering provision and deliveries when enabled.",
      },
      "es-ES": {
        title: "Diezmo & ofrenda",
        subtitle:
          "Provisión y entregas de diezmo/ofrenda cuando está habilitado.",
      },
    },
    canAccess: (me, settings) =>
      me.role === "OWNER" && settings?.enable_tithe_and_offering === true,
  },
  {
    key: "automations",
    section: "management",
    icon: "⟳",
    labels: {
      "pt-BR": {
        title: "Automações",
        subtitle: "Réguas de mensagens automáticas, templates e execuções.",
      },
      "en-US": {
        title: "Automations",
        subtitle: "Automated message cadences, templates and runs.",
      },
      "es-ES": {
        title: "Automatizaciones",
        subtitle:
          "Secuencias de mensajes automáticos, plantillas y ejecuciones.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
  {
    key: "major",
    section: "management",
    icon: "✦",
    labels: {
      "pt-BR": {
        title: "MAJOR IA",
        subtitle:
          "Central de conversas WhatsApp, aprovações humanas e persona do agente.",
      },
      "en-US": {
        title: "MAJOR AI",
        subtitle:
          "WhatsApp conversation hub, human approvals and agent persona.",
      },
      "es-ES": {
        title: "MAJOR IA",
        subtitle:
          "Central de conversaciones WhatsApp, aprobaciones humanas y persona del agente.",
      },
    },
    canAccess: MANAGER_ONLY,
  },
];

export function getVisibleManagementModules(
  me: Me,
  settings: TenantSettings | null = null,
): ManagementModuleDefinition[] {
  if (!canAccessManagementHub(me)) return [];
  return MANAGEMENT_MODULES.filter((module) =>
    module.canAccess(me, settings),
  );
}

export function managementModuleLabel(
  module: Pick<ManagementModuleDefinition, "labels">,
  locale: Locale = "pt-BR",
): string {
  return module.labels[locale]?.title ?? module.labels["pt-BR"].title;
}

export function managementModuleSubtitle(
  module: Pick<ManagementModuleDefinition, "labels">,
  locale: Locale = "pt-BR",
): string {
  return module.labels[locale]?.subtitle ?? module.labels["pt-BR"].subtitle;
}

const HUB_TEXTS: Record<Locale, Record<ManagementHubTextKey, string>> = {
  "pt-BR": {
    title: "Gestão",
    subtitle: "Operação e gestão do negócio em um só lugar.",
    "section.operation": "Operação",
    "section.management": "Gestão",
    restricted: "Acesso restrito a gestores (OWNER/ADMIN).",
    settingsError:
      "Não foi possível carregar as configurações. Alguns módulos podem ficar ocultos.",
    retry: "Tentar novamente",
    loading: "Carregando configurações…",
    empty: "Nenhum módulo disponível para o seu perfil.",
  },
  "en-US": {
    title: "Management",
    subtitle: "Operations and business management in one place.",
    "section.operation": "Operations",
    "section.management": "Management",
    restricted: "Restricted to managers (OWNER/ADMIN).",
    settingsError:
      "Could not load settings. Some modules may be hidden.",
    retry: "Try again",
    loading: "Loading settings…",
    empty: "No modules available for your profile.",
  },
  "es-ES": {
    title: "Gestión",
    subtitle: "Operación y gestión del negocio en un solo lugar.",
    "section.operation": "Operación",
    "section.management": "Gestión",
    restricted: "Acceso restringido a gestores (OWNER/ADMIN).",
    settingsError:
      "No se pudo cargar la configuración. Algunos módulos pueden quedar ocultos.",
    retry: "Intentar de nuevo",
    loading: "Cargando configuración…",
    empty: "No hay módulos disponibles para su perfil.",
  },
};

export function managementHubText(
  locale: Locale,
  key: ManagementHubTextKey,
): string {
  return HUB_TEXTS[locale]?.[key] ?? HUB_TEXTS["pt-BR"][key];
}
