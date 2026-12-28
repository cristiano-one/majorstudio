import type { InventoryItem } from "../../api";
import { sumMoney } from "../../finance";
import type { Locale } from "../../i18n";
import { normalizeDecimal, normalizeMoneyInput } from "../../money";
import {
  inventoryMessage,
  type InventoryMessageKey,
} from "./messages";

export type CommissionBase = "GROSS" | "NET";
export type InventoryKind = "PRODUCT" | "SUPPLY";
export type StockMovementKind = "IN" | "OUT" | "ADJUSTMENT";
export type StockDocumentType = "NFE" | "RECEIPT" | "OTHER";
export type StockPaymentMethod =
  | "CASH"
  | "PIX"
  | "CARD"
  | "TRANSFER"
  | "BOLETO"
  | "OTHER";

export const INVENTORY_KINDS: InventoryKind[] = ["PRODUCT", "SUPPLY"];
export const MOVEMENT_KINDS: StockMovementKind[] = [
  "IN",
  "OUT",
  "ADJUSTMENT",
];
export const DOCUMENT_TYPES: StockDocumentType[] = ["NFE", "RECEIPT", "OTHER"];
export const PAYMENT_METHODS: StockPaymentMethod[] = [
  "CASH",
  "PIX",
  "CARD",
  "TRANSFER",
  "BOLETO",
  "OTHER",
];

export type StockMovement = {
  id: string;
  item_id: string;
  kind: StockMovementKind;
  quantity: string;
  reason: string | null;
  document_type: StockDocumentType | null;
  document_number: string | null;
  document_series: string | null;
  supplier_name: string | null;
  supplier_tax_id: string | null;
  issue_date: string | null;
  total_amount: string | null;
  payment_method: StockPaymentMethod | null;
  access_key: string | null;
  created_at: string;
};

export type StockMovementInput = {
  kind: StockMovementKind;
  quantity: string;
  reason: string | null;
  document_type?: StockDocumentType | null;
  document_number?: string | null;
  document_series?: string | null;
  supplier_name?: string | null;
  supplier_tax_id?: string | null;
  issue_date?: string | null;
  total_amount?: string | null;
  payment_method?: StockPaymentMethod | null;
  access_key?: string | null;
};

export type InventoryItemBasePayload = {
  name: string;
  sku: string | null;
  kind: InventoryKind;
  unit: string;
  min_quantity: string;
  unit_cost: string;
  sale_price: string;
  commission_percentage: string | null;
  commission_base: CommissionBase;
  is_active: boolean;
};

export type InventoryItemCreatePayload = InventoryItemBasePayload & {
  quantity: string;
};

export type InventoryItemUpdatePayload = InventoryItemBasePayload;

export type ValidationResult<T> =
  | { ok: true; payload: T }
  | { ok: false; errorKey: InventoryMessageKey };

export type InventoryItemFormValues = {
  name: string;
  sku: string;
  kind: InventoryKind;
  unit: string;
  quantity: string;
  minQuantity: string;
  unitCost: string;
  salePrice: string;
  commissionPercentage: string;
  commissionBase: CommissionBase;
  isActive: boolean;
};

export type MovementFormValues = {
  kind: StockMovementKind;
  quantity: string;
  reason: string;
  documentType: StockDocumentType | "";
  documentNumber: string;
  documentSeries: string;
  supplierName: string;
  supplierTaxId: string;
  issueDate: string;
  totalAmount: string;
  paymentMethod: StockPaymentMethod | "";
  accessKey: string;
};

const EMPTY_ITEM_FORM: InventoryItemFormValues = {
  name: "",
  sku: "",
  kind: "PRODUCT",
  unit: "un",
  quantity: "0.000",
  minQuantity: "0.000",
  unitCost: "0.00",
  salePrice: "0.00",
  commissionPercentage: "",
  commissionBase: "GROSS",
  isActive: true,
};

export function emptyInventoryItemForm(
  kind: InventoryKind = "PRODUCT",
): InventoryItemFormValues {
  return { ...EMPTY_ITEM_FORM, kind };
}

export function inventoryItemToFormValues(
  item: InventoryItem,
): InventoryItemFormValues {
  return {
    name: item.name,
    sku: item.sku ?? "",
    kind: item.kind,
    unit: item.unit,
    quantity: item.quantity,
    minQuantity: item.min_quantity,
    unitCost: item.unit_cost,
    salePrice: item.sale_price,
    commissionPercentage: item.commission_percentage ?? "",
    commissionBase: item.commission_base,
    isActive: item.is_active,
  };
}

export function emptyMovementForm(): MovementFormValues {
  return {
    kind: "IN",
    quantity: "1.000",
    reason: "",
    documentType: "",
    documentNumber: "",
    documentSeries: "",
    supplierName: "",
    supplierTaxId: "",
    issueDate: "",
    totalAmount: "",
    paymentMethod: "",
    accessKey: "",
  };
}

export function normalizeQuantityInput(
  value: string,
  options: { allowZero?: boolean } = {},
): string | null {
  if (!/\d/.test(value)) return null;
  const normalized = normalizeDecimal(value);
  if (!/^\d+(\.\d{1,3})?$/.test(normalized)) return null;
  const [whole, fraction = ""] = normalized.split(".");
  const wholeDigits = whole.replace(/^0+/, "") || "0";
  if (wholeDigits.length > 9) return null;
  const millis = BigInt(wholeDigits) * 1000n + BigInt(`${fraction}000`.slice(0, 3));
  if (millis === 0n && !options.allowZero) return null;
  return `${wholeDigits}.${`${fraction}000`.slice(0, 3)}`;
}

function quantityToMillis(quantity: string): bigint | null {
  const normalized = normalizeQuantityInput(quantity, { allowZero: true });
  if (normalized === null) return null;
  const [whole, fraction = "000"] = normalized.split(".");
  return BigInt(whole) * 1000n + BigInt(fraction);
}

function parseMoneyInput(
  value: string,
  options: { allowZero?: boolean } = {},
): string | null {
  if (!/\d/.test(value)) return null;
  return normalizeMoneyInput(value, options);
}

export function normalizePercentageInput(value: string): string | null {
  if (!/\d/.test(value)) return null;
  const normalized = normalizeMoneyInput(value, { allowZero: true });
  if (!normalized) return null;
  const [whole, fraction = "00"] = normalized.split(".");
  const cents = BigInt(whole || "0") * 100n + BigInt(fraction.padEnd(2, "0"));
  if (cents > 10000n) return null;
  return normalized;
}

function parseOptionalPercentage(
  value: string,
): { ok: true; value: string | null } | { ok: false } {
  if (!value.trim()) return { ok: true, value: null };
  const normalized = normalizePercentageInput(value);
  if (normalized === null) return { ok: false };
  return { ok: true, value: normalized };
}

function validateInventoryItemBase(
  values: InventoryItemFormValues,
): ValidationResult<InventoryItemBasePayload> {
  const name = values.name.trim();
  if (name.length < 2 || name.length > 255) {
    return { ok: false, errorKey: "validationName" };
  }
  const sku = values.sku.trim();
  if (sku.length > 64) {
    return { ok: false, errorKey: "validationSku" };
  }
  if (!INVENTORY_KINDS.includes(values.kind)) {
    return { ok: false, errorKey: "validationKind" };
  }
  const unit = values.unit.trim();
  if (unit.length < 1 || unit.length > 20) {
    return { ok: false, errorKey: "validationUnit" };
  }
  const minQuantity = normalizeQuantityInput(values.minQuantity, {
    allowZero: true,
  });
  if (minQuantity === null) {
    return { ok: false, errorKey: "validationMinQuantity" };
  }
  const unitCost = parseMoneyInput(values.unitCost, { allowZero: true });
  if (unitCost === null) {
    return { ok: false, errorKey: "validationUnitCost" };
  }
  const salePrice = parseMoneyInput(values.salePrice, { allowZero: true });
  if (salePrice === null) {
    return { ok: false, errorKey: "validationSalePrice" };
  }
  if (
    values.kind === "PRODUCT" &&
    (quantityToMillis(salePrice) ?? 0n) === 0n
  ) {
    return { ok: false, errorKey: "validationProductSalePrice" };
  }
  const commission = parseOptionalPercentage(values.commissionPercentage);
  if (!commission.ok) {
    return { ok: false, errorKey: "validationCommission" };
  }
  if (values.commissionBase !== "GROSS" && values.commissionBase !== "NET") {
    return { ok: false, errorKey: "validationBase" };
  }
  return {
    ok: true,
    payload: {
      name,
      sku: sku || null,
      kind: values.kind,
      unit,
      min_quantity: minQuantity,
      unit_cost: unitCost,
      sale_price: salePrice,
      commission_percentage: commission.value,
      commission_base: values.commissionBase,
      is_active: values.isActive,
    },
  };
}

export function buildInventoryItemCreatePayload(
  values: InventoryItemFormValues,
): ValidationResult<InventoryItemCreatePayload> {
  const base = validateInventoryItemBase(values);
  if (!base.ok) return base;
  const quantity = normalizeQuantityInput(values.quantity, { allowZero: true });
  if (quantity === null) {
    return { ok: false, errorKey: "validationQuantity" };
  }
  return {
    ok: true,
    payload: { ...base.payload, quantity },
  };
}

export function buildInventoryItemUpdatePayload(
  values: InventoryItemFormValues,
): ValidationResult<InventoryItemUpdatePayload> {
  return validateInventoryItemBase(values);
}

function isValidIsoDate(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split("-").map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return (
    date.getUTCFullYear() === year &&
    date.getUTCMonth() === month - 1 &&
    date.getUTCDate() === day
  );
}

function onlyDigits(value: string): string {
  return value.replace(/\D/g, "");
}

export function buildStockMovementPayload(
  values: MovementFormValues,
  options: { currentQuantity?: string } = {},
): ValidationResult<StockMovementInput> {
  if (!MOVEMENT_KINDS.includes(values.kind)) {
    return { ok: false, errorKey: "validationKind" };
  }
  const allowZero = values.kind === "ADJUSTMENT";
  const quantity = normalizeQuantityInput(values.quantity, { allowZero });
  if (quantity === null) {
    return { ok: false, errorKey: "validationQuantity" };
  }
  if (values.kind === "OUT" && options.currentQuantity !== undefined) {
    const outgoing = quantityToMillis(quantity);
    const current = quantityToMillis(options.currentQuantity);
    if (outgoing !== null && current !== null && outgoing > current) {
      return { ok: false, errorKey: "validationInsufficientStock" };
    }
  }
  const reason = values.reason.trim();
  if (reason.length > 500) {
    return { ok: false, errorKey: "validationReason" };
  }
  if (values.kind !== "IN") {
    return {
      ok: true,
      payload: {
        kind: values.kind,
        quantity,
        reason: reason || null,
      },
    };
  }

  if (
    values.documentType &&
    !DOCUMENT_TYPES.includes(values.documentType)
  ) {
    return { ok: false, errorKey: "validationDocumentType" };
  }
  const documentNumber = values.documentNumber.trim();
  if (documentNumber.length > 60) {
    return { ok: false, errorKey: "validationDocumentNumber" };
  }
  const documentSeries = values.documentSeries.trim();
  if (documentSeries.length > 20) {
    return { ok: false, errorKey: "validationDocumentSeries" };
  }
  const supplierName = values.supplierName.trim();
  if (supplierName.length > 255) {
    return { ok: false, errorKey: "validationSupplierName" };
  }
  const supplierTaxId = values.supplierTaxId.trim();
  if (supplierTaxId.length > 20) {
    return { ok: false, errorKey: "validationSupplierTaxId" };
  }
  const issueDate = values.issueDate.trim();
  if (issueDate && !isValidIsoDate(issueDate)) {
    return { ok: false, errorKey: "validationIssueDate" };
  }
  let totalAmount: string | null = null;
  if (values.totalAmount.trim()) {
    totalAmount = parseMoneyInput(values.totalAmount, { allowZero: true });
    if (totalAmount === null) {
      return { ok: false, errorKey: "validationTotalAmount" };
    }
  }
  if (
    values.paymentMethod &&
    !PAYMENT_METHODS.includes(values.paymentMethod)
  ) {
    return { ok: false, errorKey: "validationPaymentMethod" };
  }
  const accessKeyDigits = onlyDigits(values.accessKey);
  if (accessKeyDigits && accessKeyDigits.length !== 44) {
    return { ok: false, errorKey: "validationAccessKey" };
  }

  return {
    ok: true,
    payload: {
      kind: "IN",
      quantity,
      reason: reason || null,
      document_type: values.documentType || null,
      document_number: documentNumber || null,
      document_series: documentSeries || null,
      supplier_name: supplierName || null,
      supplier_tax_id: supplierTaxId || null,
      issue_date: issueDate || null,
      total_amount: totalAmount,
      payment_method: values.paymentMethod || null,
      access_key: accessKeyDigits || null,
    },
  };
}

export type InventoryKpis = {
  totalItems: number;
  productCount: number;
  lowStockCount: number;
  stockValue: string;
};

export function inventoryKpis(
  items: Pick<InventoryItem, "kind" | "low_stock" | "total_value">[],
): InventoryKpis {
  return {
    totalItems: items.length,
    productCount: items.filter((item) => item.kind === "PRODUCT").length,
    lowStockCount: items.filter((item) => item.low_stock).length,
    stockValue: sumMoney(items.map((item) => item.total_value)),
  };
}

export function filterInventoryItems<T extends Pick<InventoryItem, "name" | "sku" | "kind">>(
  items: T[],
  query: string,
  kindFilter: "ALL" | InventoryKind,
): T[] {
  const term = query.trim().toLowerCase();
  return items.filter((item) => {
    if (kindFilter !== "ALL" && item.kind !== kindFilter) return false;
    if (!term) return true;
    return (
      item.name.toLowerCase().includes(term) ||
      (item.sku ?? "").toLowerCase().includes(term)
    );
  });
}

export function formatQuantity(value: string): string {
  if (!value.includes(".")) return value;
  const trimmed = value.replace(/0+$/, "").replace(/\.$/, "");
  return trimmed === "" ? "0" : trimmed;
}

export function inventoryKindLabel(
  kind: InventoryKind,
  locale: Locale,
): string {
  return inventoryMessage(locale, kind === "PRODUCT" ? "kindProduct" : "kindSupply");
}

export function movementKindLabel(
  kind: StockMovementKind,
  locale: Locale,
): string {
  if (kind === "IN") return inventoryMessage(locale, "movementIn");
  if (kind === "OUT") return inventoryMessage(locale, "movementOut");
  return inventoryMessage(locale, "movementAdjustment");
}

export function documentTypeLabel(
  type: StockDocumentType,
  locale: Locale,
): string {
  if (type === "NFE") return inventoryMessage(locale, "documentNFE");
  if (type === "RECEIPT") return inventoryMessage(locale, "documentRECEIPT");
  return inventoryMessage(locale, "documentOTHER");
}

export function paymentMethodLabel(
  method: StockPaymentMethod,
  locale: Locale,
): string {
  switch (method) {
    case "CASH":
      return inventoryMessage(locale, "paymentCASH");
    case "PIX":
      return inventoryMessage(locale, "paymentPIX");
    case "CARD":
      return inventoryMessage(locale, "paymentCARD");
    case "TRANSFER":
      return inventoryMessage(locale, "paymentTRANSFER");
    case "BOLETO":
      return inventoryMessage(locale, "paymentBOLETO");
    default:
      return inventoryMessage(locale, "paymentOTHER");
  }
}

export function movementDocumentLabel(
  movement: Pick<
    StockMovement,
    "document_type" | "document_number" | "document_series" | "payment_method"
  >,
  locale: Locale,
): string {
  const parts: string[] = [];
  if (movement.document_type) {
    parts.push(documentTypeLabel(movement.document_type, locale));
    if (movement.document_number) parts.push(movement.document_number);
    if (movement.document_series) {
      parts.push(
        inventoryMessage(locale, "documentSeriesShort", {
          series: movement.document_series,
        }),
      );
    }
  }
  if (movement.payment_method) {
    parts.push(paymentMethodLabel(movement.payment_method, locale));
  }
  return parts.join(" · ") || inventoryMessage(locale, "noDocument");
}
