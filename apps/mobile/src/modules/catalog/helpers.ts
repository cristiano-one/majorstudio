import type { Service } from "../../api";
import { normalizeMoneyInput } from "../../money";
import type { CatalogMessageKey } from "./messages";

export type CommissionBase = "GROSS" | "NET";

export const COMMISSION_BASES: CommissionBase[] = ["GROSS", "NET"];

export type ServicePayload = {
  name: string;
  description: string | null;
  duration_minutes: number;
  buffer_minutes: number;
  price: string;
  cost: string;
  commission_percentage: string | null;
  commission_base: CommissionBase;
  requires_deposit: boolean;
  deposit_amount: string | null;
  show_average_price: boolean;
  is_active: boolean;
};

export type UpdateServicePayload = Partial<ServicePayload>;

export type PackageItem = {
  id: string;
  service_id: string;
  quantity: number;
};

export type Package = {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  total_price: string;
  is_active: boolean;
  items: PackageItem[];
};

export type PackageCreatePayload = {
  name: string;
  description: string | null;
  total_price: string;
  items: { service_id: string; quantity: number }[];
  is_active: boolean;
};

export type PackageUpdatePayload = {
  name: string;
  description: string | null;
  total_price: string;
  is_active: boolean;
};

export type ValidationResult<T> =
  | { ok: true; payload: T }
  | { ok: false; errorKey: CatalogMessageKey };

export type ServiceFormValues = {
  name: string;
  description: string;
  duration: string;
  buffer: string;
  price: string;
  cost: string;
  commissionPercentage: string;
  commissionBase: CommissionBase;
  requiresDeposit: boolean;
  depositAmount: string;
  showAveragePrice: boolean;
  isActive: boolean;
};

export type PackageFormValues = {
  name: string;
  description: string;
  totalPrice: string;
  isActive: boolean;
  items: Record<string, string>;
};

const EMPTY_SERVICE_FORM: ServiceFormValues = {
  name: "",
  description: "",
  duration: "60",
  buffer: "0",
  price: "0.00",
  cost: "0.00",
  commissionPercentage: "",
  commissionBase: "GROSS",
  requiresDeposit: false,
  depositAmount: "0.00",
  showAveragePrice: true,
  isActive: true,
};

export function emptyServiceForm(): ServiceFormValues {
  return { ...EMPTY_SERVICE_FORM };
}

export function serviceToFormValues(service: Service): ServiceFormValues {
  return {
    name: service.name,
    description: service.description ?? "",
    duration: String(service.duration_minutes),
    buffer: String(service.buffer_minutes),
    price: service.price,
    cost: service.cost,
    commissionPercentage: service.commission_percentage ?? "",
    commissionBase: service.commission_base,
    requiresDeposit: service.requires_deposit,
    depositAmount: service.deposit_amount ?? "",
    showAveragePrice: service.show_average_price,
    isActive: service.is_active,
  };
}

export function emptyPackageForm(): PackageFormValues {
  return {
    name: "",
    description: "",
    totalPrice: "0.00",
    isActive: true,
    items: {},
  };
}

export function packageToFormValues(pkg: Package): PackageFormValues {
  const items: Record<string, string> = {};
  for (const item of pkg.items) {
    items[item.service_id] = String(item.quantity);
  }
  return {
    name: pkg.name,
    description: pkg.description ?? "",
    totalPrice: pkg.total_price,
    isActive: pkg.is_active,
    items,
  };
}

export function parseStrictInteger(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  return Number.isSafeInteger(parsed) ? parsed : null;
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

export function buildServicePayload(
  values: ServiceFormValues,
): ValidationResult<ServicePayload> {
  const name = values.name.trim();
  if (name.length < 2 || name.length > 255) {
    return { ok: false, errorKey: "validationName" };
  }
  const description = values.description.trim();
  if (description.length > 2000) {
    return { ok: false, errorKey: "validationDescription" };
  }
  const duration = parseStrictInteger(values.duration);
  if (duration === null || duration < 5 || duration > 1440) {
    return { ok: false, errorKey: "validationDuration" };
  }
  const buffer = values.buffer.trim() ? parseStrictInteger(values.buffer) : 0;
  if (buffer === null || buffer < 0 || buffer > 240) {
    return { ok: false, errorKey: "validationBuffer" };
  }
  const price = parseMoneyInput(values.price, { allowZero: true });
  if (price === null) return { ok: false, errorKey: "validationPrice" };
  const cost = values.cost.trim()
    ? parseMoneyInput(values.cost, { allowZero: true })
    : "0.00";
  if (cost === null) return { ok: false, errorKey: "validationCost" };
  const commission = parseOptionalPercentage(values.commissionPercentage);
  if (!commission.ok) return { ok: false, errorKey: "validationCommission" };
  if (values.commissionBase !== "GROSS" && values.commissionBase !== "NET") {
    return { ok: false, errorKey: "validationBase" };
  }
  let depositAmount: string | null = null;
  if (values.requiresDeposit) {
    depositAmount = parseMoneyInput(values.depositAmount);
    if (depositAmount === null) {
      return { ok: false, errorKey: "validationDeposit" };
    }
  }
  return {
    ok: true,
    payload: {
      name,
      description: description || null,
      duration_minutes: duration,
      buffer_minutes: buffer,
      price,
      cost,
      commission_percentage: commission.value,
      commission_base: values.commissionBase,
      requires_deposit: values.requiresDeposit,
      deposit_amount: depositAmount,
      show_average_price: values.showAveragePrice,
      is_active: values.isActive,
    },
  };
}

export function parsePackageItems(
  items: Record<string, string>,
): ValidationResult<{ service_id: string; quantity: number }[]> {
  const parsed: { service_id: string; quantity: number }[] = [];
  for (const [serviceId, rawQuantity] of Object.entries(items)) {
    if (!serviceId) continue;
    const trimmed = rawQuantity.trim();
    if (!trimmed) continue;
    const quantity = parseStrictInteger(trimmed);
    if (quantity === null || quantity > 100) {
      return { ok: false, errorKey: "validationItemQuantity" };
    }
    if (quantity === 0) continue;
    parsed.push({ service_id: serviceId, quantity });
  }
  if (parsed.length === 0) {
    return { ok: false, errorKey: "validationItems" };
  }
  return { ok: true, payload: parsed };
}

function buildPackageBase(
  values: PackageFormValues,
): ValidationResult<PackageUpdatePayload> {
  const name = values.name.trim();
  if (name.length < 2 || name.length > 255) {
    return { ok: false, errorKey: "validationName" };
  }
  const description = values.description.trim();
  if (description.length > 2000) {
    return { ok: false, errorKey: "validationDescription" };
  }
  const totalPrice = parseMoneyInput(values.totalPrice, { allowZero: true });
  if (totalPrice === null) {
    return { ok: false, errorKey: "validationTotalPrice" };
  }
  return {
    ok: true,
    payload: {
      name,
      description: description || null,
      total_price: totalPrice,
      is_active: values.isActive,
    },
  };
}

export function buildPackageCreatePayload(
  values: PackageFormValues,
): ValidationResult<PackageCreatePayload> {
  const base = buildPackageBase(values);
  if (!base.ok) return base;
  const items = parsePackageItems(values.items);
  if (!items.ok) return items;
  return {
    ok: true,
    payload: {
      ...base.payload,
      items: items.payload,
    },
  };
}

export function buildPackageUpdatePayload(
  values: PackageFormValues,
): ValidationResult<PackageUpdatePayload> {
  const base = buildPackageBase(values);
  if (!base.ok) return base;
  return { ok: true, payload: base.payload };
}

export function commissionText(
  percentage: string | null,
  baseLabel: string,
): string {
  if (!percentage) return "—";
  return `${percentage}% · ${baseLabel}`;
}

export function packageComposition(
  pkgItems: Pick<PackageItem, "service_id" | "quantity">[],
  services: Pick<Service, "id" | "name">[],
  fallbackName: string,
): string {
  return pkgItems
    .map((item) => {
      const service = services.find(
        (candidate) => candidate.id === item.service_id,
      );
      return `${service?.name ?? fallbackName} ×${item.quantity}`;
    })
    .join(" · ");
}
