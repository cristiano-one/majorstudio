import type { CashRegisterSession, FinancialAccountOption } from "./api";
import { normalizeDecimal } from "./money";

export function parseNonNegativeMoneyInput(raw: string): string | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const normalized = normalizeDecimal(trimmed);
  if (!/^\d+(?:\.\d{1,2})?$/.test(normalized)) return null;
  return normalized;
}

export function filterCashAccounts(
  accounts: FinancialAccountOption[],
): FinancialAccountOption[] {
  return accounts.filter(
    (account) => account.type === "CASH" && account.is_active,
  );
}

export type DifferenceKind = "none" | "positive" | "negative" | "zero";

export function differenceKind(difference: string | null): DifferenceKind {
  if (difference === null) return "none";
  const value = Number(difference);
  if (!Number.isFinite(value) || value === 0) return "zero";
  return value > 0 ? "positive" : "negative";
}

export function signedDifference(
  session: Pick<CashRegisterSession, "difference_amount">,
  formatMoney: (value: string) => string,
): string {
  const kind = differenceKind(session.difference_amount);
  if (kind === "none" || session.difference_amount === null) {
    return "";
  }
  if (kind === "zero") return formatMoney("0.00");
  const absolute = session.difference_amount.replace(/^[-+]/, "");
  return `${kind === "positive" ? "+" : "−"} ${formatMoney(absolute)}`;
}
