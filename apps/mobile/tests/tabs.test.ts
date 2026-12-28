import { describe, expect, it } from "vitest";

import type { Me } from "../src/api";
import {
  canAccessAutomations,
  canAccessFinance,
  canAccessManagement,
  canAccessSales,
  canAccessTeam,
  getVisibleTabs,
} from "../src/tabs";

function user(overrides: Partial<Me>): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "COLLABORATOR",
    business_profile: "AESTHETICS",
    can_manage_ai_inbox: false,
    ...overrides,
  };
}

describe("RBAC de abas", () => {
  it("libera comanda, caixa e automações para gestor/admin", () => {
    expect(canAccessSales(user({ role: "OWNER" }))).toBe(true);
    expect(canAccessSales(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessSales(user({}))).toBe(false);

    expect(canAccessAutomations(user({ role: "OWNER" }))).toBe(true);
    expect(canAccessAutomations(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessAutomations(user({}))).toBe(false);

    expect(canAccessFinance(user({ role: "OWNER" }))).toBe(true);
    expect(canAccessFinance(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessFinance(user({ role: "COLLABORATOR" }))).toBe(false);

    expect(canAccessTeam(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessTeam(user({}))).toBe(false);

    expect(canAccessManagement(user({ role: "OWNER" }))).toBe(true);
    expect(canAccessManagement(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessManagement(user({}))).toBe(false);
  });

  it("mantém a barra enxuta com o hub de gestão para owner", () => {
    const keys = getVisibleTabs(user({ role: "OWNER" })).map((tab) => tab.key);
    expect(keys).toEqual([
      "home",
      "agenda",
      "inbox",
      "clients",
      "management",
      "profile",
    ]);
    // Comanda, financeiro, automações e equipe migraram para o hub Gestão;
    // comando segue acessível pelo atalho da Home.
    expect(keys).not.toContain("command");
  });

  it("inclui o hub Gestão para admin", () => {
    const keys = getVisibleTabs(user({ role: "ADMIN" })).map((tab) => tab.key);
    expect(keys).toContain("management");
    expect(keys).toEqual([
      "home",
      "agenda",
      "inbox",
      "clients",
      "management",
      "profile",
    ]);
  });

  it("respeita permissão de inbox para colaborador e oculta o hub", () => {
    const withoutInbox = getVisibleTabs(user({})).map((tab) => tab.key);
    expect(withoutInbox).toEqual(["home", "agenda", "clients", "profile"]);
    expect(withoutInbox).not.toContain("inbox");
    expect(withoutInbox).not.toContain("management");

    const withInbox = getVisibleTabs(
      user({ can_manage_ai_inbox: true }),
    ).map((tab) => tab.key);
    expect(withInbox).toEqual([
      "home",
      "agenda",
      "inbox",
      "clients",
      "profile",
    ]);
    expect(withInbox).not.toContain("management");
  });
});
