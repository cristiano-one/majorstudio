import {
  authenticatedRequest,
  type EmploymentType,
  type TenantSettings,
  type UserSummary,
} from "../../api";

export type CommissionBase = "GROSS" | "NET";
export type CommissionTargetType = "SERVICE" | "PRODUCT";
export type TeamUserRole = "ADMIN" | "COLLABORATOR";

export type CommissionRule = {
  id: string;
  target_type: CommissionTargetType;
  service_id: string | null;
  inventory_item_id: string | null;
  user_id: string;
  percentage: string;
  base: CommissionBase;
  is_active: boolean;
};

export type CommissionRuleInput = {
  target_type: CommissionTargetType;
  service_id?: string | null;
  inventory_item_id?: string | null;
  user_id: string;
  percentage: string;
  base: CommissionBase;
  is_active?: boolean;
};

export type CommissionRuleFilters = {
  target_type?: CommissionTargetType;
  service_id?: string;
  inventory_item_id?: string;
  user_id?: string;
};

export type CreateTeamUserInput = {
  full_name: string;
  email: string;
  password: string;
  role: TeamUserRole;
  commission_percentage?: string | null;
  commission_base?: CommissionBase;
  employment_type?: EmploymentType;
  can_manage_ai_inbox?: boolean;
  can_earn_product_commission?: boolean;
};

export type InviteTeamUserInput = Omit<CreateTeamUserInput, "password">;

export type UpdateTeamUserInput = {
  full_name?: string;
  is_active?: boolean;
  role?: TeamUserRole;
  commission_percentage?: string | null;
  commission_base?: CommissionBase;
  employment_type?: EmploymentType;
  can_manage_ai_inbox?: boolean;
  can_earn_product_commission?: boolean;
};

export type TenantCommissionDefaultInput = {
  default_commission_percentage: string | null;
  default_commission_base: CommissionBase;
};

export async function createTeamUser(
  input: CreateTeamUserInput,
): Promise<UserSummary> {
  return authenticatedRequest<UserSummary>("/api/v1/users", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function inviteTeamUser(
  input: InviteTeamUserInput,
): Promise<UserSummary> {
  return authenticatedRequest<UserSummary>("/api/v1/users/invite", {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export async function updateTeamUser(
  id: string,
  changes: UpdateTeamUserInput,
): Promise<UserSummary> {
  return authenticatedRequest<UserSummary>(
    `/api/v1/users/${encodeURIComponent(id)}`,
    {
      method: "PATCH",
      body: JSON.stringify(changes),
    },
  );
}

export async function deleteTeamUser(id: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/users/${encodeURIComponent(id)}`,
    { method: "DELETE" },
  );
}

export async function getCommissionRules(
  filters: CommissionRuleFilters = {},
): Promise<CommissionRule[]> {
  const query = new URLSearchParams();
  if (filters.target_type) query.set("target_type", filters.target_type);
  if (filters.service_id) query.set("service_id", filters.service_id);
  if (filters.inventory_item_id) {
    query.set("inventory_item_id", filters.inventory_item_id);
  }
  if (filters.user_id) query.set("user_id", filters.user_id);
  const suffix = query.toString();
  return authenticatedRequest<CommissionRule[]>(
    `/api/v1/commission-rules${suffix ? `?${suffix}` : ""}`,
  );
}

export async function upsertCommissionRule(
  input: CommissionRuleInput,
): Promise<CommissionRule> {
  return authenticatedRequest<CommissionRule>("/api/v1/commission-rules", {
    method: "PUT",
    body: JSON.stringify(input),
  });
}

export async function deleteCommissionRule(ruleId: string): Promise<void> {
  await authenticatedRequest<void>(
    `/api/v1/commission-rules/${encodeURIComponent(ruleId)}`,
    { method: "DELETE" },
  );
}

export async function updateTenantCommissionDefaults(
  input: TenantCommissionDefaultInput,
): Promise<TenantSettings> {
  return authenticatedRequest<TenantSettings>("/api/v1/tenants/settings", {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}
