import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  SYSTEM_STEP_UP_ACTIONS,
  SYSTEM_STEP_UP_HEADER,
  SYSTEM_UNAUTHORIZED_EVENT,
  blockSystemTenant,
  cancelSystemTenant,
  downloadSystemBillingExport,
  getSystemBillingDashboard,
  getSystemPayments,
  getSystemTenants,
  getSystemToken,
  reactivateSystemTenant,
  recordSystemPayment,
  setSystemToken,
  unblockSystemTenant,
  updateSystemBilling,
  updateSystemProfile,
} from "../lib/system-api";

const tenantId = "11111111-1111-1111-1111-111111111111";

const sessionValues = new Map<string, string>();
const localValues = new Map<string, string>();

function createStorage(values: Map<string, string>): Storage {
  return {
    get length() {
      return values.size;
    },
    clear: () => values.clear(),
    getItem: (key: string) => values.get(key) ?? null,
    key: (index: number) => Array.from(values.keys())[index] ?? null,
    removeItem: (key: string) => {
      values.delete(key);
    },
    setItem: (key: string, value: string) => {
      values.set(key, String(value));
    },
  };
}

Object.defineProperty(window, "sessionStorage", {
  configurable: true,
  value: createStorage(sessionValues),
});
Object.defineProperty(window, "localStorage", {
  configurable: true,
  value: createStorage(localValues),
});

const billingInput = {
  plan_name: "Profissional",
  monthly_price: "199.90",
  due_day: 10,
  grace_days: 5,
  paid_until: "2027-01-10",
  closing_day: 20,
  contract_started_on: "2026-01-01",
  contract_ends_on: "2027-01-01",
};

const paymentInput = {
  amount: "199.90",
  paid_at: "2026-12-30",
  paid_until: "2027-01-30",
  method: "PIX" as const,
  reference: null,
  notes: null,
};

type MutationCase = {
  name: string;
  action: string;
  run: (stepUpToken: string) => Promise<unknown>;
  method: "PATCH" | "POST";
  path: string;
  body: unknown;
};

const mutationCases: MutationCase[] = [
  {
    name: "updateSystemProfile",
    action: SYSTEM_STEP_UP_ACTIONS.updateProfile,
    run: (stepUpToken) =>
      updateSystemProfile(tenantId, "GENERAL", stepUpToken),
    method: "PATCH",
    path: `/api/v1/system/tenants/${tenantId}/profile`,
    body: { business_profile: "GENERAL" },
  },
  {
    name: "updateSystemBilling",
    action: SYSTEM_STEP_UP_ACTIONS.updateBilling,
    run: (stepUpToken) =>
      updateSystemBilling(tenantId, billingInput, stepUpToken),
    method: "PATCH",
    path: `/api/v1/system/tenants/${tenantId}/billing`,
    body: billingInput,
  },
  {
    name: "recordSystemPayment",
    action: SYSTEM_STEP_UP_ACTIONS.recordPayment,
    run: (stepUpToken) =>
      recordSystemPayment(tenantId, paymentInput, stepUpToken),
    method: "POST",
    path: `/api/v1/system/tenants/${tenantId}/billing/payments`,
    body: paymentInput,
  },
  {
    name: "blockSystemTenant",
    action: SYSTEM_STEP_UP_ACTIONS.blockTenant,
    run: (stepUpToken) =>
      blockSystemTenant(tenantId, "inadimplência", stepUpToken),
    method: "POST",
    path: `/api/v1/system/tenants/${tenantId}/billing/block`,
    body: { reason: "inadimplência" },
  },
  {
    name: "unblockSystemTenant",
    action: SYSTEM_STEP_UP_ACTIONS.unblockTenant,
    run: (stepUpToken) =>
      unblockSystemTenant(tenantId, "2027-01-15", stepUpToken),
    method: "POST",
    path: `/api/v1/system/tenants/${tenantId}/billing/unblock`,
    body: { access_override_until: "2027-01-15" },
  },
  {
    name: "cancelSystemTenant",
    action: SYSTEM_STEP_UP_ACTIONS.cancelTenant,
    run: (stepUpToken) =>
      cancelSystemTenant(tenantId, "  encerramento  ", stepUpToken),
    method: "POST",
    path: `/api/v1/system/tenants/${tenantId}/billing/cancel`,
    body: { reason: "encerramento" },
  },
  {
    name: "reactivateSystemTenant",
    action: SYSTEM_STEP_UP_ACTIONS.reactivateTenant,
    run: (stepUpToken) =>
      reactivateSystemTenant(tenantId, null, stepUpToken),
    method: "POST",
    path: `/api/v1/system/tenants/${tenantId}/billing/reactivate`,
    body: {},
  },
];

function mockFetchJson(body: unknown = {}, status = 200) {
  const response = {
    ok: status >= 200 && status < 300,
    status,
    headers: new Headers(),
    json: async () => body,
  };
  const fetchMock = vi.fn(
    async (_input: string, _init?: RequestInit) => response,
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function requestHeaders(init?: RequestInit): Record<string, string> {
  return (init?.headers ?? {}) as Record<string, string>;
}

function hasStepUpHeader(headers: Record<string, string>): boolean {
  const expected = SYSTEM_STEP_UP_HEADER.toLowerCase();
  return Object.keys(headers).some((key) => key.toLowerCase() === expected);
}

describe("system step-up token", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
    window.localStorage.clear();
    setSystemToken("master-session-token");
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("usa os nomes de action esperados pelo backend", () => {
    expect(SYSTEM_STEP_UP_HEADER).toBe("X-System-Step-Up-Token");
    expect(SYSTEM_STEP_UP_ACTIONS).toEqual({
      updateProfile: "tenant.profile",
      updateBilling: "tenant.billing",
      recordPayment: "tenant.payment",
      blockTenant: "tenant.block",
      unblockTenant: "tenant.unblock",
      cancelTenant: "tenant.cancel",
      reactivateTenant: "tenant.reactivate",
    });
  });

  for (const item of mutationCases) {
    it(`${item.name} envia X-System-Step-Up-Token com trim e sem alterar a rota`, async () => {
      const fetchMock = mockFetchJson({});
      await item.run("  step-up-token-123  ");

      expect(fetchMock).toHaveBeenCalledTimes(1);
      const [path, init] = fetchMock.mock.calls[0];
      expect(path).toBe(item.path);
      expect(init?.method).toBe(item.method);
      expect(JSON.parse(String(init?.body))).toEqual(item.body);

      const headers = requestHeaders(init);
      expect(headers[SYSTEM_STEP_UP_HEADER]).toBe("step-up-token-123");
      expect(headers["X-System-Token"]).toBe("master-session-token");
    });

    it(`${item.name} falha fechado sem chamar a API quando o token é vazio`, async () => {
      const fetchMock = mockFetchJson({});
      await expect(item.run("   ")).rejects.toMatchObject({
        name: "SystemApiError",
        status: 400,
      });
      expect(fetchMock).not.toHaveBeenCalled();
    });
  }

  it("falha fechado em runtime quando chamada legada omite o token", async () => {
    const fetchMock = mockFetchJson({});
    const legacyBlock = blockSystemTenant as unknown as (
      tenantId: string,
      reason: string,
    ) => Promise<unknown>;
    const legacyUnblock = unblockSystemTenant as unknown as (
      tenantId: string,
      accessOverrideUntil?: string | null,
    ) => Promise<unknown>;
    const legacyReactivate = reactivateSystemTenant as unknown as (
      tenantId: string,
      accessOverrideUntil?: string | null,
    ) => Promise<unknown>;

    await expect(legacyBlock(tenantId, "motivo")).rejects.toMatchObject({
      name: "SystemApiError",
      status: 400,
    });
    await expect(
      legacyUnblock(tenantId, "2027-01-15"),
    ).rejects.toMatchObject({ name: "SystemApiError", status: 400 });
    await expect(legacyReactivate(tenantId)).rejects.toMatchObject({
      name: "SystemApiError",
      status: 400,
    });
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("não envia o header step-up em GETs de tenants, pagamentos e dashboard", async () => {
    const fetchMock = mockFetchJson([]);
    await getSystemTenants();
    await getSystemPayments(tenantId);

    expect(fetchMock).toHaveBeenCalledTimes(2);
    for (const call of fetchMock.mock.calls) {
      const headers = requestHeaders(call[1]);
      expect(headers["X-System-Token"]).toBe("master-session-token");
      expect(hasStepUpHeader(headers)).toBe(false);
    }

    const dashboardFetch = mockFetchJson({});
    await getSystemBillingDashboard({ from: "2026-01-01" });
    const dashboardHeaders = requestHeaders(dashboardFetch.mock.calls[0][1]);
    expect(hasStepUpHeader(dashboardHeaders)).toBe(false);
  });

  it("não envia o header step-up na exportação do dashboard", async () => {
    const response = {
      ok: true,
      status: 200,
      headers: new Headers({
        "Content-Disposition": 'attachment; filename="clinicas.csv"',
      }),
      blob: async () => new Blob(["id,status"]),
    };
    const fetchMock = vi.fn(
      async (_input: string, _init?: RequestInit) => response,
    );
    vi.stubGlobal("fetch", fetchMock);
    const createObjectURL = vi.fn(() => "blob:mock");
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      configurable: true,
      value: createObjectURL,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      configurable: true,
      value: revokeObjectURL,
    });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
      () => undefined,
    );

    await downloadSystemBillingExport({ from: "2026-01-01" }, "csv");
    const headers = requestHeaders(fetchMock.mock.calls[0][1]);
    expect(headers["X-System-Token"]).toBe("master-session-token");
    expect(hasStepUpHeader(headers)).toBe(false);
  });

  it("propaga erro 403 da API mantendo a sessão master para tentar de novo", async () => {
    mockFetchJson({ detail: "Token de autorização inválido ou expirado" }, 403);
    const unauthorizedEvents: Event[] = [];
    const listener = (event: Event) => unauthorizedEvents.push(event);
    window.addEventListener(SYSTEM_UNAUTHORIZED_EVENT, listener);
    try {
      await expect(
        recordSystemPayment(tenantId, paymentInput, "token-expirado"),
      ).rejects.toMatchObject({
        name: "SystemApiError",
        message: "Token de autorização inválido ou expirado",
        status: 403,
      });
      expect(getSystemToken()).toBe("master-session-token");
      expect(unauthorizedEvents).toHaveLength(0);
    } finally {
      window.removeEventListener(SYSTEM_UNAUTHORIZED_EVENT, listener);
    }
  });

  it("não persiste o token step-up em localStorage nem sessionStorage", async () => {
    mockFetchJson({});
    const secret = "step-up-nao-persistir";
    await recordSystemPayment(tenantId, paymentInput, secret);

    const stored = [
      ...Array.from({ length: window.sessionStorage.length }, (_, index) => {
        const key = window.sessionStorage.key(index);
        return key ? window.sessionStorage.getItem(key) : null;
      }),
      ...Array.from({ length: window.localStorage.length }, (_, index) => {
        const key = window.localStorage.key(index);
        return key ? window.localStorage.getItem(key) : null;
      }),
    ];
    expect(stored.some((value) => value?.includes(secret))).toBe(false);
    expect(window.localStorage.length).toBe(0);
  });
});
