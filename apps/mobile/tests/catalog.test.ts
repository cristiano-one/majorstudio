import { afterEach, describe, expect, it, vi } from "vitest";

import {
  createPackage,
  createService,
  deletePackage,
  deleteService,
  getPackages,
  updatePackage,
  updateService,
} from "../src/modules/catalog/api";
import {
  buildPackageCreatePayload,
  buildPackageUpdatePayload,
  buildServicePayload,
  commissionText,
  emptyPackageForm,
  emptyServiceForm,
  packageComposition,
  packageToFormValues,
  parsePackageItems,
  parseStrictInteger,
  serviceToFormValues,
  type Package,
  type PackageFormValues,
  type ServiceFormValues,
} from "../src/modules/catalog/helpers";
import { catalogMessage } from "../src/modules/catalog/messages";
import type { Service } from "../src/api";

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

function mockFetchJson(payload: unknown, status = 200) {
  const fetchMock = vi.fn(async () => ({
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  }));
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function validServiceForm(
  overrides: Partial<ServiceFormValues> = {},
): ServiceFormValues {
  return {
    name: " Corte feminino ",
    description: " Corte e finalização ",
    duration: "45",
    buffer: "10",
    price: "R$ 120,50",
    cost: "12,25",
    commissionPercentage: "30",
    commissionBase: "NET",
    requiresDeposit: true,
    depositAmount: "30,00",
    showAveragePrice: false,
    isActive: true,
    ...overrides,
  };
}

describe("catálogo — helpers", () => {
  it("converte serviço para formulário e preserva strings de dinheiro", () => {
    const service: Service = {
      id: "svc-1",
      name: "Corte feminino",
      description: "Corte e finalização",
      duration_minutes: 45,
      buffer_minutes: 10,
      price: "80.00",
      cost: "12.50",
      commission_percentage: "40.00",
      commission_base: "NET",
      requires_deposit: true,
      deposit_amount: "30.00",
      show_average_price: false,
      is_active: false,
    };
    expect(serviceToFormValues(service)).toEqual({
      name: "Corte feminino",
      description: "Corte e finalização",
      duration: "45",
      buffer: "10",
      price: "80.00",
      cost: "12.50",
      commissionPercentage: "40.00",
      commissionBase: "NET",
      requiresDeposit: true,
      depositAmount: "30.00",
      showAveragePrice: false,
      isActive: false,
    });
    expect(emptyServiceForm()).toMatchObject({
      duration: "60",
      buffer: "0",
      commissionBase: "GROSS",
      requiresDeposit: false,
      showAveragePrice: true,
      isActive: true,
    });
  });

  it("valida e normaliza o payload de serviço sem float", () => {
    const result = buildServicePayload(validServiceForm());
    expect(result.ok).toBe(true);
    if (!result.ok) throw new Error("payload deveria ser válido");
    expect(result.payload).toEqual({
      name: "Corte feminino",
      description: "Corte e finalização",
      duration_minutes: 45,
      buffer_minutes: 10,
      price: "120.50",
      cost: "12.25",
      commission_percentage: "30.00",
      commission_base: "NET",
      requires_deposit: true,
      deposit_amount: "30.00",
      show_average_price: false,
      is_active: true,
    });
  });

  it("trata campos opcionais e zero permitido no serviço", () => {
    const result = buildServicePayload(
      validServiceForm({
        description: "   ",
        price: "0",
        cost: "",
        commissionPercentage: "",
        requiresDeposit: false,
        depositAmount: "999,99",
        commissionBase: "GROSS",
      }),
    );
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.payload.description).toBeNull();
    expect(result.payload.price).toBe("0.00");
    expect(result.payload.cost).toBe("0.00");
    expect(result.payload.commission_percentage).toBeNull();
    expect(result.payload.requires_deposit).toBe(false);
    expect(result.payload.deposit_amount).toBeNull();

    const commission100 = buildServicePayload(
      validServiceForm({ commissionPercentage: "100" }),
    );
    expect(commission100.ok).toBe(true);
    if (commission100.ok) {
      expect(commission100.payload.commission_percentage).toBe("100.00");
    }
  });

  it("rejeita dados inválidos do serviço com chaves amigáveis", () => {
    const cases: [Partial<ServiceFormValues>, string][] = [
      [{ name: "A" }, "validationName"],
      [{ description: "x".repeat(2001) }, "validationDescription"],
      [{ duration: "4" }, "validationDuration"],
      [{ duration: "45.5" }, "validationDuration"],
      [{ duration: "1441" }, "validationDuration"],
      [{ buffer: "241" }, "validationBuffer"],
      [{ buffer: "-1" }, "validationBuffer"],
      [{ price: "abc" }, "validationPrice"],
      [{ price: "" }, "validationPrice"],
      [{ cost: "abc" }, "validationCost"],
      [{ commissionPercentage: "100,01" }, "validationCommission"],
      [{ commissionPercentage: "abc" }, "validationCommission"],
      [{ requiresDeposit: true, depositAmount: "0" }, "validationDeposit"],
      [{ requiresDeposit: true, depositAmount: "abc" }, "validationDeposit"],
      [
        { commissionBase: "BAD" as ServiceFormValues["commissionBase"] },
        "validationBase",
      ],
    ];
    for (const [override, errorKey] of cases) {
      const result = buildServicePayload(validServiceForm(override));
      expect(result).toEqual({ ok: false, errorKey });
    }
  });

  it("monta pacote com composição validada e atualização sem itens", () => {
    const createForm: PackageFormValues = {
      name: " Combo ",
      description: " Pacote completo ",
      totalPrice: "R$ 199,90",
      isActive: true,
      items: { "svc-1": "2", "svc-2": "1", "svc-3": "0", "svc-4": "" },
    };
    const created = buildPackageCreatePayload(createForm);
    expect(created.ok).toBe(true);
    if (!created.ok) return;
    expect(created.payload).toEqual({
      name: "Combo",
      description: "Pacote completo",
      total_price: "199.90",
      is_active: true,
      items: [
        { service_id: "svc-1", quantity: 2 },
        { service_id: "svc-2", quantity: 1 },
      ],
    });

    const updated = buildPackageUpdatePayload({
      ...createForm,
      name: "Combo novo",
      description: "",
      totalPrice: "0",
      items: { "svc-1": "abc" },
    });
    expect(updated.ok).toBe(true);
    if (!updated.ok) return;
    expect(updated.payload).toEqual({
      name: "Combo novo",
      description: null,
      total_price: "0.00",
      is_active: true,
    });
    expect(Object.prototype.hasOwnProperty.call(updated.payload, "items")).toBe(
      false,
    );

    const noItems = buildPackageCreatePayload({
      ...createForm,
      items: { "svc-1": "0", "svc-2": "" },
    });
    expect(noItems).toEqual({ ok: false, errorKey: "validationItems" });

    const badQuantity = buildPackageCreatePayload({
      ...createForm,
      items: { "svc-1": "101" },
    });
    expect(badQuantity).toEqual({
      ok: false,
      errorKey: "validationItemQuantity",
    });

    const badPrice = buildPackageCreatePayload({
      ...createForm,
      totalPrice: "abc",
    });
    expect(badPrice).toEqual({
      ok: false,
      errorKey: "validationTotalPrice",
    });
  });

  it("valida itens de pacote isoladamente", () => {
    expect(
      parsePackageItems({ "svc-1": " 2 ", "svc-2": "0", "svc-3": "" }),
    ).toEqual({
      ok: true,
      payload: [{ service_id: "svc-1", quantity: 2 }],
    });
    expect(parsePackageItems({ "svc-1": "1.5" })).toEqual({
      ok: false,
      errorKey: "validationItemQuantity",
    });
    expect(parsePackageItems({})).toEqual({
      ok: false,
      errorKey: "validationItems",
    });
  });

  it("converte pacote para formulário e formata composição/comissão", () => {
    const pkg: Package = {
      id: "pkg-1",
      tenant_id: "tenant-1",
      name: "Combo",
      description: null,
      total_price: "199.90",
      is_active: true,
      items: [
        { id: "pi-1", service_id: "svc-1", quantity: 2 },
        { id: "pi-2", service_id: "svc-2", quantity: 1 },
      ],
    };
    expect(packageToFormValues(pkg)).toEqual({
      name: "Combo",
      description: "",
      totalPrice: "199.90",
      isActive: true,
      items: { "svc-1": "2", "svc-2": "1" },
    });
    expect(emptyPackageForm()).toEqual({
      name: "",
      description: "",
      totalPrice: "0.00",
      isActive: true,
      items: {},
    });
    expect(
      packageComposition(
        pkg.items,
        [
          { id: "svc-1", name: "Corte" },
          { id: "other", name: "Outro" },
        ],
        "Serviço",
      ),
    ).toBe("Corte ×2 · Serviço ×1");
    expect(commissionText("30.00", "Bruto")).toBe("30.00% · Bruto");
    expect(commissionText(null, "Bruto")).toBe("—");
    expect(parseStrictInteger(" 42 ")).toBe(42);
    expect(parseStrictInteger("4.2")).toBeNull();
  });

  it("traduz mensagens locais em pt-BR, en-US e es-ES", () => {
    expect(catalogMessage("pt-BR", "title")).toBe("Catálogo");
    expect(catalogMessage("en-US", "title")).toBe("Catalog");
    expect(catalogMessage("es-ES", "newPackage")).toBe("Nuevo paquete");
    expect(
      catalogMessage("pt-BR", "serviceCount", { count: 3 }),
    ).toBe("3 serviço(s)");
  });
});

describe("catálogo — API", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("lista pacotes", async () => {
    const packages = [
      {
        id: "pkg-1",
        tenant_id: "tenant-1",
        name: "Combo",
        description: null,
        total_price: "199.90",
        is_active: true,
        items: [],
      },
    ];
    const fetchMock = mockFetchJson(packages);
    await expect(getPackages()).resolves.toEqual(packages);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/packages");
    expect(init.method).toBeUndefined();
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });

  it("cria serviço com todos os campos do catálogo", async () => {
    const payload = {
      name: "Corte",
      description: null,
      duration_minutes: 45,
      buffer_minutes: 10,
      price: "120.50",
      cost: "12.25",
      commission_percentage: "30.00",
      commission_base: "NET" as const,
      requires_deposit: false,
      deposit_amount: null,
      show_average_price: true,
      is_active: true,
    };
    const created = { id: "svc-1", ...payload };
    const fetchMock = mockFetchJson(created, 201);
    await expect(createService(payload)).resolves.toEqual(created);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/services");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual(payload);
  });

  it("atualiza e exclui serviço", async () => {
    const updated = { id: "svc-1", is_active: false };
    let fetchMock = mockFetchJson(updated);
    await expect(
      updateService("svc-1", { is_active: false }),
    ).resolves.toEqual(updated);
    let [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/services/svc-1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toEqual({ is_active: false });

    fetchMock = mockFetchJson(undefined, 204);
    await expect(deleteService("svc-1")).resolves.toBeUndefined();
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/services/svc-1");
    expect(init.method).toBe("DELETE");
  });

  it("cria, atualiza e exclui pacote", async () => {
    const createPayload = {
      name: "Combo",
      description: null,
      total_price: "199.90",
      items: [{ service_id: "svc-1", quantity: 2 }],
      is_active: true,
    };
    const pkg = { id: "pkg-1", tenant_id: "tenant-1", ...createPayload };
    let fetchMock = mockFetchJson(pkg, 201);
    await expect(createPackage(createPayload)).resolves.toEqual(pkg);
    let [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/packages");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual(createPayload);

    fetchMock = mockFetchJson({ ...pkg, is_active: false });
    await updatePackage("pkg-1", { is_active: false });
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/packages/pkg-1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toEqual({ is_active: false });

    fetchMock = mockFetchJson(undefined, 204);
    await expect(deletePackage("pkg-1")).resolves.toBeUndefined();
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/packages/pkg-1");
    expect(init.method).toBe("DELETE");
  });
});
