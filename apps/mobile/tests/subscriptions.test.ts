import { afterEach, describe, expect, it, vi } from "vitest";

import type { Me } from "../src/api";
import { darkColors } from "../src/theme";
import {
  cancelSubscription,
  createClientSubscription,
  createSubscriptionPlan,
  deleteSubscription,
  deleteSubscriptionPlan,
  getSubscriptionPlans,
  getSubscriptions,
  updateSubscriptionPlan,
} from "../src/modules/subscriptions/api";
import {
  billingCycleLabel,
  billingCycleSuffix,
  canAccessSubscriptions,
  canCancelSubscription,
  canDeleteSubscription,
  formatAllowedWeekdays,
  formatPlanItemLabel,
  formatQuotaUsage,
  normalizeAllowedWeekdays,
  subscriptionStatusLabel,
  subscriptionStatusTone,
  validatePlanDraft,
  validatePlanUpdateDraft,
  weekdayLabel,
} from "../src/modules/subscriptions/helpers";
import { subscriptionsText } from "../src/modules/subscriptions/i18n";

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

function makeMe(overrides: Partial<Me> = {}): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "OWNER",
    business_profile: "SALON",
    can_manage_ai_inbox: true,
    ...overrides,
  };
}

describe("gating de assinaturas", () => {
  it("exige gestor e capability subscriptions", () => {
    expect(canAccessSubscriptions(makeMe())).toBe(true);
    expect(
      canAccessSubscriptions(
        makeMe({ role: "ADMIN", capabilities: { subscriptions: false } }),
      ),
    ).toBe(false);
    expect(
      canAccessSubscriptions(
        makeMe({ role: "COLLABORATOR", capabilities: { subscriptions: true } }),
      ),
    ).toBe(false);
    expect(canAccessSubscriptions(null)).toBe(false);
  });

  it("usa o preset do perfil quando a API não envia capabilities", () => {
    expect(
      canAccessSubscriptions(makeMe({ business_profile: "MEDICAL_CLINIC" })),
    ).toBe(false);
    expect(
      canAccessSubscriptions(
        makeMe({
          business_profile: "MEDICAL_CLINIC",
          capabilities: { subscriptions: true },
        }),
      ),
    ).toBe(true);
  });
});

describe("rótulos e helpers de assinaturas", () => {
  it("traduz status, ciclo e dias da semana em três locales", () => {
    expect(subscriptionStatusLabel("ACTIVE")).toBe("Ativa");
    expect(subscriptionStatusLabel("PENDING_PAYMENT", "en-US")).toBe(
      "Awaiting payment",
    );
    expect(subscriptionStatusLabel("CANCELLED", "es-ES")).toBe("Cancelada");
    expect(subscriptionStatusLabel("CUSTOM")).toBe("CUSTOM");

    expect(billingCycleLabel("MONTHLY")).toBe("Mensal");
    expect(billingCycleLabel("QUARTERLY", "en-US")).toBe("Quarterly");
    expect(billingCycleSuffix("MONTHLY", "en-US")).toBe("per month");
    expect(billingCycleSuffix("QUARTERLY", "es-ES")).toBe("por trimestre");

    expect(weekdayLabel(0)).toBe("Seg");
    expect(weekdayLabel(3, "en-US")).toBe("Thu");
    expect(weekdayLabel(6, "es-ES")).toBe("Dom");
    expect(weekdayLabel(9)).toBe("9");
    expect(formatAllowedWeekdays([5, 1, 3])).toBe("Ter, Qui, Sáb");
    expect(formatAllowedWeekdays([1, 3], "en-US")).toBe("Tue, Thu");
    expect(formatAllowedWeekdays(null)).toBe("Todos os dias");
    expect(subscriptionsText("es-ES", "tabPlans", "Planos")).toBe("Planes");
  });

  it("normaliza dias permitidos removendo inválidos e duplicados", () => {
    expect(normalizeAllowedWeekdays([5, 1, 1, 9, -1])).toEqual([1, 5]);
    expect(normalizeAllowedWeekdays([])).toBeNull();
    expect(normalizeAllowedWeekdays([-1, 7])).toBeNull();
    expect(normalizeAllowedWeekdays(null)).toBeNull();
  });

  it("formata cotas e itens do plano", () => {
    expect(
      formatQuotaUsage({
        service_name: "Corte",
        used: 2,
        uses_per_cycle: 4,
      }),
    ).toBe("Corte: 2/4");

    const item = {
      service_id: "svc-1",
      uses_per_cycle: 4,
      min_interval_days: 7,
      allowed_weekdays: [1, 3],
    };
    expect(formatPlanItemLabel(item, "Corte")).toBe(
      "Corte: 4x · intervalo mín. 7d · Ter, Qui",
    );
    expect(formatPlanItemLabel(item, "Corte", "en-US")).toBe(
      "Corte: 4x · min. interval 7d · Tue, Thu",
    );
    expect(
      formatPlanItemLabel(
        { ...item, min_interval_days: null, allowed_weekdays: null },
        "Corte",
      ),
    ).toBe("Corte: 4x");
  });

  it("aplica tons de status e regras de ação", () => {
    expect(subscriptionStatusTone("ACTIVE", darkColors)).toEqual({
      background: darkColors.successSoft,
      color: darkColors.success,
    });
    expect(subscriptionStatusTone("PENDING_PAYMENT", darkColors)).toEqual({
      background: darkColors.warningSoft,
      color: darkColors.warning,
    });
    expect(subscriptionStatusTone("CANCELLED", darkColors)).toEqual({
      background: darkColors.neutralSoft,
      color: darkColors.muted,
    });
    expect(canCancelSubscription({ status: "ACTIVE" })).toBe(true);
    expect(canCancelSubscription({ status: "PENDING_PAYMENT" })).toBe(true);
    expect(canCancelSubscription({ status: "CANCELLED" })).toBe(false);
    expect(canDeleteSubscription({ status: "CANCELLED" })).toBe(true);
    expect(canDeleteSubscription({ status: "EXPIRED" })).toBe(true);
    expect(canDeleteSubscription({ status: "ACTIVE" })).toBe(false);
  });
});

describe("validação de planos de assinatura", () => {
  it("normaliza dinheiro e itens do novo plano", () => {
    const result = validatePlanDraft({
      name: " Clube ",
      description: " Benefícios ",
      price: "149,90",
      billing_cycle: "MONTHLY",
      items: [
        {
          service_id: "svc-1",
          uses_per_cycle: "4",
          min_interval_days: "7",
          allowed_weekdays: [5, 1, 1],
        },
      ],
    });
    expect(result).toEqual({
      ok: true,
      value: {
        name: "Clube",
        description: "Benefícios",
        price: "149.90",
        billing_cycle: "MONTHLY",
        items: [
          {
            service_id: "svc-1",
            uses_per_cycle: 4,
            min_interval_days: 7,
            allowed_weekdays: [1, 5],
          },
        ],
      },
    });
  });

  it("rejeita dados inválidos com mensagens amigáveis", () => {
    const base = {
      name: "Plano",
      description: "",
      price: "100,00",
      billing_cycle: "MONTHLY" as const,
      items: [
        {
          service_id: "svc-1",
          uses_per_cycle: "2",
          min_interval_days: "",
          allowed_weekdays: [],
        },
      ],
    };
    expect(validatePlanDraft({ ...base, name: "x" })).toEqual({
      ok: false,
      message: "Informe um nome com pelo menos 2 caracteres.",
    });
    expect(validatePlanDraft({ ...base, price: "abc" })).toEqual({
      ok: false,
      message: "Informe um preço válido (ex.: 149,90).",
    });
    expect(validatePlanDraft({ ...base, items: [] })).toEqual({
      ok: false,
      message: "Adicione pelo menos um serviço ao plano.",
    });
    expect(
      validatePlanDraft({
        ...base,
        items: [{ ...base.items[0], service_id: "" }],
      }),
    ).toEqual({
      ok: false,
      message: "Selecione um serviço em todos os itens.",
    });
    expect(
      validatePlanDraft({
        ...base,
        items: [base.items[0], base.items[0]],
      }),
    ).toEqual({
      ok: false,
      message: "Cada serviço pode aparecer apenas uma vez no plano.",
    });
    expect(
      validatePlanDraft({
        ...base,
        items: [{ ...base.items[0], uses_per_cycle: "101" }],
      }),
    ).toEqual({
      ok: false,
      message: "Informe usos por ciclo entre 1 e 100.",
    });
    expect(
      validatePlanDraft({
        ...base,
        items: [{ ...base.items[0], min_interval_days: "366" }],
      }),
    ).toEqual({
      ok: false,
      message: "Informe um intervalo entre 0 e 365 dias.",
    });
  });

  it("permite plano grátis e edita apenas metadados", () => {
    const result = validatePlanUpdateDraft({
      name: "Clube",
      description: " ",
      price: "0",
      billing_cycle: "QUARTERLY",
    });
    expect(result).toEqual({
      ok: true,
      value: {
        name: "Clube",
        description: null,
        price: "0.00",
        billing_cycle: "QUARTERLY",
      },
    });
    const invalid = validatePlanUpdateDraft({
      name: "Clube",
      description: "",
      price: "-10",
      billing_cycle: "MONTHLY",
    });
    expect(invalid.ok).toBe(false);
  });
});

describe("client de API de assinaturas", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("lista assinaturas autenticado", async () => {
    const data = [{ id: "sub-1", client_name: "Maria" }];
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => data,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getSubscriptions()).resolves.toEqual(data);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/subscriptions");
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("contrata plano para cliente com payload plan_id", async () => {
    const created = { id: "sub-1", client_name: "Maria", status: "ACTIVE" };
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 201,
      json: async () => created,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createClientSubscription("client-1", "plan-1"),
    ).resolves.toEqual(created);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/clients/client-1/subscriptions");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({ plan_id: "plan-1" });
  });

  it("cria, atualiza e exclui planos", async () => {
    const plan = { id: "plan-1", name: "Clube", price: "149.90" };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => [plan],
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 201,
        json: async () => plan,
      })
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => ({ ...plan, is_active: false }),
      })
      .mockResolvedValueOnce({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);

    await expect(getSubscriptionPlans()).resolves.toEqual([plan]);
    await expect(
      createSubscriptionPlan({
        name: "Clube",
        price: "149.90",
        billing_cycle: "MONTHLY",
        items: [
          {
            service_id: "svc-1",
            uses_per_cycle: 4,
            min_interval_days: null,
            allowed_weekdays: null,
          },
        ],
      }),
    ).resolves.toEqual(plan);
    await expect(
      updateSubscriptionPlan("plan-1", { is_active: false }),
    ).resolves.toEqual({ ...plan, is_active: false });
    await expect(deleteSubscriptionPlan("plan-1")).resolves.toBeUndefined();

    const createCall = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(createCall[0]).toContain("/api/v1/subscription-plans");
    expect(createCall[1].method).toBe("POST");
    expect(JSON.parse(String(createCall[1].body))).toMatchObject({
      name: "Clube",
      price: "149.90",
      billing_cycle: "MONTHLY",
    });
    const updateCall = fetchMock.mock.calls[2] as unknown as [
      string,
      RequestInit,
    ];
    expect(updateCall[0]).toContain("/api/v1/subscription-plans/plan-1");
    expect(updateCall[1].method).toBe("PATCH");
    expect(JSON.parse(String(updateCall[1].body))).toEqual({
      is_active: false,
    });
    const deleteCall = fetchMock.mock.calls[3] as unknown as [
      string,
      RequestInit,
    ];
    expect(deleteCall[0]).toContain("/api/v1/subscription-plans/plan-1");
    expect(deleteCall[1].method).toBe("DELETE");
  });

  it("cancela e exclui assinatura", async () => {
    const canceled = { id: "sub-1", status: "CANCELLED" };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({
        ok: true,
        status: 200,
        json: async () => canceled,
      })
      .mockResolvedValueOnce({ ok: true, status: 204 });
    vi.stubGlobal("fetch", fetchMock);

    await expect(cancelSubscription("sub-1")).resolves.toEqual(canceled);
    await expect(deleteSubscription("sub-1")).resolves.toBeUndefined();
    const cancelCall = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(cancelCall[0]).toContain("/api/v1/subscriptions/sub-1/cancel");
    expect(cancelCall[1].method).toBe("POST");
    const deleteCall = fetchMock.mock.calls[1] as unknown as [
      string,
      RequestInit,
    ];
    expect(deleteCall[0]).toContain("/api/v1/subscriptions/sub-1");
    expect(deleteCall[1].method).toBe("DELETE");
  });
});
