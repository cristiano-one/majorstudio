import type { BusinessProfile } from "./profiles";

export type SystemBillingStatus =
  | "ACTIVE"
  | "PAST_DUE"
  | "BLOCKED"
  | "CANCELED";

export type SystemTenantBilling = {
  plan_name: string;
  monthly_price: string;
  due_day: number;
  grace_days: number;
  paid_until: string | null;
  access_override_until: string | null;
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
};

export type SystemPaymentInput = {
  amount: string;
  paid_at: string;
  paid_until: string;
  method: SystemPaymentMethod;
  reference?: string | null;
  notes?: string | null;
};

const TOKEN_KEY = "major-system-token";

export function getSystemToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(TOKEN_KEY);
}

export function setSystemToken(token: string | null): void {
  if (typeof window === "undefined") return;
  if (token) window.sessionStorage.setItem(TOKEN_KEY, token);
  else window.sessionStorage.removeItem(TOKEN_KEY);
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
    throw new Error(message);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

function systemTenantPath(tenantId: string, suffix = ""): string {
  return `/api/v1/system/tenants/${encodeURIComponent(tenantId)}${suffix}`;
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
    throw new Error(message);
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

export async function updateSystemProfile(
  tenantId: string,
  profile: BusinessProfile,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/profile"),
    {
      method: "PATCH",
      body: JSON.stringify({ business_profile: profile }),
    },
  );
}

export async function updateSystemBilling(
  tenantId: string,
  input: SystemBillingUpdateInput,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(systemTenantPath(tenantId, "/billing"), {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export async function recordSystemPayment(
  tenantId: string,
  input: SystemPaymentInput,
): Promise<SystemPayment> {
  return systemRequest<SystemPayment>(
    systemTenantPath(tenantId, "/billing/payments"),
    {
      method: "POST",
      body: JSON.stringify(input),
    },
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
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/block"),
    {
      method: "POST",
      body: JSON.stringify({ reason }),
    },
  );
}

export async function unblockSystemTenant(
  tenantId: string,
  accessOverrideUntil?: string | null,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/unblock"),
    {
      method: "POST",
      body: JSON.stringify(
        accessOverrideUntil
          ? { access_override_until: accessOverrideUntil }
          : {},
      ),
    },
  );
}

export async function cancelSystemTenant(
  tenantId: string,
  reason?: string,
): Promise<SystemTenant> {
  const trimmed = reason?.trim();
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/cancel"),
    {
      method: "POST",
      body: JSON.stringify(trimmed ? { reason: trimmed } : {}),
    },
  );
}

export async function reactivateSystemTenant(
  tenantId: string,
  accessOverrideUntil?: string | null,
): Promise<SystemTenant> {
  return systemRequest<SystemTenant>(
    systemTenantPath(tenantId, "/billing/reactivate"),
    {
      method: "POST",
      body: JSON.stringify(
        accessOverrideUntil
          ? { access_override_until: accessOverrideUntil }
          : {},
      ),
    },
  );
}
