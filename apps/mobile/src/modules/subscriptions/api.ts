import { authenticatedRequest } from "../../api";

export type BillingCycle = "MONTHLY" | "QUARTERLY";

export type SubscriptionStatus =
  | "PENDING_PAYMENT"
  | "ACTIVE"
  | "CANCELLED"
  | "EXPIRED";

export type SubscriptionPlanItem = {
  id: string;
  service_id: string;
  uses_per_cycle: number;
  min_interval_days: number | null;
  allowed_weekdays: number[] | null;
};

export type SubscriptionPlan = {
  id: string;
  tenant_id: string;
  name: string;
  description: string | null;
  price: string;
  billing_cycle: BillingCycle;
  is_active: boolean;
  items: SubscriptionPlanItem[];
};

export type SubscriptionQuota = {
  service_id: string;
  service_name: string;
  uses_per_cycle: number;
  used: number;
  remaining: number;
  min_interval_days: number | null;
  allowed_weekdays: number[] | null;
};

export type ClientSubscription = {
  id: string;
  client_id: string;
  client_name: string;
  plan_id: string;
  plan_name: string;
  status: SubscriptionStatus;
  started_at: string;
  current_period_start: string;
  current_period_end: string;
  quotas: SubscriptionQuota[];
};

export type SubscriptionPlanItemInput = {
  service_id: string;
  uses_per_cycle: number;
  min_interval_days: number | null;
  allowed_weekdays: number[] | null;
};

export type CreateSubscriptionPlanInput = {
  name: string;
  description?: string;
  price: string;
  billing_cycle: BillingCycle;
  items: SubscriptionPlanItemInput[];
  is_active?: boolean;
};

export type UpdateSubscriptionPlanInput = {
  name?: string;
  description?: string | null;
  price?: string;
  billing_cycle?: BillingCycle;
  is_active?: boolean;
};

export async function getSubscriptionPlans(): Promise<SubscriptionPlan[]> {
  return authenticatedRequest<SubscriptionPlan[]>(
    "/api/v1/subscription-plans",
  );
}

export async function createSubscriptionPlan(
  input: CreateSubscriptionPlanInput,
): Promise<SubscriptionPlan> {
  return authenticatedRequest<SubscriptionPlan>("/api/v1/subscription-plans", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateSubscriptionPlan(
  id: string,
  changes: UpdateSubscriptionPlanInput,
): Promise<SubscriptionPlan> {
  return authenticatedRequest<SubscriptionPlan>(
    `/api/v1/subscription-plans/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      body: JSON.stringify(changes),
    },
  );
}

export async function deleteSubscriptionPlan(id: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/subscription-plans/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}

export async function getSubscriptions(): Promise<ClientSubscription[]> {
  return authenticatedRequest<ClientSubscription[]>("/api/v1/subscriptions");
}

export async function createClientSubscription(
  clientId: string,
  planId: string,
): Promise<ClientSubscription> {
  return authenticatedRequest<ClientSubscription>(
    `/api/v1/clients/${encodeURIComponent(clientId)}/subscriptions`,
    {
      method: "POST",
      body: JSON.stringify({ plan_id: planId }),
    },
  );
}

export async function cancelSubscription(
  id: string,
): Promise<ClientSubscription> {
  return authenticatedRequest<ClientSubscription>(
    `/api/v1/subscriptions/${encodeURIComponent(id)}/cancel`,
    { method: "POST" },
  );
}

export async function deleteSubscription(id: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/subscriptions/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}
