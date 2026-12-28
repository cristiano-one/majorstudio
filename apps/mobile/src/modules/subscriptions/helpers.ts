import type { Me } from "../../api";
import { getActiveLocale, interpolate, type Locale } from "../../i18n";
import { normalizeMoneyInput } from "../../money";
import { hasCapability } from "../../profiles";
import { lightColors, type ThemeColors } from "../../theme";
import type {
  BillingCycle,
  ClientSubscription,
  CreateSubscriptionPlanInput,
  SubscriptionPlanItem,
  SubscriptionQuota,
  SubscriptionStatus,
  UpdateSubscriptionPlanInput,
} from "./api";
import { subscriptionsText } from "./i18n";

export type SubscriptionAccessUser = Pick<
  Me,
  "role" | "business_profile" | "capabilities"
>;

export function canAccessSubscriptions(
  me: SubscriptionAccessUser | null | undefined,
): boolean {
  if (!me) return false;
  if (me.role !== "OWNER" && me.role !== "ADMIN") return false;
  return hasCapability(me, "subscriptions");
}

export const SUBSCRIPTION_STATUSES: SubscriptionStatus[] = [
  "ACTIVE",
  "PENDING_PAYMENT",
  "CANCELLED",
  "EXPIRED",
];

export const WEEKDAY_VALUES = [0, 1, 2, 3, 4, 5, 6] as const;

const WEEKDAY_FALLBACK = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"];

export function subscriptionStatusLabel(
  status: string,
  locale: Locale = getActiveLocale(),
): string {
  switch (status) {
    case "ACTIVE":
      return subscriptionsText(locale, "statusActive", "Ativa");
    case "PENDING_PAYMENT":
      return subscriptionsText(
        locale,
        "statusPendingPayment",
        "Aguardando pagamento",
      );
    case "CANCELLED":
      return subscriptionsText(locale, "statusCancelled", "Cancelada");
    case "EXPIRED":
      return subscriptionsText(locale, "statusExpired", "Expirada");
    default:
      return status;
  }
}

export function subscriptionStatusTone(
  status: string,
  palette: ThemeColors = lightColors,
): { background: string; color: string } {
  if (status === "ACTIVE") {
    return { background: palette.successSoft, color: palette.success };
  }
  if (status === "PENDING_PAYMENT") {
    return { background: palette.warningSoft, color: palette.warning };
  }
  if (status === "CANCELLED" || status === "EXPIRED") {
    return { background: palette.neutralSoft, color: palette.muted };
  }
  return { background: palette.primarySoft, color: palette.primaryText };
}

export function billingCycleLabel(
  cycle: BillingCycle,
  locale: Locale = getActiveLocale(),
): string {
  return cycle === "QUARTERLY"
    ? subscriptionsText(locale, "billingQuarterly", "Trimestral")
    : subscriptionsText(locale, "billingMonthly", "Mensal");
}

export function billingCycleSuffix(
  cycle: BillingCycle,
  locale: Locale = getActiveLocale(),
): string {
  return cycle === "QUARTERLY"
    ? subscriptionsText(
        locale,
        "billingQuarterlySuffix",
        "por trimestre",
      )
    : subscriptionsText(locale, "billingMonthlySuffix", "por mês");
}

export function normalizeAllowedWeekdays(
  days: readonly number[] | null | undefined,
): number[] | null {
  if (!days || days.length === 0) return null;
  const valid = new Set<number>();
  for (const day of days) {
    if (Number.isInteger(day) && day >= 0 && day <= 6) valid.add(day);
  }
  if (valid.size === 0) return null;
  return Array.from(valid).sort((left, right) => left - right);
}

export function weekdayLabel(
  day: number,
  locale: Locale = getActiveLocale(),
): string {
  if (!Number.isInteger(day) || day < 0 || day > 6) return String(day);
  return subscriptionsText(
    locale,
    `weekday.${day}`,
    WEEKDAY_FALLBACK[day],
  );
}

export function formatAllowedWeekdays(
  days: readonly number[] | null | undefined,
  locale: Locale = getActiveLocale(),
): string {
  const normalized = normalizeAllowedWeekdays(days);
  if (!normalized) {
    return subscriptionsText(locale, "weekdayAll", "Todos os dias");
  }
  return normalized
    .map((day) => weekdayLabel(day, locale))
    .join(", ");
}

export function formatQuotaUsage(
  quota: Pick<SubscriptionQuota, "service_name" | "used" | "uses_per_cycle">,
): string {
  return `${quota.service_name}: ${quota.used}/${quota.uses_per_cycle}`;
}

export function formatPlanItemLabel(
  item: Pick<
    SubscriptionPlanItem,
    | "service_id"
    | "uses_per_cycle"
    | "min_interval_days"
    | "allowed_weekdays"
  >,
  serviceName: string,
  locale: Locale = getActiveLocale(),
): string {
  const base = interpolate(
    subscriptionsText(locale, "planItemBase", "{service}: {count}x"),
    {
      service: serviceName,
      count: item.uses_per_cycle,
    },
  );
  const extras: string[] = [];
  if (item.min_interval_days !== null && item.min_interval_days > 0) {
    extras.push(
      interpolate(
        subscriptionsText(
          locale,
          "planItemInterval",
          "intervalo mín. {days}d",
        ),
        { days: item.min_interval_days },
      ),
    );
  }
  if (item.allowed_weekdays && item.allowed_weekdays.length > 0) {
    extras.push(formatAllowedWeekdays(item.allowed_weekdays, locale));
  }
  return extras.length > 0 ? `${base} · ${extras.join(" · ")}` : base;
}

export function activeSubscriptionPlans<T extends { is_active: boolean }>(
  plans: T[],
): T[] {
  return plans.filter((plan) => plan.is_active);
}

export function canCancelSubscription(
  subscription: Pick<ClientSubscription, "status">,
): boolean {
  return (
    subscription.status === "ACTIVE" ||
    subscription.status === "PENDING_PAYMENT"
  );
}

export function canDeleteSubscription(
  subscription: Pick<ClientSubscription, "status">,
): boolean {
  return (
    subscription.status === "CANCELLED" ||
    subscription.status === "EXPIRED"
  );
}

export type SubscriptionPlanItemDraft = {
  service_id: string;
  uses_per_cycle: string;
  min_interval_days: string;
  allowed_weekdays: number[];
};

export type SubscriptionPlanDraft = {
  name: string;
  description: string;
  price: string;
  billing_cycle: BillingCycle;
  items: SubscriptionPlanItemDraft[];
};

export type SubscriptionPlanUpdateDraft = {
  name: string;
  description: string;
  price: string;
  billing_cycle: BillingCycle;
};

export type ValidationResult<T> =
  | { ok: true; value: T }
  | { ok: false; message: string };

export function emptyPlanItemDraft(
  serviceId = "",
): SubscriptionPlanItemDraft {
  return {
    service_id: serviceId,
    uses_per_cycle: "1",
    min_interval_days: "",
    allowed_weekdays: [],
  };
}

function validatePlanBasics(
  draft: SubscriptionPlanUpdateDraft,
  locale: Locale,
): ValidationResult<{
  name: string;
  description: string | null;
  price: string;
  billing_cycle: BillingCycle;
}> {
  const name = draft.name.trim();
  if (name.length < 2 || name.length > 255) {
    return {
      ok: false,
      message: subscriptionsText(
        locale,
        "planErrorName",
        "Informe um nome com pelo menos 2 caracteres.",
      ),
    };
  }
  const description = draft.description.trim();
  if (description.length > 2000) {
    return {
      ok: false,
      message: subscriptionsText(
        locale,
        "planErrorDescription",
        "A descrição deve ter no máximo 2000 caracteres.",
      ),
    };
  }
  // Exige um número no input para não aceitar texto inválido como zero.
  const price = /\d/.test(draft.price)
    ? normalizeMoneyInput(draft.price, { allowZero: true })
    : null;
  if (!price) {
    return {
      ok: false,
      message: subscriptionsText(
        locale,
        "planErrorPrice",
        "Informe um preço válido (ex.: 149,90).",
      ),
    };
  }
  return {
    ok: true,
    value: {
      name,
      description: description || null,
      price,
      billing_cycle: draft.billing_cycle,
    },
  };
}

export function validatePlanUpdateDraft(
  draft: SubscriptionPlanUpdateDraft,
  locale: Locale = getActiveLocale(),
): ValidationResult<UpdateSubscriptionPlanInput> {
  const basics = validatePlanBasics(draft, locale);
  if (!basics.ok) return basics;
  return {
    ok: true,
    value: {
      name: basics.value.name,
      description: basics.value.description,
      price: basics.value.price,
      billing_cycle: basics.value.billing_cycle,
    },
  };
}

export function validatePlanDraft(
  draft: SubscriptionPlanDraft,
  locale: Locale = getActiveLocale(),
): ValidationResult<CreateSubscriptionPlanInput> {
  const basics = validatePlanBasics(draft, locale);
  if (!basics.ok) return basics;
  if (draft.items.length === 0) {
    return {
      ok: false,
      message: subscriptionsText(
        locale,
        "planErrorItems",
        "Adicione pelo menos um serviço ao plano.",
      ),
    };
  }

  const seenServices = new Set<string>();
  const items: CreateSubscriptionPlanInput["items"] = [];
  for (const item of draft.items) {
    const serviceId = item.service_id.trim();
    if (!serviceId) {
      return {
        ok: false,
        message: subscriptionsText(
          locale,
          "planErrorService",
          "Selecione um serviço em todos os itens.",
        ),
      };
    }
    if (seenServices.has(serviceId)) {
      return {
        ok: false,
        message: subscriptionsText(
          locale,
          "planErrorDuplicate",
          "Cada serviço pode aparecer apenas uma vez no plano.",
        ),
      };
    }
    seenServices.add(serviceId);

    const usesRaw = item.uses_per_cycle.trim();
    if (!/^\d+$/.test(usesRaw)) {
      return {
        ok: false,
        message: subscriptionsText(
          locale,
          "planErrorUses",
          "Informe usos por ciclo entre 1 e 100.",
        ),
      };
    }
    const uses = Number(usesRaw);
    if (!Number.isInteger(uses) || uses < 1 || uses > 100) {
      return {
        ok: false,
        message: subscriptionsText(
          locale,
          "planErrorUses",
          "Informe usos por ciclo entre 1 e 100.",
        ),
      };
    }

    const intervalRaw = item.min_interval_days.trim();
    let minInterval: number | null = null;
    if (intervalRaw !== "") {
      if (!/^\d+$/.test(intervalRaw)) {
        return {
          ok: false,
          message: subscriptionsText(
            locale,
            "planErrorInterval",
            "Informe um intervalo entre 0 e 365 dias.",
          ),
        };
      }
      const parsed = Number(intervalRaw);
      if (!Number.isInteger(parsed) || parsed < 0 || parsed > 365) {
        return {
          ok: false,
          message: subscriptionsText(
            locale,
            "planErrorInterval",
            "Informe um intervalo entre 0 e 365 dias.",
          ),
        };
      }
      minInterval = parsed;
    }

    items.push({
      service_id: serviceId,
      uses_per_cycle: uses,
      min_interval_days: minInterval,
      allowed_weekdays: normalizeAllowedWeekdays(item.allowed_weekdays),
    });
  }

  return {
    ok: true,
    value: {
      name: basics.value.name,
      description: basics.value.description ?? undefined,
      price: basics.value.price,
      billing_cycle: basics.value.billing_cycle,
      items,
    },
  };
}
