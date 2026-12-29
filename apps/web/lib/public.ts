export function parseMagicToken(search: string): string | null {
  const token = new URLSearchParams(search).get("t")?.trim();
  return token ? token : null;
}

export function formatPrice(value: string | null): string | null {
  if (value === null) return null;
  const [integer, fraction = ""] = value.split(".");
  const cents = fraction.padEnd(2, "0").slice(0, 2);
  const grouped = integer.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return `R$ ${grouped},${cents}`;
}

export function billingCycleLabel(cycle: "MONTHLY" | "QUARTERLY"): string {
  return cycle === "MONTHLY" ? "por mês" : "por trimestre";
}

export const CLINIC_SLUG_PATTERN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
export const CLINIC_SLUG_MIN_LENGTH = 3;
export const CLINIC_SLUG_MAX_LENGTH = 100;
export const CLINIC_SLUG_FALLBACK = "major-studio";

/**
 * Normaliza o slug da clínica para o formato aceito pela API
 * (`^[a-z0-9]+(?:-[a-z0-9]+)*$`, 3 a 100 caracteres).
 */
export function normalizeClinicSlug(
  input: string | null | undefined,
): string | null {
  if (!input) return null;
  const normalized = input.trim().toLowerCase();
  if (
    normalized.length < CLINIC_SLUG_MIN_LENGTH ||
    normalized.length > CLINIC_SLUG_MAX_LENGTH
  ) {
    return null;
  }
  return CLINIC_SLUG_PATTERN.test(normalized) ? normalized : null;
}

export function isValidClinicSlug(
  input: string | null | undefined,
): boolean {
  return normalizeClinicSlug(input) !== null;
}

export function safeClinicSlug(
  input: string | null | undefined,
): string {
  return normalizeClinicSlug(input) ?? CLINIC_SLUG_FALLBACK;
}

/**
 * Codifica o slug para uso seguro em um segmento de URL. Slugs válidos são
 * normalizados; valores inválidos ainda são codificados (nunca interpolados
 * crus) para evitar path traversal.
 */
export function encodeClinicSlug(slug: string): string {
  const normalized = normalizeClinicSlug(slug) ?? slug.trim().toLowerCase();
  return encodeURIComponent(normalized);
}

export function clinicHomePath(slug: string): string {
  return `/cliente/${encodeClinicSlug(slug)}`;
}

export function clinicBookingPath(slug: string): string {
  return `${clinicHomePath(slug)}/agendar`;
}

export function clinicChatPath(slug: string): string {
  return `${clinicHomePath(slug)}/chat`;
}

export function clinicBookingConfirmationPath(
  slug: string,
  bookingToken: string,
): string {
  return `${clinicHomePath(slug)}/agendamento/${encodeURIComponent(bookingToken.trim())}`;
}

export function clinicManifestPath(slug: string): string {
  return `${clinicHomePath(slug)}/manifest`;
}

export function buildMagicPublicPath(slug: string, token: string): string {
  return `/public/${encodeClinicSlug(slug)}?t=${encodeURIComponent(token.trim())}`;
}

export function chatSessionStorageKey(slug: string): string {
  const normalized = normalizeClinicSlug(slug) ?? slug.trim().toLowerCase();
  return `major.public.chat.session.${normalized}`;
}

const PUBLIC_STATUS_KEYS: Record<string, string> = {
  SCHEDULED: "public.status.SCHEDULED",
  PENDING_DEPOSIT: "public.status.PENDING_DEPOSIT",
  CONFIRMED: "public.status.CONFIRMED",
  CANCELLED: "public.status.CANCELLED",
  EXPIRED: "public.status.EXPIRED",
  COMPLETED: "public.status.COMPLETED",
  NO_SHOW: "public.status.NO_SHOW",
};

export function publicStatusKey(status: string): string | null {
  return PUBLIC_STATUS_KEYS[status] ?? null;
}
