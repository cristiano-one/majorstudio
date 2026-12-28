import type {
  Commission,
  CommissionItem,
  CommissionSummary,
  EmploymentType,
  InventoryItem,
  Me,
  Service,
  UserSummary,
} from "../../api";
import type { Locale } from "../../i18n";
import type {
  CommissionBase,
  CommissionRule,
  CommissionRuleInput,
  CommissionTargetType,
  TenantCommissionDefaultInput,
  TeamUserRole,
} from "./api";
import { managementText } from "./messages";

export function normalizeCommissionBase(
  value: string | null | undefined,
): CommissionBase {
  return value === "NET" ? "NET" : "GROSS";
}

export function parseCommissionPercentage(
  raw: string,
  options: { required?: boolean } = {},
): { ok: true; value: string | null } | { ok: false } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return options.required ? { ok: false } : { ok: true, value: null };
  }
  const compact = trimmed.replace(/\s+/g, "");
  if (!/^(?:\d+(?:[.,]\d{1,2})?|[.,]\d{1,2})$/.test(compact)) {
    return { ok: false };
  }
  let normalized = compact.replace(",", ".");
  if (normalized.startsWith(".")) normalized = `0${normalized}`;
  const [whole = "0", fraction = ""] = normalized.split(".");
  const cents =
    BigInt(whole || "0") * 100n +
    BigInt(`${fraction}00`.slice(0, 2));
  if (cents < 0n || cents > 10000n) return { ok: false };
  return {
    ok: true,
    value: `${BigInt(whole || "0")}.${fraction.padEnd(2, "0").slice(0, 2)}`,
  };
}

export function commissionPercentageLabel(
  value: string | null | undefined,
): string {
  return value ? `${value}%` : "—";
}

export function canManageTeam(role: string | null | undefined): boolean {
  return role === "OWNER" || role === "ADMIN";
}

export function assignableRoles(
  actorRole: string | null | undefined,
): TeamUserRole[] {
  if (actorRole === "OWNER") return ["ADMIN", "COLLABORATOR"];
  if (actorRole === "ADMIN") return ["COLLABORATOR"];
  return [];
}

export function canCreateTeamUser(
  actorRole: string | null | undefined,
  role: string,
): boolean {
  if (role === "OWNER") return false;
  return assignableRoles(actorRole).includes(role as TeamUserRole);
}

export function canEditTeamUser(
  actor: Pick<Me, "id" | "role">,
  target: Pick<UserSummary, "id" | "role">,
): boolean {
  if (target.role === "OWNER") return false;
  if (actor.role === "OWNER") return true;
  return actor.role === "ADMIN" && target.role === "COLLABORATOR";
}

export function canToggleTeamUserActive(
  actor: Pick<Me, "id" | "role">,
  target: Pick<UserSummary, "id" | "role">,
): boolean {
  if (actor.id === target.id) return false;
  return canEditTeamUser(actor, target);
}

export function canDeleteTeamUser(
  actor: Pick<Me, "id" | "role">,
  target: Pick<UserSummary, "id" | "role">,
): boolean {
  if (actor.id === target.id) return false;
  if (target.role === "OWNER") return false;
  if (actor.role === "OWNER") return true;
  return actor.role === "ADMIN" && target.role === "COLLABORATOR";
}

export type TeamUserFormMode = "create" | "edit";

export type TeamUserFormInput = {
  mode: TeamUserFormMode;
  fullName: string;
  email: string;
  password: string;
  sendInvite: boolean;
  role: string;
  commissionPercentage: string;
  commissionBase: CommissionBase;
  employmentType: EmploymentType;
  canManageAiInbox: boolean;
  canEarnProductCommission: boolean;
};

export type NormalizedTeamUserForm = {
  full_name: string;
  email: string;
  password?: string;
  role: TeamUserRole;
  commission_percentage: string | null;
  commission_base: CommissionBase;
  employment_type: EmploymentType;
  can_manage_ai_inbox: boolean;
  can_earn_product_commission: boolean;
};

export type TeamUserFormValidation =
  | { ok: true; value: NormalizedTeamUserForm }
  | { ok: false; errorKey: string };

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export function validateTeamUserForm(
  input: TeamUserFormInput,
): TeamUserFormValidation {
  const fullName = input.fullName.trim();
  if (fullName.length < 2) {
    return { ok: false, errorKey: "team.validationName" };
  }
  const email = input.email.trim();
  if (input.mode === "create" && !EMAIL_PATTERN.test(email)) {
    return { ok: false, errorKey: "team.validationEmail" };
  }
  if (input.role !== "ADMIN" && input.role !== "COLLABORATOR") {
    return { ok: false, errorKey: "team.validationRole" };
  }
  const role: TeamUserRole = input.role;
  if (input.mode === "create" && !input.sendInvite && input.password.length < 8) {
    return { ok: false, errorKey: "team.validationPassword" };
  }
  const percentage = parseCommissionPercentage(input.commissionPercentage);
  if (!percentage.ok) {
    return { ok: false, errorKey: "team.validationCommission" };
  }
  const employmentType: EmploymentType =
    input.employmentType === "PARTNER" || input.employmentType === "MEI"
      ? input.employmentType
      : "EMPLOYEE";
  return {
    ok: true,
    value: {
      full_name: fullName,
      email,
      ...(input.mode === "create" && !input.sendInvite
        ? { password: input.password }
        : {}),
      role,
      commission_percentage: percentage.value,
      commission_base: normalizeCommissionBase(input.commissionBase),
      employment_type: employmentType,
      can_manage_ai_inbox: role === "COLLABORATOR" && input.canManageAiInbox,
      can_earn_product_commission: Boolean(input.canEarnProductCommission),
    },
  };
}

export function teamEmploymentLabel(
  employmentType: EmploymentType | undefined,
  locale: Locale,
): string | null {
  if (!employmentType) return null;
  return managementText(locale, `team.employment.${employmentType}`);
}

export function teamCommissionSummary(
  user: Pick<
    UserSummary,
    "commission_percentage" | "commission_base" | "can_earn_product_commission"
  >,
  locale: Locale,
): string {
  const products = managementText(locale, "team.productsValue", {
    value: managementText(
      locale,
      user.can_earn_product_commission ? "team.yes" : "team.no",
    ),
  });
  if (!user.commission_percentage) {
    return `${managementText(locale, "team.noCommission")} (${products})`;
  }
  const base = managementText(
    locale,
    user.commission_base === "NET" ? "team.net" : "team.gross",
  );
  return `${user.commission_percentage}% · ${base} · ${products}`;
}

export type RuleItem = {
  id: string;
  name: string;
  price: string;
  cost: string;
  commissionPercentage: string | null;
  commissionBase: CommissionBase;
};

export function buildRuleItems(
  services: Service[],
  products: InventoryItem[],
  targetType: CommissionTargetType,
): RuleItem[] {
  if (targetType === "SERVICE") {
    return services.map((service) => ({
      id: service.id,
      name: service.name,
      price: service.price,
      cost: service.cost,
      commissionPercentage: service.commission_percentage,
      commissionBase: normalizeCommissionBase(service.commission_base),
    }));
  }
  return products.map((product) => ({
    id: product.id,
    name: product.name,
    price: product.sale_price,
    cost: product.unit_cost,
    commissionPercentage: product.commission_percentage,
    commissionBase: normalizeCommissionBase(product.commission_base),
  }));
}

export function ruleBaseShortLabel(
  base: string | null | undefined,
  locale: Locale,
): string {
  return managementText(
    locale,
    base === "NET" ? "commissions.netShort" : "commissions.gross",
  );
}

export function itemDefaultCommissionLabel(
  item: Pick<RuleItem, "commissionPercentage" | "commissionBase">,
  locale: Locale,
): string {
  if (!item.commissionPercentage) return "—";
  return `${item.commissionPercentage}% · ${ruleBaseShortLabel(
    item.commissionBase,
    locale,
  )}`;
}

export function userDefaultCommissionLabel(
  user: Pick<
    UserSummary,
    "commission_percentage" | "commission_base" | "can_earn_product_commission"
  >,
  locale: Locale,
): string {
  const products = managementText(locale, "commissions.productsValue", {
    value: managementText(
      locale,
      user.can_earn_product_commission ? "commissions.yes" : "commissions.no",
    ),
  });
  if (!user.commission_percentage) {
    return `${managementText(locale, "commissions.noDefault")} (${products})`;
  }
  return `${user.commission_percentage}% · ${ruleBaseShortLabel(
    user.commission_base,
    locale,
  )} · ${products}`;
}

export function targetIdForRule(
  rule: Pick<CommissionRule, "service_id" | "inventory_item_id">,
): string | null {
  return rule.service_id ?? rule.inventory_item_id;
}

export type OverrideState = {
  percentage: string;
  base: CommissionBase;
  ruleId: string | null;
};

export function buildOverrideStates(
  itemIds: string[],
  rules: CommissionRule[],
): Record<string, OverrideState> {
  const byTarget = new Map<string, CommissionRule>();
  for (const rule of rules) {
    const targetId = targetIdForRule(rule);
    if (targetId && !byTarget.has(targetId)) {
      byTarget.set(targetId, rule);
    }
  }
  const next: Record<string, OverrideState> = {};
  for (const itemId of itemIds) {
    const rule = byTarget.get(itemId);
    next[itemId] = {
      percentage: rule?.percentage ?? "",
      base: normalizeCommissionBase(rule?.base),
      ruleId: rule?.id ?? null,
    };
  }
  return next;
}

export type PlannedCommissionRuleChange =
  | { kind: "upsert"; input: CommissionRuleInput }
  | { kind: "delete"; ruleId: string };

export type CommissionRulePlan =
  | { ok: true; operations: PlannedCommissionRuleChange[] }
  | { ok: false; reason: "missing_user" }
  | { ok: false; reason: "invalid_percentage"; itemId: string };

export function planCommissionRuleChanges(
  items: { id: string }[],
  overrides: Record<string, OverrideState>,
  userId: string,
  targetType: CommissionTargetType,
): CommissionRulePlan {
  if (!userId) return { ok: false, reason: "missing_user" };
  const operations: PlannedCommissionRuleChange[] = [];
  for (const item of items) {
    const state = overrides[item.id];
    if (!state) continue;
    const percentage = state.percentage.trim();
    if (!percentage) {
      if (state.ruleId) {
        operations.push({ kind: "delete", ruleId: state.ruleId });
      }
      continue;
    }
    const parsed = parseCommissionPercentage(percentage, { required: true });
    if (!parsed.ok || parsed.value === null) {
      return { ok: false, reason: "invalid_percentage", itemId: item.id };
    }
    operations.push({
      kind: "upsert",
      input: {
        target_type: targetType,
        service_id: targetType === "SERVICE" ? item.id : null,
        inventory_item_id: targetType === "PRODUCT" ? item.id : null,
        user_id: userId,
        percentage: parsed.value,
        base: normalizeCommissionBase(state.base),
        is_active: true,
      },
    });
  }
  return { ok: true, operations };
}

export function selectDefaultUserId(
  users: Pick<UserSummary, "id" | "role">[],
): string {
  return (
    users.find((user) => user.role === "COLLABORATOR")?.id ??
    users[0]?.id ??
    ""
  );
}

export function buildTenantCommissionUpdate(
  rawPercentage: string,
  base: CommissionBase,
): { ok: true; input: TenantCommissionDefaultInput } | { ok: false } {
  const parsed = parseCommissionPercentage(rawPercentage);
  if (!parsed.ok) return { ok: false };
  return {
    ok: true,
    input: {
      default_commission_percentage: parsed.value,
      default_commission_base: normalizeCommissionBase(base),
    },
  };
}

export function primaryCommissionItem(
  summary: CommissionSummary | null | undefined,
): CommissionItem | null {
  return summary?.items[0] ?? null;
}

export function myCommissionBaseLabel(
  base: string | null | undefined,
  locale: Locale,
): string {
  return managementText(
    locale,
    base === "NET" ? "myCommission.base.NET" : "myCommission.base.GROSS",
  );
}

export function myCommissionBaseLine(
  rule: Pick<Commission, "commission_base">,
  locale: Locale,
): string {
  return managementText(locale, "myCommission.baseLine", {
    base: myCommissionBaseLabel(rule.commission_base, locale),
  });
}

export function myCommissionProductsLine(
  rule: Pick<Commission, "can_earn_product_commission">,
  locale: Locale,
): string {
  return managementText(locale, "myCommission.productsLine", {
    value: managementText(
      locale,
      rule.can_earn_product_commission
        ? "myCommission.yes"
        : "myCommission.no",
    ),
  });
}

export function myCommissionItemCounts(
  item: Pick<CommissionItem, "completed_appointments" | "completed_sales">,
  locale: Locale,
): string {
  return managementText(locale, "myCommission.itemCounts", {
    appointments: item.completed_appointments,
    sales: item.completed_sales ?? 0,
  });
}

export function myCommissionEmploymentTag(
  employmentType: EmploymentType | undefined,
  locale: Locale,
): string | null {
  if (!employmentType) return null;
  if (employmentType === "EMPLOYEE") {
    return managementText(locale, "myCommission.payrollTag");
  }
  return managementText(locale, "myCommission.payoutTag");
}
