import type {
  AccountBalance,
  FinancialAccount,
  FinancialAccountOption,
  FinancialCategory,
  FinancialEntry,
  FinancialEntryStatus,
  FinancialEntryType,
  Me,
} from "../../api";
import { categoriesForType, sumMoney } from "../../finance";
import { normalizeMoneyInput } from "../../money";
import type { Dre, FinanceAccountType } from "./coreApi";

export type FinanceSection =
  | "summary"
  | "entries"
  | "accounts"
  | "dre"
  | "sales"
  | "commissions";

export const FINANCE_SECTIONS: FinanceSection[] = [
  "summary",
  "entries",
  "accounts",
  "dre",
  "sales",
  "commissions",
];

export function isFinanceOwner(role: Me["role"]): boolean {
  return role === "OWNER";
}

export function canUseFinance(role: Me["role"]): boolean {
  return role === "OWNER" || role === "ADMIN";
}

export function isOwnerOnlyFinanceSection(section: FinanceSection): boolean {
  return section === "accounts" || section === "dre";
}

export function canAccessFinanceSection(
  role: Me["role"],
  section: FinanceSection,
): boolean {
  if (!canUseFinance(role)) return false;
  if (isOwnerOnlyFinanceSection(section)) return role === "OWNER";
  return true;
}

export function visibleFinanceSections(role: Me["role"]): FinanceSection[] {
  return FINANCE_SECTIONS.filter((section) =>
    canAccessFinanceSection(role, section),
  );
}

export type EntryStatusFilter = "ALL" | FinancialEntryStatus;
export type EntryTypeFilter = "ALL" | FinancialEntryType;

export type EntryFilters = {
  status: EntryStatusFilter;
  type: EntryTypeFilter;
  accountId: string | null;
  query: string;
};

export const DEFAULT_ENTRY_FILTERS: EntryFilters = {
  status: "ALL",
  type: "ALL",
  accountId: null,
  query: "",
};

export function filterEntries(
  entries: FinancialEntry[],
  filters: EntryFilters,
): FinancialEntry[] {
  const query = filters.query.trim().toLowerCase();
  return entries.filter((entry) => {
    if (filters.status !== "ALL" && entry.status !== filters.status) {
      return false;
    }
    if (filters.type !== "ALL" && entry.type !== filters.type) {
      return false;
    }
    if (filters.accountId && entry.account_id !== filters.accountId) {
      return false;
    }
    if (query) {
      const haystack = `${entry.description} ${entry.category}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
}

export type EntryTotals = {
  income: string;
  expense: string;
  net: string;
};

export function entryTotals(entries: FinancialEntry[]): EntryTotals {
  const income = sumMoney(
    entries
      .filter((entry) => entry.type === "INCOME")
      .map((entry) => entry.amount),
  );
  const expense = sumMoney(
    entries
      .filter((entry) => entry.type === "EXPENSE")
      .map((entry) => entry.amount),
  );
  return {
    income,
    expense,
    net: sumMoney([income, `-${expense}`]),
  };
}

export function commissionEntries(entries: FinancialEntry[]): FinancialEntry[] {
  return entries.filter((entry) => entry.category === "COMMISSION");
}

const ISO_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

function daysInMonth(year: number, month: number): number {
  if (month === 2) {
    const leap = (year % 4 === 0 && year % 100 !== 0) || year % 400 === 0;
    return leap ? 29 : 28;
  }
  if (month === 4 || month === 6 || month === 9 || month === 11) return 30;
  return 31;
}

export function isValidIsoDate(value: string): boolean {
  const match = ISO_DATE_PATTERN.exec(value.trim());
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (year < 1 || month < 1 || month > 12 || day < 1) return false;
  return day <= daysInMonth(year, month);
}

export type EntryDraft = {
  accountId: string | null;
  type: FinancialEntryType;
  category: FinancialCategory;
  description: string;
  amount: string;
  competenceDate: string;
  status: FinancialEntryStatus;
  cashDate: string;
};

export type EntryPayload = {
  account_id: string;
  category: FinancialCategory;
  description: string;
  amount: string;
  competence_date: string;
  cash_date: string | null;
  status: FinancialEntryStatus;
};

export type EntryValidationCode =
  | "account"
  | "amount"
  | "description"
  | "category"
  | "competenceDate"
  | "cashDate";

export type EntryValidationResult =
  | { ok: true; payload: EntryPayload }
  | { ok: false; code: EntryValidationCode };

export function validateEntryDraft(draft: EntryDraft): EntryValidationResult {
  if (!draft.accountId) return { ok: false, code: "account" };

  const description = draft.description.trim();
  if (description.length < 2 || description.length > 2000) {
    return { ok: false, code: "description" };
  }

  const amount = normalizeMoneyInput(draft.amount);
  if (!amount) return { ok: false, code: "amount" };

  if (!categoriesForType(draft.type).includes(draft.category)) {
    return { ok: false, code: "category" };
  }

  const competenceDate = draft.competenceDate.trim();
  if (!isValidIsoDate(competenceDate)) {
    return { ok: false, code: "competenceDate" };
  }

  let cashDate: string | null = null;
  if (draft.status === "PAID") {
    cashDate = draft.cashDate.trim();
    if (!isValidIsoDate(cashDate)) return { ok: false, code: "cashDate" };
  }

  return {
    ok: true,
    payload: {
      account_id: draft.accountId,
      category: draft.category,
      description,
      amount,
      competence_date: competenceDate,
      cash_date: cashDate,
      status: draft.status,
    },
  };
}

export type AccountDraft = {
  name: string;
  type: FinanceAccountType;
  initialBalance: string;
};

export type AccountPayload = {
  name: string;
  type: FinanceAccountType;
  initial_balance: string;
};

export type AccountValidationCode = "name" | "initialBalance";

export type AccountValidationResult =
  | { ok: true; payload: AccountPayload }
  | { ok: false; code: AccountValidationCode };

export function validateAccountName(name: string): string | null {
  const trimmed = name.trim();
  if (trimmed.length < 2 || trimmed.length > 255) return null;
  return trimmed;
}

export function validateAccountDraft(
  draft: AccountDraft,
): AccountValidationResult {
  const name = validateAccountName(draft.name);
  if (!name) return { ok: false, code: "name" };
  const initialBalance = normalizeMoneyInput(draft.initialBalance, {
    allowZero: true,
  });
  if (initialBalance === null) return { ok: false, code: "initialBalance" };
  return {
    ok: true,
    payload: {
      name,
      type: draft.type,
      initial_balance: initialBalance,
    },
  };
}

export function accountOptionsFromAccounts(
  accounts: FinancialAccount[],
): FinancialAccountOption[] {
  return accounts.map((account) => ({
    id: account.id,
    name: account.name,
    type: account.type,
    is_active: account.is_active,
  }));
}

export type AccountWithBalance = FinancialAccount & { balance: string };

export function mergeAccountBalances(
  accounts: FinancialAccount[],
  balances: AccountBalance[],
): AccountWithBalance[] {
  const balancesByAccount = new Map(
    balances.map((balance) => [balance.account_id, balance.balance]),
  );
  return accounts.map((account) => ({
    ...account,
    balance: balancesByAccount.get(account.id) ?? account.initial_balance,
  }));
}

export type DreRowKey =
  | "grossRevenue"
  | "deductions"
  | "costs"
  | "operatingExpenses"
  | "netProfit"
  | "commissionsAccrued"
  | "tithe"
  | "offering"
  | "afterTithe";

export type DreRow = {
  key: DreRowKey;
  value: string;
  negative: boolean;
  highlight: boolean;
};

export function buildDreRows(dre: Dre): DreRow[] {
  const rows: DreRow[] = [
    {
      key: "grossRevenue",
      value: dre.gross_revenue,
      negative: false,
      highlight: false,
    },
    {
      key: "deductions",
      value: dre.deductions,
      negative: true,
      highlight: false,
    },
    { key: "costs", value: dre.costs, negative: true, highlight: false },
    {
      key: "operatingExpenses",
      value: dre.operating_expenses,
      negative: true,
      highlight: false,
    },
    {
      key: "netProfit",
      value: dre.net_profit,
      negative: false,
      highlight: true,
    },
    {
      key: "commissionsAccrued",
      value: dre.commissions_accrued,
      negative: false,
      highlight: false,
    },
  ];

  if (dre.tithe_enabled) {
    rows.push(
      {
        key: "tithe",
        value: dre.tithe_amount,
        negative: true,
        highlight: false,
      },
      {
        key: "offering",
        value: dre.offering_amount,
        negative: true,
        highlight: false,
      },
      {
        key: "afterTithe",
        value: dre.after_tithe_and_offering,
        negative: false,
        highlight: false,
      },
    );
  }

  return rows;
}
