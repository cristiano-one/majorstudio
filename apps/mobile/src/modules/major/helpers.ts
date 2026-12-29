import type { Me } from "../../api";
import { friendlyApiError, getErrorStatus } from "../../errors";
import type { Locale } from "../../i18n";
import { translateMajorAdmin, type MajorAdminMessageKey } from "./i18n";
import type {
  BirthdayCredit,
  MajorConversationStatus,
  WhatsAppSimulationResult,
} from "./types";

const PHONE_MIN_LENGTH = 10;
const PHONE_MAX_LENGTH = 20;
const SIMULATION_TEXT_MAX_LENGTH = 2000;

const INTENT_KEYS: Record<string, MajorAdminMessageKey> = {
  booking: "majorAdmin.intent.booking",
  my_appointments: "majorAdmin.intent.my_appointments",
  prices: "majorAdmin.intent.prices",
  human: "majorAdmin.intent.human",
  takeover: "majorAdmin.intent.takeover",
  greeting: "majorAdmin.intent.greeting",
  guardrail: "majorAdmin.intent.guardrail",
  fallback: "majorAdmin.intent.fallback",
  approval: "majorAdmin.intent.approval",
  policy: "majorAdmin.intent.policy",
  location: "majorAdmin.intent.location",
};

const STATUS_KEYS: Record<MajorConversationStatus, MajorAdminMessageKey> = {
  OPEN: "majorAdmin.status.OPEN",
  HUMAN: "majorAdmin.status.HUMAN",
  CLOSED: "majorAdmin.status.CLOSED",
};

export function canAccessMajorAdmin(
  me: Pick<Me, "role"> | null | undefined,
): boolean {
  return me?.role === "OWNER" || me?.role === "ADMIN";
}

export type SimulationValidationResult =
  | { valid: true; phone: string; text: string }
  | {
      valid: false;
      field: "phone" | "message";
      messageKey: MajorAdminMessageKey;
    };

export function validateWhatsAppSimulation(input: {
  phone: string;
  text: string;
}): SimulationValidationResult {
  const phone = input.phone.trim();
  const text = input.text.trim();
  if (!phone) {
    return {
      valid: false,
      field: "phone",
      messageKey: "majorAdmin.validation.phoneRequired",
    };
  }
  if (phone.length < PHONE_MIN_LENGTH || phone.length > PHONE_MAX_LENGTH) {
    return {
      valid: false,
      field: "phone",
      messageKey: "majorAdmin.validation.phoneLength",
    };
  }
  if (!text) {
    return {
      valid: false,
      field: "message",
      messageKey: "majorAdmin.validation.messageRequired",
    };
  }
  if (text.length > SIMULATION_TEXT_MAX_LENGTH) {
    return {
      valid: false,
      field: "message",
      messageKey: "majorAdmin.validation.messageTooLong",
    };
  }
  return { valid: true, phone, text };
}

export function birthdayCreditsYear(today: string): string {
  const match = /^(\d{4})-\d{2}-\d{2}$/.exec(today.trim());
  return match ? match[1] : String(new Date().getFullYear());
}

export function formatDateOnly(date: string, locale: Locale): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(date.trim());
  const parsed = new Date(
    match ? `${match[1]}-${match[2]}-${match[3]}T12:00:00Z` : date,
  );
  if (Number.isNaN(parsed.getTime())) return date;
  return new Intl.DateTimeFormat(locale, {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}

export function majorIntentLabel(intent: string, locale: Locale): string {
  const normalized = intent.trim();
  if (!normalized) {
    return translateMajorAdmin(locale, "majorAdmin.intent.fallback");
  }
  const key = INTENT_KEYS[normalized];
  return key ? translateMajorAdmin(locale, key) : normalized;
}

export function majorStatusLabel(
  status: WhatsAppSimulationResult["status"],
  locale: Locale,
): string {
  const key = STATUS_KEYS[status] ?? "majorAdmin.status.CLOSED";
  return translateMajorAdmin(locale, key);
}

export function mergeBirthdayCredits(
  incoming: BirthdayCredit[],
  current: BirthdayCredit[],
): BirthdayCredit[] {
  const seen = new Set(incoming.map((credit) => credit.id));
  return [...incoming, ...current.filter((credit) => !seen.has(credit.id))];
}

export function isMajorAdminForbidden(error: unknown): boolean {
  return getErrorStatus(error) === 403;
}

export function majorAdminErrorMessage(
  error: unknown,
  locale: Locale,
  fallbackKey: MajorAdminMessageKey,
): string {
  return friendlyApiError(
    error,
    translateMajorAdmin(locale, fallbackKey),
    {
      403: translateMajorAdmin(locale, "majorAdmin.restricted.message"),
    },
  );
}
