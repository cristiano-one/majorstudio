import { afterEach, describe, expect, it, vi } from "vitest";

import type {
  Commission,
  CommissionSummary,
  InventoryItem,
  Me,
  Service,
  UserSummary,
} from "../src/api";
import {
  createTeamUser,
  deleteCommissionRule,
  deleteTeamUser,
  getCommissionRules,
  inviteTeamUser,
  updateTeamUser,
  updateTenantCommissionDefaults,
  upsertCommissionRule,
  type CommissionRule,
} from "../src/modules/commissions/api";

import {
  assignableRoles,
  buildOverrideStates,
  buildRuleItems,
  buildTenantCommissionUpdate,
  canCreateTeamUser,
  canDeleteTeamUser,
  canEditTeamUser,
  canManageTeam,
  canToggleTeamUserActive,
  commissionPercentageLabel,
  itemDefaultCommissionLabel,
  myCommissionBaseLine,
  myCommissionEmploymentTag,
  myCommissionItemCounts,
  myCommissionProductsLine,
  parseCommissionPercentage,
  planCommissionRuleChanges,
  primaryCommissionItem,
  selectDefaultUserId,
  teamCommissionSummary,
  teamEmploymentLabel,
  userDefaultCommissionLabel,
  validateTeamUserForm,
} from "../src/modules/commissions/helpers";
import { managementText } from "../src/modules/commissions/messages";

const mocks = vi.hoisted(() => ({
  getAccessToken: vi.fn(async () => "access-token"),
}));

vi.mock("expo-file-system", () => ({
  File: class MockFile {
    type = "audio/m4a";
    bytes() {
      return Promise.resolve(new Uint8Array());
    }
  },
}));
vi.mock("react-native", () => ({
  Platform: { OS: "android" },
}));
vi.mock("../src/auth", () => ({
  clearTokens: vi.fn(async () => undefined),
  getAccessToken: mocks.getAccessToken,
  getRefreshToken: vi.fn(async () => null),
  saveTokens: vi.fn(async () => undefined),
}));

const sampleUser: UserSummary = {
  id: "user-1",
  full_name: "Maria Silva",
  email: "maria@clinica.com",
  role: "COLLABORATOR",
  is_active: true,
  commission_percentage: "40.00",
  commission_base: "GROSS",
  employment_type: "EMPLOYEE",
  can_manage_ai_inbox: true,
  can_earn_product_commission: false,
};

const sampleRule: CommissionRule = {
  id: "rule-1",
  target_type: "SERVICE",
  service_id: "service-1",
  inventory_item_id: null,
  user_id: "user-1",
  percentage: "45.00",
  base: "NET",
  is_active: true,
};

const sampleService: Service = {
  id: "service-1",
  name: "Corte feminino",
  description: null,
  duration_minutes: 45,
  buffer_minutes: 0,
  price: "80.00",
  cost: "10.00",
  commission_percentage: "40.00",
  commission_base: "GROSS",
  requires_deposit: false,
  deposit_amount: null,
  show_average_price: true,
  is_active: true,
};

const sampleProduct: InventoryItem = {
  id: "product-1",
  name: "Shampoo",
  sku: null,
  kind: "PRODUCT",
  unit: "un",
  quantity: "5.00",
  min_quantity: "1.00",
  unit_cost: "20.00",
  sale_price: "50.00",
  commission_percentage: "10.00",
  commission_base: "NET",
  is_active: true,
  low_stock: false,
  total_value: "100.00",
  margin_percentage: "60.00",
  created_at: "2026-01-01T10:00:00Z",
};

function mockFetch(payload: unknown, status = 200) {
  const fetchMock = vi.fn(async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function fetchCall(
  fetchMock: ReturnType<typeof mockFetch>,
  index = 0,
): [string, RequestInit] {
  return fetchMock.mock.calls[index] as unknown as [string, RequestInit];
}

describe("percentuais de comissão", () => {
  it("normaliza percentuais em string decimal com no máximo 2 casas", () => {
    expect(parseCommissionPercentage("40")).toEqual({
      ok: true,
      value: "40.00",
    });
    expect(parseCommissionPercentage("40,5")).toEqual({
      ok: true,
      value: "40.50",
    });
    expect(parseCommissionPercentage(",5")).toEqual({
      ok: true,
      value: "0.50",
    });
    expect(parseCommissionPercentage("100")).toEqual({
      ok: true,
      value: "100.00",
    });
    expect(parseCommissionPercentage("0")).toEqual({
      ok: true,
      value: "0.00",
    });
    expect(parseCommissionPercentage("")).toEqual({
      ok: true,
      value: null,
    });
    expect(parseCommissionPercentage("", { required: true })).toEqual({
      ok: false,
    });
    expect(parseCommissionPercentage("100.01")).toEqual({ ok: false });
    expect(parseCommissionPercentage("-1")).toEqual({ ok: false });
    expect(parseCommissionPercentage("abc")).toEqual({ ok: false });
  });

  it("monta o payload do padrão da empresa validando o percentual", () => {
    expect(buildTenantCommissionUpdate("30,5", "NET")).toEqual({
      ok: true,
      input: {
        default_commission_percentage: "30.50",
        default_commission_base: "NET",
      },
    });
    expect(buildTenantCommissionUpdate("", "GROSS")).toEqual({
      ok: true,
      input: {
        default_commission_percentage: null,
        default_commission_base: "GROSS",
      },
    });
    expect(buildTenantCommissionUpdate("150", "GROSS")).toEqual({ ok: false });
  });
});

describe("regras específicas de comissão", () => {
  it("mapeia serviços e produtos para itens de regra", () => {
    const serviceItems = buildRuleItems(
      [sampleService],
      [sampleProduct],
      "SERVICE",
    );
    expect(serviceItems).toEqual([
      {
        id: "service-1",
        name: "Corte feminino",
        price: "80.00",
        cost: "10.00",
        commissionPercentage: "40.00",
        commissionBase: "GROSS",
      },
    ]);
    const productItems = buildRuleItems(
      [sampleService],
      [sampleProduct],
      "PRODUCT",
    );
    expect(productItems).toEqual([
      {
        id: "product-1",
        name: "Shampoo",
        price: "50.00",
        cost: "20.00",
        commissionPercentage: "10.00",
        commissionBase: "NET",
      },
    ]);
  });

  it("reconstrói overrides a partir das regras persistidas", () => {
    const states = buildOverrideStates(["service-1", "service-2"], [
      sampleRule,
    ]);
    expect(states["service-1"]).toEqual({
      percentage: "45.00",
      base: "NET",
      ruleId: "rule-1",
    });
    expect(states["service-2"]).toEqual({
      percentage: "",
      base: "GROSS",
      ruleId: null,
    });
  });

  it("planeja criação, atualização e remoção de regras", () => {
    const plan = planCommissionRuleChanges(
      [{ id: "service-1" }, { id: "service-2" }, { id: "service-3" }],
      {
        "service-1": { percentage: "45,5", base: "NET", ruleId: null },
        "service-2": { percentage: " ", base: "GROSS", ruleId: "old-rule" },
        "service-3": { percentage: "", base: "GROSS", ruleId: null },
      },
      "user-1",
      "SERVICE",
    );
    expect(plan).toEqual({
      ok: true,
      operations: [
        {
          kind: "upsert",
          input: {
            target_type: "SERVICE",
            service_id: "service-1",
            inventory_item_id: null,
            user_id: "user-1",
            percentage: "45.50",
            base: "NET",
            is_active: true,
          },
        },
        { kind: "delete", ruleId: "old-rule" },
      ],
    });

    const productPlan = planCommissionRuleChanges(
      [{ id: "product-1" }],
      {
        "product-1": { percentage: "12", base: "GROSS", ruleId: null },
      },
      "user-1",
      "PRODUCT",
    );
    expect(productPlan).toEqual({
      ok: true,
      operations: [
        {
          kind: "upsert",
          input: {
            target_type: "PRODUCT",
            service_id: null,
            inventory_item_id: "product-1",
            user_id: "user-1",
            percentage: "12.00",
            base: "GROSS",
            is_active: true,
          },
        },
      ],
    });
  });

  it("bloqueia regra inválida e ausência de profissional", () => {
    expect(
      planCommissionRuleChanges(
        [{ id: "service-1" }],
        {
          "service-1": { percentage: "150", base: "GROSS", ruleId: null },
        },
        "user-1",
        "SERVICE",
      ),
    ).toEqual({
      ok: false,
      reason: "invalid_percentage",
      itemId: "service-1",
    });
    expect(
      planCommissionRuleChanges(
        [{ id: "service-1" }],
        {
          "service-1": { percentage: "10", base: "GROSS", ruleId: null },
        },
        "",
        "SERVICE",
      ),
    ).toEqual({ ok: false, reason: "missing_user" });
  });

  it("seleciona colaborador por padrão para as regras", () => {
    expect(
      selectDefaultUserId([
        { id: "owner-1", role: "OWNER" },
        { id: "collab-1", role: "COLLABORATOR" },
      ]),
    ).toBe("collab-1");
    expect(selectDefaultUserId([{ id: "owner-1", role: "OWNER" }])).toBe(
      "owner-1",
    );
    expect(selectDefaultUserId([])).toBe("");
  });
});

describe("RBAC e validação da equipe", () => {
  it("restringe papéis atribuíveis conforme o ator", () => {
    expect(canManageTeam("OWNER")).toBe(true);
    expect(canManageTeam("ADMIN")).toBe(true);
    expect(canManageTeam("COLLABORATOR")).toBe(false);
    expect(assignableRoles("OWNER")).toEqual(["ADMIN", "COLLABORATOR"]);
    expect(assignableRoles("ADMIN")).toEqual(["COLLABORATOR"]);
    expect(assignableRoles("COLLABORATOR")).toEqual([]);
    expect(canCreateTeamUser("OWNER", "ADMIN")).toBe(true);
    expect(canCreateTeamUser("OWNER", "OWNER")).toBe(false);
    expect(canCreateTeamUser("ADMIN", "ADMIN")).toBe(false);
    expect(canCreateTeamUser("ADMIN", "COLLABORATOR")).toBe(true);
  });

  it("impede editar/excluir OWNER, a si mesmo ou fora do escopo", () => {
    const owner: Pick<Me, "id" | "role"> = { id: "owner-1", role: "OWNER" };
    const admin: Pick<Me, "id" | "role"> = { id: "admin-1", role: "ADMIN" };
    const otherAdmin: UserSummary = { ...sampleUser, id: "admin-2", role: "ADMIN" };
    const collaborator: UserSummary = {
      ...sampleUser,
      id: "collab-1",
      role: "COLLABORATOR",
    };
    const ownerTarget: UserSummary = {
      ...sampleUser,
      id: "owner-1",
      role: "OWNER",
    };

    expect(canEditTeamUser(owner, otherAdmin)).toBe(true);
    expect(canEditTeamUser(owner, collaborator)).toBe(true);
    expect(canEditTeamUser(owner, ownerTarget)).toBe(false);
    expect(canEditTeamUser(admin, collaborator)).toBe(true);
    expect(canEditTeamUser(admin, otherAdmin)).toBe(false);
    expect(canEditTeamUser(admin, ownerTarget)).toBe(false);

    expect(canToggleTeamUserActive(admin, admin)).toBe(false);
    expect(canToggleTeamUserActive(owner, ownerTarget)).toBe(false);
    expect(canToggleTeamUserActive(owner, otherAdmin)).toBe(true);

    expect(canDeleteTeamUser(owner, otherAdmin)).toBe(true);
    expect(canDeleteTeamUser(owner, collaborator)).toBe(true);
    expect(canDeleteTeamUser(owner, ownerTarget)).toBe(false);
    expect(canDeleteTeamUser(admin, collaborator)).toBe(true);
    expect(canDeleteTeamUser(admin, otherAdmin)).toBe(false);
    expect(canDeleteTeamUser(admin, admin)).toBe(false);
  });

  it("valida e normaliza o formulário de usuário", () => {
    const base = {
      mode: "create" as const,
      fullName: "  Maria Silva ",
      email: "maria@clinica.com",
      password: "senha123",
      sendInvite: false,
      role: "ADMIN",
      commissionPercentage: "40,5",
      commissionBase: "NET" as const,
      employmentType: "PARTNER" as const,
      canManageAiInbox: true,
      canEarnProductCommission: true,
    };
    expect(validateTeamUserForm(base)).toEqual({
      ok: true,
      value: {
        full_name: "Maria Silva",
        email: "maria@clinica.com",
        password: "senha123",
        role: "ADMIN",
        commission_percentage: "40.50",
        commission_base: "NET",
        employment_type: "PARTNER",
        can_manage_ai_inbox: false,
        can_earn_product_commission: true,
      },
    });

    const invite = validateTeamUserForm({
      ...base,
      sendInvite: true,
      password: "",
      role: "COLLABORATOR",
      canManageAiInbox: true,
    });
    expect(invite.ok).toBe(true);
    if (invite.ok) {
      expect("password" in invite.value).toBe(false);
      expect(invite.value.can_manage_ai_inbox).toBe(true);
    }

    const edit = validateTeamUserForm({
      ...base,
      mode: "edit",
      email: "",
      password: "",
    });
    expect(edit.ok).toBe(true);
    if (edit.ok) {
      expect("password" in edit.value).toBe(false);
    }

    expect(validateTeamUserForm({ ...base, fullName: "A" })).toEqual({
      ok: false,
      errorKey: "team.validationName",
    });
    expect(validateTeamUserForm({ ...base, email: "invalido" })).toEqual({
      ok: false,
      errorKey: "team.validationEmail",
    });
    expect(validateTeamUserForm({ ...base, password: "123" })).toEqual({
      ok: false,
      errorKey: "team.validationPassword",
    });
    expect(
      validateTeamUserForm({ ...base, commissionPercentage: "120" }),
    ).toEqual({
      ok: false,
      errorKey: "team.validationCommission",
    });
    expect(validateTeamUserForm({ ...base, role: "OWNER" })).toEqual({
      ok: false,
      errorKey: "team.validationRole",
    });
  });
});

describe("rótulos de equipe e comissão", () => {
  it("traduz vínculo e resumo de comissão", () => {
    expect(teamEmploymentLabel("EMPLOYEE", "pt-BR")).toBe("Funcionário");
    expect(teamEmploymentLabel("PARTNER", "en-US")).toBe("Partner");
    expect(teamEmploymentLabel("MEI", "es-ES")).toBe("MEI");
    expect(teamEmploymentLabel(undefined, "pt-BR")).toBeNull();
    expect(teamCommissionSummary(sampleUser, "pt-BR")).toBe(
      "40.00% · bruto · produtos: não",
    );
    expect(
      teamCommissionSummary(
        { ...sampleUser, can_earn_product_commission: true },
        "en-US",
      ),
    ).toBe("40.00% · gross · products: yes");
    expect(
      teamCommissionSummary(
        {
          commission_percentage: null,
          commission_base: "GROSS",
          can_earn_product_commission: false,
        },
        "pt-BR",
      ),
    ).toBe("Sem comissão (produtos: não)");
  });

  it("traduz padrões de item e de profissional", () => {
    expect(
      itemDefaultCommissionLabel(
        { commissionPercentage: "40.00", commissionBase: "GROSS" },
        "pt-BR",
      ),
    ).toBe("40.00% · Bruto");
    expect(
      itemDefaultCommissionLabel(
        { commissionPercentage: "30.00", commissionBase: "NET" },
        "en-US",
      ),
    ).toBe("30.00% · Net");
    expect(
      itemDefaultCommissionLabel(
        { commissionPercentage: null, commissionBase: "GROSS" },
        "pt-BR",
      ),
    ).toBe("—");
    expect(userDefaultCommissionLabel(sampleUser, "pt-BR")).toBe(
      "40.00% · Bruto · produtos: não",
    );
    expect(
      userDefaultCommissionLabel(
        {
          commission_percentage: null,
          commission_base: "GROSS",
          can_earn_product_commission: true,
        },
        "es-ES",
      ),
    ).toBe("sin predeterminado propio (productos: sí)");
  });

  it("traduz minha comissão e detalhamento", () => {
    expect(commissionPercentageLabel("40.00")).toBe("40.00%");
    expect(commissionPercentageLabel(null)).toBe("—");
    const rule: Pick<Commission, "commission_base" | "can_earn_product_commission"> = {
      commission_base: "GROSS",
      can_earn_product_commission: true,
    };
    expect(myCommissionBaseLine(rule, "pt-BR")).toBe(
      "Base: valor bruto do serviço",
    );
    expect(myCommissionBaseLine(rule, "en-US")).toBe(
      "Base: gross service amount",
    );
    expect(myCommissionProductsLine(rule, "pt-BR")).toBe("Produtos: sim");
    expect(myCommissionProductsLine(rule, "es-ES")).toBe("Productos: sí");
    expect(myCommissionEmploymentTag("EMPLOYEE", "pt-BR")).toBe("Folha");
    expect(myCommissionEmploymentTag("PARTNER", "en-US")).toBe("Payout");
    expect(myCommissionEmploymentTag(undefined, "pt-BR")).toBeNull();
    expect(
      myCommissionItemCounts(
        { completed_appointments: 3, completed_sales: 1 },
        "en-US",
      ),
    ).toBe("3 appointment(s) · 1 sale(s)");

    const summary: CommissionSummary = {
      from_date: "2026-12-01",
      to_date: "2026-12-31",
      items: [
        {
          collaborator_id: "user-1",
          collaborator_name: "Maria Silva",
          employment_type: "EMPLOYEE",
          completed_appointments: 3,
          completed_sales: 1,
          gross_revenue: "300.00",
          commission_amount: "120.00",
        },
      ],
      total: "120.00",
    };
    expect(primaryCommissionItem(summary)?.commission_amount).toBe("120.00");
    expect(primaryCommissionItem(null)).toBeNull();
  });

  it("interpola mensagens locais nos três idiomas", () => {
    expect(managementText("pt-BR", "team.countRegistered", { count: 3 })).toBe(
      "3 cadastrado(s)",
    );
    expect(managementText("en-US", "commissions.savedRules")).toBe(
      "Commission rules saved.",
    );
    expect(managementText("es-ES", "myCommission.rule")).toBe("Regla");
    expect(managementText("pt-BR", "chave.inexistente")).toBe(
      "chave.inexistente",
    );
  });
});

describe("client de API de equipe e regras de comissão", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("lista regras com filtros de alvo e profissional", async () => {
    const fetchMock = mockFetch([sampleRule]);
    await expect(
      getCommissionRules({ target_type: "SERVICE", user_id: "user-1" }),
    ).resolves.toEqual([sampleRule]);
    const [url, init] = fetchCall(fetchMock);
    expect(url).toContain(
      "/api/v1/commission-rules?target_type=SERVICE&user_id=user-1",
    );
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("cria/atualiza regra com PUT e remove com DELETE", async () => {
    const fetchMock = mockFetch(sampleRule);
    const input = {
      target_type: "SERVICE" as const,
      service_id: "service-1",
      inventory_item_id: null,
      user_id: "user-1",
      percentage: "45.00",
      base: "NET" as const,
      is_active: true,
    };
    await expect(upsertCommissionRule(input)).resolves.toEqual(sampleRule);
    const [url, init] = fetchCall(fetchMock);
    expect(url).toContain("/api/v1/commission-rules");
    expect(init.method).toBe("PUT");
    expect(JSON.parse(String(init.body))).toEqual(input);

    const deleteFetch = mockFetch(undefined, 204);
    await expect(deleteCommissionRule("rule-1")).resolves.toBeUndefined();
    const [deleteUrl, deleteInit] = fetchCall(deleteFetch);
    expect(deleteUrl).toContain("/api/v1/commission-rules/rule-1");
    expect(deleteInit.method).toBe("DELETE");
  });

  it("atualiza o padrão de comissão da empresa", async () => {
    const saved = {
      default_commission_percentage: "30.00",
      default_commission_base: "NET",
    };
    const fetchMock = mockFetch(saved);
    await expect(
      updateTenantCommissionDefaults({
        default_commission_percentage: "30.00",
        default_commission_base: "NET",
      }),
    ).resolves.toEqual(saved);
    const [url, init] = fetchCall(fetchMock);
    expect(url).toContain("/api/v1/tenants/settings");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toEqual({
      default_commission_percentage: "30.00",
      default_commission_base: "NET",
    });
  });

  it("cria e convida usuários com os payloads do backend", async () => {
    const fetchMock = mockFetch(sampleUser);
    const createInput = {
      full_name: "Maria Silva",
      email: "maria@clinica.com",
      password: "senha123",
      role: "COLLABORATOR" as const,
      commission_percentage: "40.00",
      commission_base: "GROSS" as const,
      employment_type: "EMPLOYEE" as const,
      can_manage_ai_inbox: true,
      can_earn_product_commission: false,
    };
    await expect(createTeamUser(createInput)).resolves.toEqual(sampleUser);
    const [createUrl, createInit] = fetchCall(fetchMock, 0);
    expect(createUrl).toContain("/api/v1/users");
    expect(createInit.method).toBe("POST");
    expect(JSON.parse(String(createInit.body))).toEqual(createInput);

    const inviteInput = {
      full_name: "Maria Silva",
      email: "maria@clinica.com",
      role: "COLLABORATOR" as const,
      commission_percentage: "40.00",
      commission_base: "GROSS" as const,
      employment_type: "EMPLOYEE" as const,
      can_manage_ai_inbox: false,
      can_earn_product_commission: false,
    };
    await expect(inviteTeamUser(inviteInput)).resolves.toEqual(sampleUser);
    const [inviteUrl, inviteInit] = fetchCall(fetchMock, 1);
    expect(inviteUrl).toContain("/api/v1/users/invite");
    expect(inviteInit.method).toBe("POST");
    expect(JSON.parse(String(inviteInit.body))).toEqual(inviteInput);
  });

  it("atualiza e exclui usuário", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => sampleUser,
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 204,
        json: async () => undefined,
      });
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      updateTeamUser("user-1", { is_active: false }),
    ).resolves.toEqual(sampleUser);
    const [updateUrl, updateInit] = fetchCall(
      fetchMock as unknown as ReturnType<typeof mockFetch>,
      0,
    );
    expect(updateUrl).toContain("/api/v1/users/user-1");
    expect(updateInit.method).toBe("PATCH");
    expect(JSON.parse(String(updateInit.body))).toEqual({ is_active: false });

    await expect(deleteTeamUser("user-1")).resolves.toBeUndefined();
    const [deleteUrl, deleteInit] = fetchCall(
      fetchMock as unknown as ReturnType<typeof mockFetch>,
      1,
    );
    expect(deleteUrl).toContain("/api/v1/users/user-1");
    expect(deleteInit.method).toBe("DELETE");
  });
});
