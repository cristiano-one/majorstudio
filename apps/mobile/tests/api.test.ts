import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createService,
  getFinancialAccountOptions,
  getTenantProfile,
} from "../src/api";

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

describe("client de API financeiro", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("busca opções de contas para lançamentos", async () => {
    const options = [
      { id: "acc-1", name: "Caixa", type: "CASH", is_active: true },
      { id: "acc-2", name: "Banco", type: "BANK", is_active: false },
    ];
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => options,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getFinancialAccountOptions()).resolves.toEqual(options);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/finance/accounts/options");
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("busca o perfil de negócio do tenant", async () => {
    const profile = {
      business_profile: "SALON",
      capabilities: { medical_records: false, packages: true },
      terminology: {
        service_term: "SERVICE",
        customer_term: "CLIENT",
        business_term: "SALON",
      },
      starter_services: [
        {
          name: "Corte feminino",
          description: "Corte e finalização",
          duration_minutes: 45,
          buffer_minutes: 0,
          price: "80.00",
          cost: "0.00",
        },
      ],
    };
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => profile,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getTenantProfile()).resolves.toEqual(profile);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/tenants/profile");
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("cria serviço com payload padrão do catálogo", async () => {
    const created = {
      id: "svc-1",
      name: "Corte feminino",
      description: "Corte e finalização",
      duration_minutes: 45,
      price: "80.00",
      cost: "0.00",
      is_active: true,
    };
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 201,
      json: async () => created,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      createService({
        name: "Corte feminino",
        description: "Corte e finalização",
        duration_minutes: 45,
        buffer_minutes: 0,
        price: "80.00",
        cost: "0.00",
      }),
    ).resolves.toEqual(created);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/services");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual({
      name: "Corte feminino",
      description: "Corte e finalização",
      duration_minutes: 45,
      buffer_minutes: 0,
      price: "80.00",
      cost: "0.00",
      requires_deposit: false,
      deposit_amount: null,
      show_average_price: true,
      is_active: true,
    });
  });
});
