import type { EmploymentType } from "../../api";

export type PayrollKind =
  | "SALARY"
  | "ADVANCE"
  | "PRO_LABORE"
  | "COMMISSION_PAYOUT"
  | "PARTNER_PAYOUT";

export type PayrollStatus = "PENDING" | "PAID";

export type PayrollSettlement = "PAYROLL" | "PARTNER";

export type CommissionBase = "GROSS" | "NET";

export type PayrollEntry = {
  id: string;
  user_id: string;
  user_name: string;
  kind: PayrollKind;
  description: string;
  amount: string;
  competence_date: string;
  status: PayrollStatus;
  cash_date: string | null;
  financial_entry_id: string | null;
  created_at: string;
};

export type CreatePayrollInput = {
  user_id: string;
  kind: PayrollKind;
  description: string;
  amount: string;
  competence_date: string;
  status?: PayrollStatus;
  cash_date?: string | null;
  account_id?: string | null;
};

export type UpdatePayrollInput = {
  kind?: PayrollKind;
  description?: string;
  amount?: string;
  competence_date?: string;
  status?: PayrollStatus;
  cash_date?: string | null;
  account_id?: string | null;
};

export type PartnerSummaryItem = {
  user_id: string;
  full_name: string;
  employment_type: EmploymentType;
  commission_percentage: string | null;
  commission_base: CommissionBase;
  completed_appointments: number;
  completed_sales: number;
  gross_revenue: string;
  commission_accrued: string;
  payouts_paid: string;
  payouts_pending: string;
  balance: string;
};

export type PartnerPayoutItem = {
  id: string;
  description: string;
  amount: string;
  competence_date: string;
  cash_date: string | null;
  status: PayrollStatus;
  financial_entry_id: string | null;
};

export type PartnerStatement = {
  partner: {
    id: string;
    full_name: string;
    employment_type: EmploymentType;
    commission_percentage: string | null;
    commission_base: CommissionBase;
  };
  from_date: string;
  to_date: string;
  completed_appointments: number;
  completed_sales: number;
  gross_revenue: string;
  commission_accrued: string;
  payouts_paid: string;
  payouts_pending: string;
  balance: string;
  payouts: PartnerPayoutItem[];
  generated_at: string;
};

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

export type TitheDelivery = {
  id: string;
  competence_date: string;
  tithe_amount: string;
  offering_amount: string;
  note: string | null;
  created_at: string;
};

export type TitheDeliveryInput = {
  competence_date: string;
  tithe_amount: string;
  offering_amount: string;
  note?: string | null;
};

export type TitheSummary = {
  dre: Dre;
  deliveries: TitheDelivery[];
  delivered_tithe: string;
  delivered_offering: string;
  pending_tithe: string;
  pending_offering: string;
};

export type PartnerOption = {
  id: string;
  full_name: string;
  employment_type: EmploymentType;
};
