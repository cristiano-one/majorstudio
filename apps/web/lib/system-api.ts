import type { BusinessProfile } from "./profiles";
import {
  billingExportFallbackFilename,
  buildSystemBillingQuery,
  parseBillingExportFilename,
} from "./system-dashboard";

export type SystemBillingStatus =
  | "ACTIVE"
  | "PAST_DUE"
  | "BLOCKED"
  | "CANCELED";

export type SystemBillingStatusFilter =
  | "ALL"
  | "ACTIVE"
  | "PAST_DUE"
  | "BLOCKED"
  | "CANCELED"
  | "UNCONFIGURED";

export type SystemBillingEffectiveStatus = Exclude<
  SystemBillingStatusFilter,
  "ALL"
>;

export type SystemTenantBilling = {
  plan_name: string;
  monthly_price: string;
  due_day: number;
  closing_day: number | null;
  grace_days: number;
  paid_until: string | null;
  access_override_until: string | null;
  contract_started_on: string | null;
  contract_ends_on: string | null;
  status: SystemBillingStatus;
  blocked_at: string | null;
  blocked_reason: string | null;
};

export type SystemTenant = {
  id: string;
  name: string;
  slug: string;
  tax_regime: "MEI" | "COMPLETE";
  business_profile: BusinessProfile;
  is_active: boolean;
  created_at: string;
  billing: SystemTenantBilling;
};

export type SystemPaymentMethod =
  | "PIX"
  | "BOLETO"
  | "CARD"
  | "TRANSFER"
  | "CASH"
  | "OTHER";

export type SystemPayment = {
  id: string;
  tenant_id: string;
  amount: string;
  paid_at: string;
  method: string;
  reference: string | null;
  notes: string | null;
  period_start: string | null;
  period_end: string | null;
  created_at: string;
};

export type SystemBillingUpdateInput = {
  plan_name: string;
  monthly_price: string;
  due_day: number;
  grace_days: number;
  paid_until: string | null;
  closing_day?: number | null;
  contract_started_on?: string | null;
  contract_ends_on?: string | null;
};

export type SystemBillingExportFormat = "xlsx" | "csv";

export type SystemBillingDashboardFilters = {
  from?: string;
  to?: string;
  status?: SystemBillingStatusFilter;
  q?: string;
  contract_ends_before?: string;
};

export type SystemBillingDashboardSummary = {
  total_tenants: number;
  configured_tenants: number;
  unconfigured_tenants: number;
  active_tenants: number;
  past_due_tenants: number;
  blocked_tenants: number;
  canceled_tenants: number;
  paying_tenants_in_period: number;
  payments_count_in_period: number;
  total_paid_in_period: string;
  average_ticket_in_period: string;
  mrr: string;
  overdue_amount: string;
  contracts_ending_soon: number;
};

export type SystemBillingStatusDistributionItem = {
  status: SystemBillingEffectiveStatus;
  count: number;
};

export type SystemBillingMonthlyPoint = {
  month: string;
  paid_amount: string;
  payments_count: number;
  paying_tenants: number;
};

export type SystemBillingPaymentMethodTotal = {
  method: SystemPaymentMethod;
  amount: string;
  count: number;
};

export type SystemBillingTopClinic = {
  tenant_id: string;
  name: string;
  slug: string;
  paid_amount: string;
  payments_count: number;
};

export type SystemBillingClinicRow = {
  tenant_id: string;
  name: string;
  slug: string;
  is_active: boolean;
  plan_name: string;
  monthly_price: string;
  due_day: number;
  closing_day: number | null;
  grace_days: number;
  paid_until: string | null;
  access_override_until: string | null;
  contract_started_on: string | null;
  contract_ends_on: string | null;
  status: SystemBillingEffectiveStatus;
  stored_status: SystemBillingStatus;
  blocked_at: string | null;
  blocked_reason: string | null;
  last_payment_at: string | null;
  last_payment_amount: string | null;
  paid_in_period: boolean;
  paid_amount_in_period: string;
  payments_count_in_period: number;
  overdue_days: number;
  contract_ends_soon: boolean;
};

export type SystemBillingDashboard = {
  generated_at: string;
  period_from: string;
  period_to: string;
  today: string;
  summary: SystemBillingDashboardSummary;
  status_distribution: SystemBillingStatusDistributionItem[];
  monthly_series: SystemBillingMonthlyPoint[];
  payment_methods: SystemBillingPaymentMethodTotal[];
  top_clinics: SystemBillingTopClinic[];
  clinics: SystemBillingClinicRow[];
};

export type SystemPaymentInput = {
  amount: string;
  paid_at: string;
  paid_until: string;
  method: SystemPaymentMethod;
  reference?: string | null;
  notes?: string | null;
};

export type SystemMercadoPagoStatus = {
  configured: boolean;
  oauth_configured: boolean;
  pix_enabled: boolean;
  preapproval_enabled: boolean;
  webhook_url: string;
};

export type SystemMercadoPagoCharge = {
  id: string;
  tenant_id: string;
  amount: string;
  status: "PENDING" | "PAID" | "EXPIRED" | "CANCELLED" | "FAILED";
  pix_copy_paste: string;
  qr_code_data_uri: string;
  expires_at: string;
  paid_at: string | null;
  created_at: string;
};

export type SystemMercadoPagoPreapproval = {
  id: string;
  status: "PENDING" | "AUTHORIZED" | "PAUSED" | "CANCELLED";
  checkout_url: string | null;
  amount: string;
  payer_email: string | null;
  created_at: string;
};

const TOKEN_KEY = "major-system-token";
export const SYSTEM_UNAUTHORIZED_EVENT = "major:system-unauthorized";
export const SYSTEM_STEP_UP_HEADER = "X-System-Step-Up-Token";

export const SYSTEM_STEP_UP_ACTIONS = {
  updateProfile: "tenant.profile",
  updateBilling: "tenant.billing",
  recordPayment: "tenant.payment",
  blockTenant: "tenant.block",
  unblockTenant: "tenant.unblock",
  cancelTenant: "tenant.cancel",
  reactivateTenant: "tenant.reactivate",
} as const;

export type SystemStepUpAction =
  (typeof SYSTEM_STEP_UP_ACTIONS)[keyof typeof SYSTEM_STEP_UP_ACTIONS];

export class SystemApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "SystemApiError";
    this.status = status;
  }
}

export function getSystemToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(TOKEN_KEY);
}

export function setSystemToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.sessionStorage.setItem(TOKEN_KEY, token);
  else window.sessionStorage.removeItem(TOKEN_KEY);
}

function notifySystemUnauthorized(): void {
  setSystemToken(null);
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(SYSTEM_UNAUTHORIZED_EVENT));
  }
}

async function systemRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const token = getSystemToken();
  const response = await fetch(path, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(token ? { "X-System-Token": token } : {}),
      ...init.headers,
    },
    cache: "no-store",
  });
  if (!response.ok) {
    let message = "Falha no console do sistema";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      }
    } catch {
      // Mantém a mensagem padrão.
    }
    if (response.status === 401) {
      notifySystemUnauthorized();
    }
    throw new SystemApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function systemTenantPath(tenantId: string, suffix = ""): string {
  return `/api/v1/system/tenants/${encodeURIComponent(tenantId)}${suffix}`;
}

/**
 * Valida o token step-up antes de qualquer mutação. Token ausente ou vazio
 * falha fechado sem chamar a API.
 */
function requireSystemStepUpToken(stepUpToken: string): string {
  const token = typeof stepUpToken === "string" ? stepUpToken.trim() : "";
  if (!token) {
    throw new SystemApiError(
      "Token step-up obrigatório para esta ação.",
      400,
    );
  }
  return token;
}

function systemMutationInit(
  stepUpToken: string,
  method: "POST" | "PATCH",
  body: unknown,
): RequestInit {
  const token = requireSystemStepUpToken(stepUpToken);
  return {
    method,
    body: JSON.stringify(body),
    headers: { [SYSTEM_STEP_UP_HEADER]: token },
  };
}

export async function systemLogin(password: string): Promise<void> {
  const data = await fetch("/api/v1/system/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ password }),
    cache: "no-store",
  });
  if (!data.ok) {
    let message = "Senha master inválida";
    try {
      const body = (await data.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      }
    } catch {
      // Mantém a mensagem padrão.
    }
    throw new SystemApiError(message, data.status);
  }
  const body = (await data.json()) as { token: string };
  setSystemToken(body.token);
}

export async function systemLogout(): Promise<void> {
  try {
    await systemRequest<void>("/api/v1/system/logout", { method: "POST" });
  } finally {
    setSystemToken(null);
  }
}

export async function getSystemTenants(): Promise<SystemTenant[]> {
  return systemRequest<SystemTenant[]>("/api/v1/system/tenants");
}

export async function getSystemBillingDashboard(
  filters: SystemBillingDashboardFilters = {},
  init: { signal?: AbortSignal } = {},
): Promise<SystemBillingDashboard> {
  const query = buildSystemBillingQuery(filters);
  const path = `/api/v1/system/billing/dashboard${query ? `?${query}` : ""}`;
  return systemRequest<SystemBillingDashboard>(path, {
    method: "GET",
    signal: init.signal,
  });
}

export async function downloadSystemBillingExport(
  filters: SystemBillingDashboardFilters,
  format: SystemBillingExportFormat,
): Promise<{ filename: string }> {
  const query = buildSystemBillingQuery(filters, format);
  const path = `/api/v1/system/billing/export${query ? `?${query}` : ""}`;
  const token = getSystemToken();
  const response = await fetch(path, {
    method: "GET",
    headers: {
      ...(token ? { "X-System-Token": token } : {}),
      Accept:
        format === "csv"
          ? "text/csv"
          : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    },
    cache: "no-store",
  });
  if (!response.ok) {
    let message = "Falha ao exportar cobranças";
    try {
      const body = (await response.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail.trim()) {
        message = body.detail;
      }
    } catch {
      // Mantém a mensagem padrão.
    }
    if (response.status === 401) {
      notifySystemUnauthorized();
    }
    throw new SystemApiError(message, response.status);
  }
  const fallback = billingExportFallbackFilename(format, filters);
  const filename = parseBillingExportFilename(
    response.headers.get("Content-Disposition"),
    fallback,
  );
  const blob = await response.blob();
  const objectUrl = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = objectUrl;
    link.download = filename;
    link.rel = "noopener";
    link.style.display = "none";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    if (typeof window !== "undefined") {
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } else {
      URL.revokeObjectURL(objectUrl);
    }
  }
  return { filename };
}

export async function updateSystemProfile(
  tenantId: string,
  profile: BusinessProfile,
  stepUpToken: string,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/profile"),
    systemMutationInit(stepUpToken, "PATCH", {
      business_profile: profile,
    }),
  );
}

export async function updateSystemBilling(
  tenantId: string,
  input: SystemBillingUpdateInput,
  stepUpToken: string,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing"),
    systemMutationInit(stepUpToken, "PATCH", input),
  );
}

export async function recordSystemPayment(
  tenantId: string,
  input: SystemPaymentInput,
  stepUpToken: string,
): Promise<SystemPayment> {
  return systemRequest<SystemPayment>(
    systemTenantPath(tenantId, "/billing/payments"),
    systemMutationInit(stepUpToken, "POST", input),
  );
}

export async function getSystemPayments(
  tenantId: string,
): Promise<SystemPayment[]> {
  return systemRequest<SystemPayment[]>(
    systemTenantPath(tenantId, "/billing/payments"),
  );
}

export async function blockSystemTenant(
  tenantId: string,
  reason: string,
  stepUpToken: string,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/block"),
    systemMutationInit(stepUpToken, "POST", { reason }),
  );
}

export async function unblockSystemTenant(
  tenantId: string,
  accessOverrideUntil: string | null | undefined,
  stepUpToken: string,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/unblock"),
    systemMutationInit(
      stepUpToken,
      "POST",
      accessOverrideUntil
        ? { access_override_until: accessOverrideUntil }
        : {},
    ),
  );
}

export async function cancelSystemTenant(
  tenantId: string,
  reason: string | undefined,
  stepUpToken: string,
): Promise<SystemTenant> {
  const trimmed = reason?.trim();
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/cancel"),
    systemMutationInit(
      stepUpToken,
      "POST",
      trimmed ? { reason: trimmed } : {},
    ),
  );
}

export async function reactivateSystemTenant(
  tenantId: string,
  accessOverrideUntil: string | null | undefined,
  stepUpToken: string,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/reactivate"),
    systemMutationInit(
      stepUpToken,
      "POST",
      accessOverrideUntil
        ? { access_override_until: accessOverrideUntil }
        : {},
    ),
  );
}

function systemMercadoPagoTenantPath(
  tenantId: string,
  suffix = "",
): string {
  return `/api/v1/system/billing/tenants/${encodeURIComponent(tenantId)}/mercadopago${suffix}`;
}

export async function getSystemMercadoPagoStatus(): Promise<SystemMercadoPagoStatus> {
  return systemRequest<SystemMercadoPagoStatus>(
    "/api/v1/system/billing/mercadopago/status",
  );
}

export async function createSystemMercadoPagoPix(
  tenantId: string,
  stepUpToken: string,
  input: { amount?: string | null; description?: string | null } = {},
): Promise<SystemMercadoPagoCharge> {
  return systemRequest<SystemMercadoPagoCharge>(
    systemMercadoPagoTenantPath(tenantId, "/pix"),
    systemMutationInit(stepUpToken, "POST", {
      amount: input.amount?.trim() || null,
      description: input.description?.trim() || null,
    }),
  );
}

export async function getSystemMercadoPagoCharge(
  tenantId: string,
  chargeId: string,
): Promise<SystemMercadoPagoCharge> {
  return systemRequest<SystemMercadoPagoCharge>(
    systemMercadoPagoTenantPath(
      tenantId,
      `/charges/${encodeURIComponent(chargeId)}`,
    ),
  );
}

export async function createSystemMercadoPagoPreapproval(
  tenantId: string,
  payerEmail: string,
  stepUpToken: string,
  amount?: string | null,
): Promise<SystemMercadoPagoPreapproval> {
  return systemRequest<SystemMercadoPagoPreapproval>(
    systemMercadoPagoTenantPath(tenantId, "/preapproval"),
    systemMutationInit(stepUpToken, "POST", {
      payer_email: payerEmail.trim(),
      amount: amount?.trim() || null,
    }),
  );
}
