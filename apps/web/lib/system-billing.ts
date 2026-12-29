import { decimalToCents, normalizeDecimal } from "./money";
import { formatPrice } from "./public";
import type { SystemBillingStatus, SystemPaymentMethod } from "./system-api";

export const SYSTEM_BILLING_STATUSES: readonly SystemBillingStatus[] = [
  "ACTIVE",
  "PAST_DUE",
  "BLOCKED",
  "CANCELED",
];

export const SYSTEM_PAYMENT_METHODS: readonly SystemPaymentMethod[] = [
  "PIX",
  "BOLETO",
  "CARD",
  "TRANSFER",
  "CASH",
  "OTHER",
];

const PAYMENT_METHOD_KEYS: Record<SystemPaymentMethod, string> = {
  PIX: "system.billing.method.PIX",
  BOLETO: "system.billing.method.BOLETO",
  CARD: "system.billing.method.CARD",
  TRANSFER: "system.billing.method.TRANSFER",
  CASH: "system.billing.method.CASH",
  OTHER: "system.billing.method.OTHER",
};

/** Converte um valor monetário serializado em string para centavos. */
export function moneyToCents(value: string): number {
  const trimmed = value.trim();
  if (!trimmed) return 0;
  return decimalToCents(trimmed);
}

/** Formata centavos como string decimal canônica ("1234.56"), sem float. */
export function centsToDecimalString(cents: number): string {
  const rounded = Math.trunc(cents);
  const sign = rounded < 0 ? "-" : "";
  const absolute = Math.abs(rounded);
  const whole = Math.floor(absolute / 100);
  const fraction = String(absolute % 100).padStart(2, "0");
  return `${sign}${whole}.${fraction}`;
}

export function formatBrl(value: string): string {
  const cents = moneyToCents(value);
  const formatted = formatPrice(centsToDecimalString(Math.abs(cents))) ?? "";
  return cents < 0 ? `-${formatted}` : formatted;
}

export function moneyToDecimalInput(value: string): string {
  return centsToDecimalString(moneyToCents(value));
}

/**
 * Normaliza um valor digitado (aceita "R$ 1.234,56", "1.234,56", "1234.56")
 * para uma string decimal canônica com duas casas. Rejeita negativos,
 * entradas sem dígitos e mais de duas casas decimais.
 */
export function parseMoneyInput(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed || !/\d/.test(trimmed)) return null;
  const normalized = normalizeDecimal(trimmed);
  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) return null;
  return centsToDecimalString(decimalToCents(normalized));
}

export function parsePositiveMoneyInput(raw: string): string | null {
  const parsed = parseMoneyInput(raw);
  if (parsed === null) return null;
  return decimalToCents(parsed) > 0 ? parsed : null;
}

export function parseBillingNumber(
  raw: string | number,
  min: number,
  max: number,
): number | null {
  const trimmed = String(raw).trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const value = Number.parseInt(trimmed, 10);
  if (!Number.isSafeInteger(value) || value < min || value > max) return null;
  return value;
}

/** Valida e devolve uma data ISO pura (YYYY-MM-DD) ou null. */
export function parseIsoDateInput(raw: string): string | null {
  const trimmed = raw.trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return null;
  const parsed = new Date(`${trimmed}T00:00:00Z`);
  if (Number.isNaN(parsed.getTime())) return null;
  return parsed.toISOString().slice(0, 10) === trimmed ? trimmed : null;
}

/** Soma dias a uma data ISO pura (YYYY-MM-DD) usando UTC. */
export function addDaysToIsoDate(isoDate: string, days: number): string | null {
  const parsed = parseIsoDateInput(isoDate);
  if (parsed === null || !Number.isInteger(days)) return null;
  const date = new Date(`${parsed}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function isBillingStatus(value: string): value is SystemBillingStatus {
  return (SYSTEM_BILLING_STATUSES as readonly string[]).includes(value);
}

export function billingStatusLabelKey(status: string): string {
  if (status === "UNCONFIGURED") return "system.billing.status.UNCONFIGURED";
  return isBillingStatus(status)
    ? `system.billing.status.${status}`
    : "system.billing.status.UNKNOWN";
}

export function billingStatusPillClass(status: string): string {
  switch (status) {
    case "ACTIVE":
      return "pill pill-active";
    case "PAST_DUE":
      return "pill pill-warning";
    case "BLOCKED":
      return "pill pill-blocked";
    case "CANCELED":
    case "UNCONFIGURED":
      return "pill pill-muted";
    default:
      return "pill pill-muted";
  }
}

export function isBillingBlocked(status: string): boolean {
  return status === "BLOCKED";
}

export function isBillingCanceled(status: string): boolean {
  return status === "CANCELED";
}

export function isPaymentMethod(value: string): value is SystemPaymentMethod {
  return (SYSTEM_PAYMENT_METHODS as readonly string[]).includes(value);
}

export function paymentMethodLabelKey(method: string): string {
  return isPaymentMethod(method)
    ? PAYMENT_METHOD_KEYS[method]
    : "system.billing.method.OTHER";
}
