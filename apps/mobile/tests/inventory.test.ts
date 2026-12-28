import { afterEach, describe, expect, it, vi } from "vitest";

import type { InventoryItem } from "../src/api";
import {
  addStockMovement,
  createInventoryItem,
  deleteInventoryItem,
  deleteStockMovement,
  getStockMovements,
  updateInventoryItem,
} from "../src/modules/inventory/api";
import {
  buildInventoryItemCreatePayload,
  buildInventoryItemUpdatePayload,
  buildStockMovementPayload,
  documentTypeLabel,
  emptyMovementForm,
  filterInventoryItems,
  formatQuantity,
  inventoryItemToFormValues,
  inventoryKindLabel,
  inventoryKpis,
  movementDocumentLabel,
  movementKindLabel,
  normalizeQuantityInput,
  paymentMethodLabel,
  type InventoryItemFormValues,
  type MovementFormValues,
  type StockDocumentType,
  type StockMovement,
  type StockPaymentMethod,
} from "../src/modules/inventory/helpers";
import { inventoryMessage } from "../src/modules/inventory/messages";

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

function validItemForm(
  overrides: Partial<InventoryItemFormValues> = {},
): InventoryItemFormValues {
  return {
    name: " Shampoo ",
    sku: " SKU-1 ",
    kind: "PRODUCT",
    unit: " un ",
    quantity: "10",
    minQuantity: "2",
    unitCost: "R$ 15,50",
    salePrice: "30,00",
    commissionPercentage: "10",
    commissionBase: "GROSS",
    isActive: true,
    ...overrides,
  };
}

function validMovementForm(
  overrides: Partial<MovementFormValues> = {},
): MovementFormValues {
  return {
    ...emptyMovementForm(),
    quantity: "5",
    reason: " Compra ",
    ...overrides,
  };
}

describe("estoque — helpers", () => {
  it("normaliza quantidades com até 3 casas sem float", () => {
    expect(normalizeQuantityInput("1,5")).toBe("1.500");
    expect(normalizeQuantityInput("10")).toBe("10.000");
    expect(normalizeQuantityInput(" 2.345 ")).toBe("2.345");
    expect(normalizeQuantityInput("1.234,5")).toBe("1234.500");
    expect(normalizeQuantityInput("0")).toBeNull();
    expect(normalizeQuantityInput("0", { allowZero: true })).toBe("0.000");
    expect(normalizeQuantityInput("")).toBeNull();
    expect(normalizeQuantityInput("abc")).toBeNull();
    expect(normalizeQuantityInput("-1")).toBeNull();
    expect(normalizeQuantityInput("1.2345")).toBeNull();
    expect(normalizeQuantityInput("1234567890")).toBeNull();
  });

  it("converte item para formulário", () => {
    const item: InventoryItem = {
      id: "item-1",
      name: "Shampoo",
      sku: "SKU-1",
      kind: "PRODUCT",
      unit: "un",
      quantity: "10.000",
      min_quantity: "2.000",
      unit_cost: "15.50",
      sale_price: "30.00",
      commission_percentage: "10.00",
      commission_base: "GROSS",
      is_active: true,
      low_stock: false,
      total_value: "155.00",
      margin_percentage: "48.33",
      created_at: "2026-01-01T12:00:00Z",
    };
    expect(inventoryItemToFormValues(item)).toEqual({
      name: "Shampoo",
      sku: "SKU-1",
      kind: "PRODUCT",
      unit: "un",
      quantity: "10.000",
      minQuantity: "2.000",
      unitCost: "15.50",
      salePrice: "30.00",
      commissionPercentage: "10.00",
      commissionBase: "GROSS",
      isActive: true,
    });
  });

  it("valida criação e atualização de item sem enviar saldo na edição", () => {
    const created = buildInventoryItemCreatePayload(validItemForm());
    expect(created.ok).toBe(true);
    if (!created.ok) return;
    expect(created.payload).toEqual({
      name: "Shampoo",
      sku: "SKU-1",
      kind: "PRODUCT",
      unit: "un",
      quantity: "10.000",
      min_quantity: "2.000",
      unit_cost: "15.50",
      sale_price: "30.00",
      commission_percentage: "10.00",
      commission_base: "GROSS",
      is_active: true,
    });

    const updated = buildInventoryItemUpdatePayload(
      validItemForm({
        sku: "   ",
        quantity: "999",
        commissionPercentage: "",
        salePrice: "0",
        kind: "SUPPLY",
      }),
    );
    expect(updated.ok).toBe(true);
    if (!updated.ok) return;
    expect(updated.payload).toEqual({
      name: "Shampoo",
      sku: null,
      kind: "SUPPLY",
      unit: "un",
      min_quantity: "2.000",
      unit_cost: "15.50",
      sale_price: "0.00",
      commission_percentage: null,
      commission_base: "GROSS",
      is_active: true,
    });
    expect(
      Object.prototype.hasOwnProperty.call(updated.payload, "quantity"),
    ).toBe(false);
  });

  it("rejeita dados inválidos do item de estoque", () => {
    const cases: [Partial<InventoryItemFormValues>, string][] = [
      [{ name: "A" }, "validationName"],
      [{ sku: "x".repeat(65) }, "validationSku"],
      [{ unit: " " }, "validationUnit"],
      [{ quantity: "1.2345" }, "validationQuantity"],
      [{ minQuantity: "abc" }, "validationMinQuantity"],
      [{ unitCost: "abc" }, "validationUnitCost"],
      [{ salePrice: "" }, "validationSalePrice"],
      [{ salePrice: "0.00", kind: "PRODUCT" }, "validationProductSalePrice"],
      [{ commissionPercentage: "100,01" }, "validationCommission"],
      [
        { commissionBase: "BAD" as InventoryItemFormValues["commissionBase"] },
        "validationBase",
      ],
    ];
    for (const [override, errorKey] of cases) {
      expect(buildInventoryItemCreatePayload(validItemForm(override))).toEqual({
        ok: false,
        errorKey,
      });
    }
    expect(
      buildInventoryItemCreatePayload(
        validItemForm({ kind: "SUPPLY", salePrice: "0" }),
      ).ok,
    ).toBe(true);
  });

  it("monta movimentação de entrada com dados opcionais de nota", () => {
    const accessKey = "1".repeat(44);
    const result = buildStockMovementPayload(
      validMovementForm({
        kind: "IN",
        quantity: "5",
        documentType: "NFE",
        documentNumber: " 123 ",
        documentSeries: " 1 ",
        supplierName: " Fornecedor ",
        supplierTaxId: " 12.345.678/0001-99 ",
        issueDate: "2026-02-28",
        totalAmount: "R$ 1.234,56",
        paymentMethod: "PIX",
        accessKey: ` ${accessKey.slice(0, 22)} ${accessKey.slice(22)} `,
      }),
    );
    expect(result.ok).toBe(true);
    if (!result.ok) return;
    expect(result.payload).toEqual({
      kind: "IN",
      quantity: "5.000",
      reason: "Compra",
      document_type: "NFE",
      document_number: "123",
      document_series: "1",
      supplier_name: "Fornecedor",
      supplier_tax_id: "12.345.678/0001-99",
      issue_date: "2026-02-28",
      total_amount: "1234.56",
      payment_method: "PIX",
      access_key: accessKey,
    });

    const minimal = buildStockMovementPayload(
      validMovementForm({ quantity: "1", reason: "" }),
    );
    expect(minimal.ok).toBe(true);
    if (!minimal.ok) return;
    expect(minimal.payload).toEqual({
      kind: "IN",
      quantity: "1.000",
      reason: null,
      document_type: null,
      document_number: null,
      document_series: null,
      supplier_name: null,
      supplier_tax_id: null,
      issue_date: null,
      total_amount: null,
      payment_method: null,
      access_key: null,
    });
  });

  it("valida saída, ajuste e regras de estoque", () => {
    const out = buildStockMovementPayload(
      validMovementForm({ kind: "OUT", quantity: "3", reason: "" }),
      { currentQuantity: "10.000" },
    );
    expect(out.ok).toBe(true);
    if (out.ok) {
      expect(out.payload).toEqual({
        kind: "OUT",
        quantity: "3.000",
        reason: null,
      });
      expect(
        Object.prototype.hasOwnProperty.call(out.payload, "document_type"),
      ).toBe(false);
    }

    expect(
      buildStockMovementPayload(
        validMovementForm({ kind: "OUT", quantity: "11" }),
        { currentQuantity: "10.000" },
      ),
    ).toEqual({ ok: false, errorKey: "validationInsufficientStock" });

    expect(
      buildStockMovementPayload(validMovementForm({ kind: "OUT", quantity: "0" })),
    ).toEqual({ ok: false, errorKey: "validationQuantity" });

    const adjustment = buildStockMovementPayload(
      validMovementForm({ kind: "ADJUSTMENT", quantity: "0", reason: "Zerar" }),
    );
    expect(adjustment).toEqual({
      ok: true,
      payload: { kind: "ADJUSTMENT", quantity: "0.000", reason: "Zerar" },
    });

    const outIgnoringDocs = buildStockMovementPayload(
      validMovementForm({
        kind: "OUT",
        quantity: "1",
        documentType: "NFE",
        totalAmount: "10,00",
      }),
    );
    expect(outIgnoringDocs.ok).toBe(true);
    if (outIgnoringDocs.ok) {
      expect(outIgnoringDocs.payload).toEqual({
        kind: "OUT",
        quantity: "1.000",
        reason: "Compra",
      });
    }
  });

  it("rejeita dados inválidos da movimentação", () => {
    expect(
      buildStockMovementPayload(validMovementForm({ reason: "x".repeat(501) })),
    ).toEqual({ ok: false, errorKey: "validationReason" });
    expect(
      buildStockMovementPayload(
        validMovementForm({
          documentType: "BAD" as StockDocumentType,
        }),
      ),
    ).toEqual({ ok: false, errorKey: "validationDocumentType" });
    expect(
      buildStockMovementPayload(
        validMovementForm({ documentNumber: "x".repeat(61) }),
      ),
    ).toEqual({ ok: false, errorKey: "validationDocumentNumber" });
    expect(
      buildStockMovementPayload(
        validMovementForm({ documentSeries: "x".repeat(21) }),
      ),
    ).toEqual({ ok: false, errorKey: "validationDocumentSeries" });
    expect(
      buildStockMovementPayload(
        validMovementForm({ supplierName: "x".repeat(256) }),
      ),
    ).toEqual({ ok: false, errorKey: "validationSupplierName" });
    expect(
      buildStockMovementPayload(
        validMovementForm({ supplierTaxId: "x".repeat(21) }),
      ),
    ).toEqual({ ok: false, errorKey: "validationSupplierTaxId" });
    expect(
      buildStockMovementPayload(validMovementForm({ issueDate: "2026-02-30" })),
    ).toEqual({ ok: false, errorKey: "validationIssueDate" });
    expect(
      buildStockMovementPayload(validMovementForm({ totalAmount: "abc" })),
    ).toEqual({ ok: false, errorKey: "validationTotalAmount" });
    expect(
      buildStockMovementPayload(
        validMovementForm({
          paymentMethod: "BAD" as StockPaymentMethod,
        }),
      ),
    ).toEqual({ ok: false, errorKey: "validationPaymentMethod" });
    expect(
      buildStockMovementPayload(validMovementForm({ accessKey: "123" })),
    ).toEqual({ ok: false, errorKey: "validationAccessKey" });
  });

  it("calcula KPIs, filtra itens e formata quantidades", () => {
    const items = [
      {
        name: "Shampoo",
        sku: "SKU-1",
        kind: "PRODUCT" as const,
        low_stock: true,
        total_value: "50.25",
      },
      {
        name: "Condicionador",
        sku: null,
        kind: "PRODUCT" as const,
        low_stock: false,
        total_value: "30.10",
      },
      {
        name: "Algodão",
        sku: "SUP-2",
        kind: "SUPPLY" as const,
        low_stock: false,
        total_value: "19.65",
      },
    ];
    expect(inventoryKpis(items)).toEqual({
      totalItems: 3,
      productCount: 2,
      lowStockCount: 1,
      stockValue: "100.00",
    });
    expect(filterInventoryItems(items, "shamp", "ALL")).toHaveLength(1);
    expect(filterInventoryItems(items, "sup-2", "ALL")[0].name).toBe(
      "Algodão",
    );
    expect(filterInventoryItems(items, "", "PRODUCT")).toHaveLength(2);
    expect(filterInventoryItems(items, "", "SUPPLY")).toHaveLength(1);
    expect(filterInventoryItems(items, "inexistente", "ALL")).toEqual([]);

    expect(formatQuantity("10.000")).toBe("10");
    expect(formatQuantity("1.500")).toBe("1.5");
    expect(formatQuantity("0.250")).toBe("0.25");
    expect(formatQuantity("0.000")).toBe("0");
    expect(formatQuantity("5")).toBe("5");
  });

  it("traduz rótulos e monta descrição de documento", () => {
    expect(inventoryMessage("pt-BR", "title")).toBe("Estoque");
    expect(inventoryMessage("en-US", "title")).toBe("Inventory");
    expect(inventoryMessage("es-ES", "title")).toBe("Inventario");
    expect(inventoryKindLabel("PRODUCT", "pt-BR")).toBe("Produto vendável");
    expect(inventoryKindLabel("SUPPLY", "en-US")).toBe("Supply");
    expect(inventoryKindLabel("PRODUCT", "es-ES")).toBe("Producto vendible");
    expect(movementKindLabel("IN", "pt-BR")).toBe("Entrada");
    expect(movementKindLabel("OUT", "en-US")).toBe("Out");
    expect(movementKindLabel("ADJUSTMENT", "es-ES")).toBe("Ajuste");
    expect(documentTypeLabel("NFE", "pt-BR")).toBe("NF-e");
    expect(documentTypeLabel("RECEIPT", "en-US")).toBe("Receipt");
    expect(paymentMethodLabel("PIX", "es-ES")).toBe("Pix");
    expect(paymentMethodLabel("CASH", "pt-BR")).toBe("Dinheiro");

    const movement: Pick<
      StockMovement,
      "document_type" | "document_number" | "document_series" | "payment_method"
    > = {
      document_type: "NFE",
      document_number: "123",
      document_series: "1",
      payment_method: "PIX",
    };
    expect(movementDocumentLabel(movement, "pt-BR")).toBe(
      "NF-e · 123 · série 1 · Pix",
    );
    expect(movementDocumentLabel(movement, "en-US")).toBe(
      "Invoice (NF-e) · 123 · series 1 · Pix",
    );
    expect(
      movementDocumentLabel(
        {
          document_type: null,
          document_number: null,
          document_series: null,
          payment_method: null,
        },
        "pt-BR",
      ),
    ).toBe("Sem documento");
  });
});

describe("estoque — API", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("lista movimentações com e sem limite via URLSearchParams", async () => {
    let fetchMock = mockFetchJson([]);
    await expect(getStockMovements("item-1")).resolves.toEqual([]);
    let [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/inventory/item-1/movements");
    expect(url).not.toContain("?");
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );

    fetchMock = mockFetchJson([]);
    await getStockMovements("item-1", { limit: 20 });
    [url] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/inventory/item-1/movements?limit=20");
  });

  it("cria, atualiza e exclui item de estoque", async () => {
    const payload = {
      name: "Shampoo",
      sku: "SKU-1",
      kind: "PRODUCT" as const,
      unit: "un",
      quantity: "10.000",
      min_quantity: "2.000",
      unit_cost: "15.50",
      sale_price: "30.00",
      commission_percentage: "10.00",
      commission_base: "GROSS" as const,
      is_active: true,
    };
    const created = {
      id: "item-1",
      ...payload,
      low_stock: false,
      total_value: "155.00",
      margin_percentage: "48.33",
      created_at: "2026-01-01T12:00:00Z",
    };
    let fetchMock = mockFetchJson(created, 201);
    await expect(createInventoryItem(payload)).resolves.toEqual(created);
    let [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/inventory");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual(payload);

    fetchMock = mockFetchJson({ ...created, is_active: false });
    await updateInventoryItem("item-1", { is_active: false });
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/inventory/item-1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toEqual({ is_active: false });

    fetchMock = mockFetchJson(undefined, 204);
    await expect(deleteInventoryItem("item-1")).resolves.toBeUndefined();
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/inventory/item-1");
    expect(init.method).toBe("DELETE");
  });

  it("registra e exclui movimentação", async () => {
    const payload = {
      kind: "OUT" as const,
      quantity: "1.000",
      reason: "Consumo",
    };
    const movement = {
      id: "mov-1",
      item_id: "item-1",
      kind: "OUT",
      quantity: "1.000",
      reason: "Consumo",
      document_type: null,
      document_number: null,
      document_series: null,
      supplier_name: null,
      supplier_tax_id: null,
      issue_date: null,
      total_amount: null,
      payment_method: null,
      access_key: null,
      created_at: "2026-01-02T12:00:00Z",
    };
    let fetchMock = mockFetchJson(movement, 201);
    await expect(addStockMovement("item-1", payload)).resolves.toEqual(
      movement,
    );
    let [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/inventory/item-1/movements");
    expect(init.method).toBe("POST");
    expect(JSON.parse(String(init.body))).toEqual(payload);

    fetchMock = mockFetchJson(undefined, 204);
    await expect(
      deleteStockMovement("item-1", "mov-1"),
    ).resolves.toBeUndefined();
    [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toContain("/api/v1/inventory/item-1/movements/mov-1");
    expect(init.method).toBe("DELETE");
  });
});
