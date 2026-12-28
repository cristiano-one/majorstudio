import { authenticatedRequest } from "../../api";
import type {
  FinancialAccount,
  FinancialCategory,
  FinancialEntry,
  FinancialEntryStatus,
} from "../../api";

export type FinanceAccountType = "CASH" | "BANK";

export type Dre = {
  from_date: string;
  to_date: string;
  gross_revenue: string;
  deductions: string;
  costs: string;
  operating_expenses: string;
  net_profit: string;
  commissions_accrued: string;
  tithe_enabled: boolean;
  tithe_percentage: string;
  tithe_amount: string;
  offering_amount: string;
  after_tithe_and_offering: string;
};

export type FinanceSaleItem = {
  appointment_id: string;
  starts_at: string;
  client_name: string;
  service_name: string;
  collaborator_name: string;
  gross_amount: string;
  cost_amount: string;
  commission_amount: string;
  net_amount: string;
};

export type FinanceSalesSummary = {
  from_date: string;
  to_date: string;
  items: FinanceSaleItem[];
  gross_total: string;
  net_total: string;
};

export type FinancialEntryUpdate = Partial<{
  account_id: string;
  category: FinancialCategory;
  description: string;
  amount: string;
  competence_date: string;
  cash_date: string | null;
  status: FinancialEntryStatus;
}>;

export async function updateFinancialEntry(
  id: string,
  changes: FinancialEntryUpdate,
): Promise<FinancialEntry> {
  return authenticatedRequest<FinancialEntry>(`/api/v1/finance/entries/${id}`, {
    method: "PATCH",
    body: JSON.stringify(changes),
  });
}

export async function deleteFinancialEntry(id: string): Promise<void> {
  await authenticatedRequest<void>(`/api/v1/finance/entries/${id}`, {
    method: "DELETE",
  });
}

export async function markFinancialEntryPaid(
  id: string,
  cashDate: string,
): Promise<FinancialEntry> {
  return updateFinancialEntry(id, { status: "PAID", cash_date: cashDate });
}

export async function createFinancialAccount(input: {
  name: string;
  type: FinanceAccountType;
  initial_balance: string;
}): Promise<FinancialAccount> {
  return authenticatedRequest<FinancialAccount>("/api/v1/finance/accounts", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateFinancialAccount(
  id: string,
  changes: { name?: string; is_active?: boolean },
): Promise<FinancialAccount> {
  return authenticatedRequest<FinancialAccount>(
    `/api/v1/finance/accounts/${id}`,
    {
      method: "PATCH",
      body: JSON.stringify(changes),
    },
  );
}

export async function deleteFinancialAccount(id: string): Promise<void> {
  await authenticatedRequest<void>(`/api/v1/finance/accounts/${id}`, {
    method: "DELETE",
  });
}

export async function getFinanceDre(
  fromDate: string,
  toDate: string,
): Promise<Dre> {
  const params = new URLSearchParams({
    from_date: fromDate,
    to_date: toDate,
  });
  return authenticatedRequest<Dre>(`/api/v1/finance/dre?${params.toString()}`);
}

export async function getFinanceSales(
  fromDate: string,
  toDate: string,
): Promise<FinanceSalesSummary> {
  const params = new URLSearchParams({
    from_date: fromDate,
    to_date: toDate,
  });
  return authenticatedRequest<FinanceSalesSummary>(
    `/api/v1/finance/sales?${params.toString()}`,
  );
}
