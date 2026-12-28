import type { Me } from "../../api";
import { friendlyApiError, getErrorStatus } from "../../errors";
import type { Locale } from "../../i18n";
import { translateSoraAdmin, type SoraAdminMessageKey } from "./i18n";
import type {
  BirthdayCredit,
  SoraConversationStatus,
  WhatsAppSimulationResult,
} from "./types";

const PHONE_MIN_LENGTH = 10;
const PHONE_MAX_LENGTH = 20;
const SIMULATION_TEXT_MAX_LENGTH = 2000;

const INTENT_KEYS: Record<string, SoraAdminMessageKey> = {
  booking: "soraAdmin.intent.booking",
  my_appointments: "soraAdmin.intent.my_appointments",
  prices: "soraAdmin.intent.prices",
  human: "soraAdmin.intent.human",
  takeover: "soraAdmin.intent.takeover",
  greeting: "soraAdmin.intent.greeting",
  guardrail: "soraAdmin.intent.guardrail",
  fallback: "soraAdmin.intent.fallback",
  approval: "soraAdmin.intent.approval",
  policy: "soraAdmin.intent.policy",
  location: "soraAdmin.intent.location",
};

const STATUS_KEYS: Record<SoraConversationStatus, SoraAdminMessageKey> = {
  OPEN: "soraAdmin.status.OPEN",
  HUMAN: "soraAdmin.status.HUMAN",
  CLOSED: "soraAdmin.status.CLOSED",
};

export function canAccessSoraAdmin(
  me: Pick<Me, "role"> | null | undefined,
): boolean {
  return me?.role === "OWNER" || me?.role === "ADMIN";
}

export type SimulationValidationResult =
  | { valid: true; phone: string; text: string }
  | {
      valid: false;
      field: "phone" | "message";
      messageKey: SoraAdminMessageKey;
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
      messageKey: "soraAdmin.validation.phoneRequired",
    };
  }
  if (phone.length < PHONE_MIN_LENGTH || phone.length > PHONE_MAX_LENGTH) {
    return {
      valid: false,
      field: "phone",
      messageKey: "soraAdmin.validation.phoneLength",
    };
  }
  if (!text) {
    return {
      valid: false,
      field: "message",
      messageKey: "soraAdmin.validation.messageRequired",
    };
  }
  if (text.length > SIMULATION_TEXT_MAX_LENGTH) {
    return {
      valid: false,
      field: "message",
      messageKey: "soraAdmin.validation.messageTooLong",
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

export function soraIntentLabel(intent: string, locale: Locale): string {
  const normalized = intent.trim();
  if (!normalized) {
    return translateSoraAdmin(locale, "soraAdmin.intent.fallback");
  }
  const key = INTENT_KEYS[normalized];
  return key ? translateSoraAdmin(locale, key) : normalized;
}

export function soraStatusLabel(
  status: WhatsAppSimulationResult["status"],
  locale: Locale,
): string {
  const key = STATUS_KEYS[status] ?? "soraAdmin.status.CLOSED";
  return translateSoraAdmin(locale, key);
}

export function mergeBirthdayCredits(
  incoming: BirthdayCredit[],
  current: BirthdayCredit[],
): BirthdayCredit[] {
  const seen = new Set(incoming.map((credit) => credit.id));
  return [...incoming, ...current.filter((credit) => !seen.has(credit.id))];
}

export function isSoraAdminForbidden(error: unknown): boolean {
  return getErrorStatus(error) === 403;
}

export function soraAdminErrorMessage(
  error: unknown,
  locale: Locale,
  fallbackKey: SoraAdminMessageKey,
): string {
  return friendlyApiError(
    error,
    translateSoraAdmin(locale, fallbackKey),
    {
      403: translateSoraAdmin(locale, "soraAdmin.restricted.message"),
    },
  );
}
