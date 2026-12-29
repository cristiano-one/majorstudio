import { shiftDate } from "./agenda";
import { moneyToCents, parseIsoDateInput } from "./system-billing";
import type {
  SystemBillingDashboardFilters,
  SystemBillingExportFormat,
  SystemBillingStatusFilter,
} from "./system-api";

export type BillingPeriodPreset =
  | "current_month"
  | "last_30_days"
  | "last_3_months"
  | "this_year"
  | "last_12_months";

export const BILLING_PERIOD_PRESETS: readonly BillingPeriodPreset[] = [
  "current_month",
  "last_30_days",
  "last_3_months",
  "this_year",
  "last_12_months",
];

export const DEFAULT_BILLING_PERIOD_PRESET: BillingPeriodPreset =
  "last_12_months";

export const SYSTEM_BILLING_STATUS_FILTERS: readonly SystemBillingStatusFilter[] =
  ["ALL", "ACTIVE", "PAST_DUE", "BLOCKED", "CANCELED", "UNCONFIGURED"];

/** Soma meses a uma data ISO pura (YYYY-MM-DD), ajustando o dia ao mês alvo. */
export function addMonthsIso(
  isoDate: string,
  deltaMonths: number,
): string | null {
  const parsed = parseIsoDateInput(isoDate);
  if (parsed === null || !Number.isInteger(deltaMonths)) return null;
  const [year, month, day] = parsed.split("-").map(Number);
  const targetMonthIndex = month - 1 + deltaMonths;
  const targetYear = year + Math.floor(targetMonthIndex / 12);
  const targetMonth = ((targetMonthIndex % 12) + 12) % 12;
  const daysInTargetMonth = new Date(
    Date.UTC(targetYear, targetMonth + 1, 0),
  ).getUTCDate();
  const safeDay = Math.min(day, daysInTargetMonth);
  const mm = String(targetMonth + 1).padStart(2, "0");
  const dd = String(safeDay).padStart(2, "0");
  return `${String(targetYear).padStart(4, "0")}-${mm}-${dd}`;
}

/** Período `from`/`to` (YYYY-MM-DD, inclusivo) para um preset de datas. */
export function periodForPreset(
  preset: BillingPeriodPreset,
  today: string,
): { from: string; to: string } {
  const parsedToday = parseIsoDateInput(today);
  if (parsedToday === null) return { from: today, to: today };

  switch (preset) {
    case "current_month":
      return { from: `${parsedToday.slice(0, 7)}-01`, to: parsedToday };
    case "last_30_days":
      return { from: shiftDate(parsedToday, -29), to: parsedToday };
    case "last_3_months":
      return {
        from:
          addMonthsIso(`${parsedToday.slice(0, 7)}-01`, -2) ?? parsedToday,
        to: parsedToday,
      };
    case "this_year":
      return { from: `${parsedToday.slice(0, 4)}-01-01`, to: parsedToday };
    case "last_12_months":
    default:
      return {
        from:
          addMonthsIso(`${parsedToday.slice(0, 7)}-01`, -11) ?? parsedToday,
        to: parsedToday,
      };
  }
}

/** Descobre qual preset corresponde ao período informado, se algum. */
export function detectPeriodPreset(
  from: string,
  to: string,
  today: string,
): BillingPeriodPreset | null {
  if (!from || !to) return null;
  for (const preset of BILLING_PERIOD_PRESETS) {
    const period = periodForPreset(preset, today);
    if (period.from === from && period.to === to) return preset;
  }
  return null;
}

const MONTH_LABELS: Record<"pt-BR" | "en-US" | "es-ES", readonly string[]> = {
  "pt-BR": [
    "jan",
    "fev",
    "mar",
    "abr",
    "mai",
    "jun",
    "jul",
    "ago",
    "set",
    "out",
    "nov",
    "dez",
  ],
  "en-US": [
    "jan",
    "feb",
    "mar",
    "apr",
    "may",
    "jun",
    "jul",
    "aug",
    "sep",
    "oct",
    "nov",
    "dec",
  ],
  "es-ES": [
    "ene",
    "feb",
    "mar",
    "abr",
    "may",
    "jun",
    "jul",
    "ago",
    "sep",
    "oct",
    "nov",
    "dic",
  ],
};

/** Formata "YYYY-MM" como "dez/25" no idioma informado. */
export function formatMonthKey(
  monthKey: string,
  locale: string = "pt-BR",
): string {
  const match = /^(\d{4})-(\d{2})$/.exec(monthKey.trim());
  if (!match) return monthKey;
  const monthIndex = Number(match[2]) - 1;
  if (monthIndex < 0 || monthIndex > 11) return monthKey;
  const labels =
    locale === "en-US"
      ? MONTH_LABELS["en-US"]
      : locale === "es-ES"
        ? MONTH_LABELS["es-ES"]
        : MONTH_LABELS["pt-BR"];
  return `${labels[monthIndex]}/${match[1].slice(-2)}`;
}

/** Monta a query string da dashboard/exportação omitindo filtros vazios. */
export function buildSystemBillingQuery(
  filters: SystemBillingDashboardFilters,
  format?: SystemBillingExportFormat,
): string {
  const params = new URLSearchParams();
  const from = filters.from?.trim();
  if (from) params.set("from", from);
  const to = filters.to?.trim();
  if (to) params.set("to", to);
  const status = filters.status?.trim();
  if (status) params.set("status", status);
  const q = filters.q?.trim();
  if (q) params.set("q", q);
  const contractEndsBefore = filters.contract_ends_before?.trim();
  if (contractEndsBefore) {
    params.set("contract_ends_before", contractEndsBefore);
  }
  if (format) params.set("format", format);
  return params.toString();
}

/** Nome de arquivo de fallback quando o header Content-Disposition falta. */
export function billingExportFallbackFilename(
  format: SystemBillingExportFormat,
  filters: SystemBillingDashboardFilters,
): string {
  const from = filters.from?.trim() || "inicio";
  const to = filters.to?.trim() || "hoje";
  return `major-clinicas-${from}-${to}.${format}`;
}

/** Extrai e sanitiza o nome do arquivo do header Content-Disposition. */
export function parseBillingExportFilename(
  contentDisposition: string | null | undefined,
  fallback: string,
): string {
  if (!contentDisposition) return fallback;
  let candidate: string | null = null;
  const utf8Match =
    /filename\*\s*=\s*(?:UTF-8''|utf-8'')([^;]+)/i.exec(contentDisposition);
  if (utf8Match) {
    try {
      candidate = decodeURIComponent(utf8Match[1].trim().replace(/^"|"$/g, ""));
    } catch {
      candidate = null;
    }
  }
  if (!candidate) {
    const plainMatch =
      /filename\s*=\s*(?:"([^"]+)"|([^;]+))/i.exec(contentDisposition);
    candidate = plainMatch
      ? (plainMatch[1] ?? plainMatch[2] ?? "").trim() || null
      : null;
  }
  if (!candidate) return fallback;
  const safe = candidate
    .replace(/[\\/]/g, "_")
    .replace(/[\u0000-\u001f\u007f]/g, "")
    .trim();
  return safe || fallback;
}

/** Maior valor monetário (em centavos inteiros) de uma lista de strings. */
export function chartMaxCents(values: readonly string[]): number {
  let max = 0;
  for (const value of values) {
    const cents = moneyToCents(value);
    if (cents > max) max = cents;
  }
  return max;
}

/** Percentual inteiro (0..100) de um valor em relação ao máximo em centavos. */
export function barPercent(value: string, maxCents: number): number {
  if (!Number.isFinite(maxCents) || maxCents <= 0) return 0;
  const cents = moneyToCents(value);
  if (cents <= 0) return 0;
  if (cents >= maxCents) return 100;
  return Math.round((cents * 100) / maxCents);
}

/** Percentual de uma parte inteira em relação ao total inteiro (0..100). */
export function percentOfTotal(part: number, total: number): number {
  if (
    !Number.isFinite(part) ||
    !Number.isFinite(total) ||
    total <= 0 ||
    part <= 0
  ) {
    return 0;
  }
  if (part >= total) return 100;
  return Math.round((part * 10000) / total) / 100;
}

/** Percentual de um valor monetário (string) em relação ao total em centavos. */
export function amountPercentOfTotal(value: string, totalCents: number): number {
  return percentOfTotal(moneyToCents(value), totalCents);
}

/** Soma valores monetários serializados como string, em centavos inteiros. */
export function sumMoneyCents(values: readonly string[]): number {
  return values.reduce((total, value) => total + moneyToCents(value), 0);
}

export function billingStatusFilterLabelKey(
  filter: SystemBillingStatusFilter,
): string {
  return `system.dashboard.filter.status.${filter}`;
}
