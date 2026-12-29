import { describe, expect, it } from "vitest";

import type { Me, TenantSettings } from "../src/api";
import {
  canAccessCatalogPackages,
  canAccessManagementHub,
  getVisibleManagementModules,
  MANAGEMENT_MODULES,
  managementHubText,
  managementModuleLabel,
  managementModuleSubtitle,
  type ManagementModuleKey,
  type ManagementModuleSection,
} from "../src/management";
import type { Locale } from "../src/i18n";

function user(overrides: Partial<Me> = {}): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "OWNER",
    business_profile: "SALON",
    can_manage_ai_inbox: false,
    ...overrides,
  };
}

function settings(
  overrides: Partial<TenantSettings> = {},
): TenantSettings {
  return {
    deposit_score_threshold: null,
    deposit_amount_low_score: null,
    theme_primary_color: "#4f46e5",
    agent_name: "MAJOR",
    ...overrides,
  };
}

function visibleKeys(
  me: Me,
  tenantSettings: TenantSettings | null = null,
): ManagementModuleKey[] {
  return getVisibleManagementModules(me, tenantSettings).map(
    (module) => module.key,
  );
}

const EXPECTED_OWNER_KEYS: ManagementModuleKey[] = [
  "comandas",
  "payments",
  "my_commission",
  "catalog",
  "inventory",
  "team",
  "commissions",
  "subscriptions",
  "finance",
  "payroll",
  "partner_payouts",
  "automations",
  "major",
];

describe("cadastro de módulos de Gestão", () => {
  it("mantém as 15 chaves, seções e ícones/rótulos trilingues", () => {
    expect(MANAGEMENT_MODULES).toHaveLength(15);
    expect(new Set(MANAGEMENT_MODULES.map((module) => module.key)).size).toBe(
      15,
    );
    expect(MANAGEMENT_MODULES.map((module) => module.key)).toEqual([
      "comandas",
      "waiting_room",
      "payments",
      "my_commission",
      "catalog",
      "inventory",
      "team",
      "commissions",
      "subscriptions",
      "finance",
      "payroll",
      "partner_payouts",
      "tithe",
      "automations",
      "major",
    ]);

    const locales: Locale[] = ["pt-BR", "en-US", "es-ES"];
    for (const module of MANAGEMENT_MODULES) {
      expect(module.icon.length).toBeGreaterThan(0);
      expect(["operation", "management"]).toContain(module.section);
      for (const locale of locales) {
        expect(managementModuleLabel(module, locale).length).toBeGreaterThan(0);
        expect(
          managementModuleSubtitle(module, locale).length,
        ).toBeGreaterThan(0);
      }
    }
  });

  it("separa os módulos em Operação e Gestão na ordem esperada", () => {
    const sections = new Map<ManagementModuleSection, ManagementModuleKey[]>();
    for (const module of MANAGEMENT_MODULES) {
      const list = sections.get(module.section) ?? [];
      list.push(module.key);
      sections.set(module.section, list);
    }
    expect(sections.get("operation")).toEqual([
      "comandas",
      "waiting_room",
      "payments",
      "my_commission",
    ]);
    expect(sections.get("management")).toEqual([
      "catalog",
      "inventory",
      "team",
      "commissions",
      "subscriptions",
      "finance",
      "payroll",
      "partner_payouts",
      "tithe",
      "automations",
      "major",
    ]);
  });
});

describe("visibilidade do hub por papel", () => {
  it("bloqueia colaboradores mesmo com capabilities e dízimo habilitados", () => {
    const collaborator = user({
      role: "COLLABORATOR",
      business_profile: "MEDICAL_CLINIC",
      capabilities: {
        waiting_room: true,
        subscriptions: true,
        packages: true,
      },
    });
    const enabledSettings = settings({ enable_tithe_and_offering: true });

    expect(canAccessManagementHub(collaborator)).toBe(false);
    expect(getVisibleManagementModules(collaborator, enabledSettings)).toEqual(
      [],
    );
    expect(canAccessCatalogPackages(collaborator)).toBe(false);

    // "Minha comissão" aceita qualquer papel isoladamente, mas não aparece no hub.
    const myCommission = MANAGEMENT_MODULES.find(
      (module) => module.key === "my_commission",
    );
    expect(myCommission?.canAccess(collaborator, enabledSettings)).toBe(true);
  });

  it("libera o conjunto completo do OWNER conforme capabilities e dízimo", () => {
    const owner = user({
      role: "OWNER",
      business_profile: "SALON",
    });
    const tenantSettings = settings({ enable_tithe_and_offering: true });

    expect(canAccessManagementHub(owner)).toBe(true);
    expect(visibleKeys(owner, tenantSettings)).toEqual([
      "comandas",
      "payments",
      "my_commission",
      "catalog",
      "inventory",
      "team",
      "commissions",
      "subscriptions",
      "finance",
      "payroll",
      "partner_payouts",
      "tithe",
      "automations",
      "major",
    ]);
  });

  it("inclui sala de espera para OWNER com capability waiting_room", () => {
    const owner = user({
      role: "OWNER",
      business_profile: "MEDICAL_CLINIC",
    });
    const keys = visibleKeys(owner, settings());
    expect(keys).toContain("waiting_room");
    // Clínica médica não tem assinaturas/pacotes por padrão.
    expect(keys).not.toContain("subscriptions");
    expect(canAccessCatalogPackages(owner)).toBe(false);
    expect(keys).toContain("catalog");
    expect(keys).toContain("payroll");
    expect(keys).toContain("partner_payouts");
    expect(keys).not.toContain("tithe");
  });

  it("dá paridade ao ADMIN sem módulos exclusivos do OWNER", () => {
    const admin = user({
      role: "ADMIN",
      business_profile: "SALON",
    });
    const tenantSettings = settings({ enable_tithe_and_offering: true });
    expect(visibleKeys(admin, tenantSettings)).toEqual([
      "comandas",
      "payments",
      "my_commission",
      "catalog",
      "inventory",
      "team",
      "commissions",
      "subscriptions",
      "finance",
      "automations",
      "major",
    ]);

    const clinicAdmin = user({
      role: "ADMIN",
      business_profile: "MEDICAL_CLINIC",
    });
    expect(visibleKeys(clinicAdmin, tenantSettings)).toContain("waiting_room");
  });
});

describe("visibilidade por capability e configurações", () => {
  it("exige capability waiting_room para a sala de espera", () => {
    const salonOwner = user({ role: "OWNER", business_profile: "SALON" });
    expect(visibleKeys(salonOwner, settings())).not.toContain("waiting_room");

    const withCapability = user({
      role: "OWNER",
      business_profile: "SALON",
      capabilities: { waiting_room: true },
    });
    expect(visibleKeys(withCapability, settings())).toContain("waiting_room");

    const clinicWithout = user({
      role: "ADMIN",
      business_profile: "MEDICAL_CLINIC",
      capabilities: { waiting_room: false },
    });
    expect(visibleKeys(clinicWithout, settings())).not.toContain(
      "waiting_room",
    );
  });

  it("exige capability subscriptions para assinaturas", () => {
    const owner = user({ role: "OWNER", business_profile: "SALON" });
    expect(visibleKeys(owner, settings())).toContain("subscriptions");

    const disabled = user({
      role: "OWNER",
      business_profile: "SALON",
      capabilities: { subscriptions: false },
    });
    expect(visibleKeys(disabled, settings())).not.toContain("subscriptions");

    const clinicEnabled = user({
      role: "ADMIN",
      business_profile: "MEDICAL_CLINIC",
      capabilities: { subscriptions: true },
    });
    expect(visibleKeys(clinicEnabled, settings())).toContain("subscriptions");
  });

  it("mantém catálogo visível ao gestor e restringe pacotes à capability", () => {
    const clinicOwner = user({
      role: "OWNER",
      business_profile: "MEDICAL_CLINIC",
    });
    expect(visibleKeys(clinicOwner, settings())).toContain("catalog");
    expect(canAccessCatalogPackages(clinicOwner)).toBe(false);

    const packagesEnabled = user({
      role: "OWNER",
      business_profile: "MEDICAL_CLINIC",
      capabilities: { packages: true },
    });
    expect(canAccessCatalogPackages(packagesEnabled)).toBe(true);

    const salonAdmin = user({ role: "ADMIN", business_profile: "SALON" });
    expect(canAccessCatalogPackages(salonAdmin)).toBe(true);
  });

  it("exige OWNER e enable_tithe_and_offering para o dízimo", () => {
    const owner = user({ role: "OWNER" });
    const admin = user({ role: "ADMIN" });

    expect(visibleKeys(owner, null)).not.toContain("tithe");
    expect(
      visibleKeys(owner, settings({ enable_tithe_and_offering: false })),
    ).not.toContain("tithe");
    expect(
      visibleKeys(owner, settings({ enable_tithe_and_offering: true })),
    ).toContain("tithe");
    expect(
      visibleKeys(admin, settings({ enable_tithe_and_offering: true })),
    ).not.toContain("tithe");
  });

  it("mantém o hub funcional quando as configurações falham (null)", () => {
    const owner = user({ role: "OWNER" });
    expect(visibleKeys(owner, null)).toEqual(EXPECTED_OWNER_KEYS);
  });
});

describe("textos localizados", () => {
  it("traduz título e subtítulo dos módulos em pt-BR/en-US/es-ES", () => {
    const comandas = MANAGEMENT_MODULES.find(
      (module) => module.key === "comandas",
    );
    expect(comandas).toBeDefined();
    if (!comandas) return;
    expect(managementModuleLabel(comandas, "pt-BR")).toBe("Comandas");
    expect(managementModuleLabel(comandas, "en-US")).toBe("Sales slips");
    expect(managementModuleLabel(comandas, "es-ES")).toBe("Comandas");
    expect(managementModuleSubtitle(comandas, "pt-BR")).toContain("caixa");
    expect(managementModuleSubtitle(comandas, "en-US")).toContain("cash");
    expect(managementModuleSubtitle(comandas, "es-ES")).toContain("caja");

    const finance = MANAGEMENT_MODULES.find(
      (module) => module.key === "finance",
    );
    expect(finance?.labels["pt-BR"].title).toBe("Financeiro");
    expect(finance?.labels["en-US"].title).toBe("Finance");
    expect(finance?.labels["es-ES"].title).toBe("Finanzas");
  });

  it("traduz textos do cabeçalho, seções e estados", () => {
    expect(managementHubText("pt-BR", "title")).toBe("Gestão");
    expect(managementHubText("en-US", "title")).toBe("Management");
    expect(managementHubText("es-ES", "title")).toBe("Gestión");
    expect(managementHubText("pt-BR", "section.operation")).toBe("Operação");
    expect(managementHubText("en-US", "section.management")).toBe(
      "Management",
    );
    expect(managementHubText("es-ES", "restricted")).toContain("OWNER/ADMIN");
    expect(managementHubText("pt-BR", "settingsError")).toContain(
      "configurações",
    );
  });
});
