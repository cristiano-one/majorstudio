import type {
  EmploymentType,
  Me,
  TenantSettings,
  UserSummary,
} from "../../api";
import { normalizeMoneyInput } from "../../money";
import type {
  PartnerOption,
  PartnerSummaryItem,
  PayrollKind,
  PayrollStatus,
} from "./specializedTypes";

export type ValidationErrorKey =
  | "errors.invalidDate"
  | "errors.invalidAmount"
  | "errors.descriptionRequired"
  | "errors.paymentDate"
  | "errors.accountRequired"
  | "errors.selectProfessional"
  | "errors.selectPartner"
  | "errors.titheRequired"
  | "errors.invalidTitheAmount";

export type ValidationResult<T> =
  | { ok: true; value: T }
  | { ok: false; error: ValidationErrorKey };

export function isOwnerRole(role: string | null | undefined): boolean {
  return role === "OWNER";
}

export function canManagePayroll(
  me: Pick<Me, "role"> | null | undefined,
): boolean {
  return isOwnerRole(me?.role);
}

export function canManagePartnerPayouts(
  me: Pick<Me, "role"> | null | undefined,
): boolean {
  return isOwnerRole(me?.role);
}

export function isTitheModuleEnabled(
  settings: Pick<TenantSettings, "enable_tithe_and_offering"> | null | undefined,
): boolean {
  return Boolean(settings?.enable_tithe_and_offering);
}

export function canManageTithe(
  me: Pick<Me, "role"> | null | undefined,
  settings: Pick<TenantSettings, "enable_tithe_and_offering"> | null | undefined,
): boolean {
  return canManagePayroll(me) && isTitheModuleEnabled(settings);
}

export function isPartnerEmploymentType(
  employmentType: EmploymentType | null | undefined,
): employmentType is "PARTNER" | "MEI" {
  return employmentType === "PARTNER" || employmentType === "MEI";
}

export function buildPartnerOptions(
  users: UserSummary[],
  summary: PartnerSummaryItem[],
): PartnerOption[] {
  const map = new Map<string, PartnerOption>();
  for (const user of users) {
    if (user.is_active && isPartnerEmploymentType(user.employment_type)) {
      map.set(user.id, {
        id: user.id,
        full_name: user.full_name,
        employment_type: user.employment_type,
      });
    }
  }
  for (const item of summary) {
    if (
      isPartnerEmploymentType(item.employment_type) &&
      !map.has(item.user_id)
    ) {
      map.set(item.user_id, {
        id: item.user_id,
        full_name: item.full_name,
        employment_type: item.employment_type,
      });
    }
  }
  return Array.from(map.values());
}

export function isValidIsoDate(value: string): boolean {
  const trimmed = value.trim();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(trimmed)) return false;
  const [year, month, day] = trimmed.split("-").map(Number);
  if (year < 1000 || month < 1 || month > 12 || day < 1) return false;
  const daysInMonth = new Date(Date.UTC(year, month, 0)).getUTCDate();
  return day <= daysInMonth;
}

export type PayrollFormValues = {
  editingId: string | null;
  editingStatus: PayrollStatus | null;
  userId: string;
  kind: PayrollKind;
  description: string;
  amountInput: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string;
  accountId: string;
};

export type NormalizedPayrollForm = {
  userId: string;
  kind: PayrollKind;
  description: string;
  amount: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string | null;
  accountId: string | null;
};

function validateSettlementBase(values: {
  editingId: string | null;
  editingStatus: PayrollStatus | null;
  description: string;
  amountInput: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string;
  accountId: string;
}): ValidationResult<{
  description: string;
  amount: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string | null;
  accountId: string | null;
}> {
  const description = values.description.trim();
  if (description.length < 2) {
    return { ok: false, error: "errors.descriptionRequired" };
  }
  const amount = normalizeMoneyInput(values.amountInput);
  if (!amount) {
    return { ok: false, error: "errors.invalidAmount" };
  }
  const competenceDate = values.competenceDate.trim();
  if (!isValidIsoDate(competenceDate)) {
    return { ok: false, error: "errors.invalidDate" };
  }
  let cashDate: string | null = null;
  let accountId: string | null = null;
  if (values.status === "PAID") {
    const normalizedCashDate = values.cashDate.trim();
    if (!isValidIsoDate(normalizedCashDate)) {
      return { ok: false, error: "errors.paymentDate" };
    }
    const requiresAccount =
      !values.editingId || values.editingStatus !== "PAID";
    if (requiresAccount && !values.accountId) {
      return { ok: false, error: "errors.accountRequired" };
    }
    cashDate = normalizedCashDate;
    accountId = values.accountId || null;
  }
  return {
    ok: true,
    value: {
      description,
      amount,
      competenceDate,
      status: values.status,
      cashDate,
      accountId,
    },
  };
}

export function validatePayrollForm(
  values: PayrollFormValues,
): ValidationResult<NormalizedPayrollForm> {
  if (!values.editingId && !values.userId.trim()) {
    return { ok: false, error: "errors.selectProfessional" };
  }
  const base = validateSettlementBase(values);
  if (!base.ok) return base;
  return {
    ok: true,
    value: {
      userId: values.userId,
      kind: values.kind,
      ...base.value,
    },
  };
}

export type PartnerPayoutFormValues = {
  editingId: string | null;
  editingStatus: PayrollStatus | null;
  partnerId: string;
  description: string;
  amountInput: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string;
  accountId: string;
};

export type NormalizedPartnerPayoutForm = {
  partnerId: string;
  description: string;
  amount: string;
  competenceDate: string;
  status: PayrollStatus;
  cashDate: string | null;
  accountId: string | null;
};

export function validatePartnerPayoutForm(
  values: PartnerPayoutFormValues,
): ValidationResult<NormalizedPartnerPayoutForm> {
  if (!values.editingId && !values.partnerId.trim()) {
    return { ok: false, error: "errors.selectPartner" };
  }
  const base = validateSettlementBase(values);
  if (!base.ok) return base;
  return {
    ok: true,
    value: {
      partnerId: values.partnerId,
      ...base.value,
    },
  };
}

export type QuickPayValues = {
  cashDate: string;
  accountId: string;
};

export function validateQuickPay(
  values: QuickPayValues,
): ValidationResult<{ cashDate: string; accountId: string }> {
  const cashDate = values.cashDate.trim();
  if (!isValidIsoDate(cashDate)) {
    return { ok: false, error: "errors.paymentDate" };
  }
  if (!values.accountId) {
    return { ok: false, error: "errors.accountRequired" };
  }
  return { ok: true, value: { cashDate, accountId: values.accountId } };
}

export type TitheFormValues = {
  competenceDate: string;
  titheInput: string;
  offeringInput: string;
  note: string;
};

export type NormalizedTitheForm = {
  competenceDate: string;
  titheAmount: string;
  offeringAmount: string;
  note: string | null;
};

export function validateTitheForm(
  values: TitheFormValues,
): ValidationResult<NormalizedTitheForm> {
  const competenceDate = values.competenceDate.trim();
  if (!isValidIsoDate(competenceDate)) {
    return { ok: false, error: "errors.invalidDate" };
  }
  const titheAmount = normalizeMoneyInput(values.titheInput, {
    allowZero: true,
  });
  const offeringAmount = normalizeMoneyInput(values.offeringInput, {
    allowZero: true,
  });
  if (!titheAmount || !offeringAmount) {
    return { ok: false, error: "errors.invalidTitheAmount" };
  }
  if (titheAmount === "0.00" && offeringAmount === "0.00") {
    return { ok: false, error: "errors.titheRequired" };
  }
  return {
    ok: true,
    value: {
      competenceDate,
      titheAmount,
      offeringAmount,
      note: values.note.trim() || null,
    },
  };
}
