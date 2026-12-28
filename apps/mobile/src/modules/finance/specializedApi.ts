import { authenticatedRequest } from "../../api";
import type {
  CreatePayrollInput,
  PartnerStatement,
  PartnerSummaryItem,
  PayrollEntry,
  PayrollSettlement,
  TitheDelivery,
  TitheDeliveryInput,
  TitheSummary,
  UpdatePayrollInput,
} from "./specializedTypes";

function periodQuery(fromDate: string, toDate: string): URLSearchParams {
  return new URLSearchParams({
    from_date: fromDate,
    to_date: toDate,
  });
}

export async function getPayroll(
  fromDate: string,
  toDate: string,
  settlement?: PayrollSettlement,
): Promise<PayrollEntry[]> {
  const params = periodQuery(fromDate, toDate);
  if (settlement) params.set("settlement", settlement);
  return authenticatedRequest<PayrollEntry[]>(
    `/api/v1/payroll?${params.toString()}`,
  );
}

export async function createPayroll(
  input: CreatePayrollInput,
): Promise<PayrollEntry> {
  return authenticatedRequest<PayrollEntry>("/api/v1/payroll", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updatePayroll(
  id: string,
  changes: UpdatePayrollInput,
): Promise<PayrollEntry> {
  return authenticatedRequest<PayrollEntry>(
    `/api/v1/payroll/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      body: JSON.stringify(changes),
    },
  );
}

export async function deletePayroll(id: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/payroll/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}

export async function getPartnerPayrollSummary(
  fromDate: string,
  toDate: string,
): Promise<PartnerSummaryItem[]> {
  const params = periodQuery(fromDate, toDate);
  return authenticatedRequest<PartnerSummaryItem[]>(
    `/api/v1/payroll/partners/summary?${params.toString()}`,
  );
}

export async function getPartnerStatement(
  userId: string,
  fromDate: string,
  toDate: string,
): Promise<PartnerStatement> {
  const params = periodQuery(fromDate, toDate);
  return authenticatedRequest<PartnerStatement>(
    `/api/v1/payroll/partners/${encodeURIComponent(userId)}/statement?${params.toString()}`,
  );
}

export async function getTitheSummary(
  fromDate: string,
  toDate: string,
): Promise<TitheSummary> {
  const params = periodQuery(fromDate, toDate);
  return authenticatedRequest<TitheSummary>(
    `/api/v1/finance/tithe?${params.toString()}`,
  );
}

export async function createTitheDelivery(
  input: TitheDeliveryInput,
): Promise<TitheDelivery> {
  return authenticatedRequest<TitheDelivery>(
    "/api/v1/finance/tithe/deliveries",
    {
      method: "POST",
      body: JSON.stringify(input),
    },
  );
}

export async function deleteTitheDelivery(id: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/finance/tithe/deliveries/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}
