import { normalizeClinicSlug } from "./public";

export const SAVED_BOOKINGS_LIMIT = 5;
export const SAVED_BOOKING_EVENT = "major:booking-saved";
const TOKEN_MIN_LENGTH = 8;
const TOKEN_MAX_LENGTH = 512;

export type StorageLike = Pick<
  Storage,
  "getItem" | "setItem" | "removeItem"
>;

function normalizedSlug(slug: string): string {
  return normalizeClinicSlug(slug) ?? slug.trim().toLowerCase();
}

export function savedBookingsStorageKey(slug: string): string {
  return `major.public.bookings.${normalizedSlug(slug)}`;
}

function isValidToken(token: unknown): token is string {
  if (typeof token !== "string") return false;
  const trimmed = token.trim();
  return (
    trimmed.length >= TOKEN_MIN_LENGTH &&
    trimmed.length <= TOKEN_MAX_LENGTH &&
    !/\s/.test(trimmed)
  );
}

function sanitizeTokens(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  const tokens: string[] = [];
  for (const item of value) {
    if (!isValidToken(item)) continue;
    const token = item.trim();
    if (seen.has(token)) continue;
    seen.add(token);
    tokens.push(token);
    if (tokens.length >= SAVED_BOOKINGS_LIMIT) break;
  }
  return tokens;
}

export function readSavedBookingTokens(
  storage: StorageLike | null | undefined,
  slug: string,
): string[] {
  if (!storage) return [];
  try {
    const raw = storage.getItem(savedBookingsStorageKey(slug));
    if (!raw) return [];
    return sanitizeTokens(JSON.parse(raw));
  } catch {
    return [];
  }
}

function writeTokens(
  storage: StorageLike,
  slug: string,
  tokens: string[],
): void {
  const key = savedBookingsStorageKey(slug);
  try {
    if (tokens.length === 0) {
      storage.removeItem(key);
      return;
    }
    storage.setItem(key, JSON.stringify(tokens));
  } catch {
    // Sem armazenamento local: o fluxo continua funcionando normalmente.
  }
}

export function saveBookingToken(
  storage: StorageLike | null | undefined,
  slug: string,
  token: string,
): string[] {
  if (!storage) return [];
  const current = readSavedBookingTokens(storage, slug);
  if (!isValidToken(token)) return current;
  const cleaned = token.trim();
  const next = [
    cleaned,
    ...current.filter((item) => item !== cleaned),
  ].slice(0, SAVED_BOOKINGS_LIMIT);
  writeTokens(storage, slug, next);
  return readSavedBookingTokens(storage, slug);
}

export function removeSavedBookingToken(
  storage: StorageLike | null | undefined,
  slug: string,
  token: string,
): string[] {
  if (!storage) return [];
  const current = readSavedBookingTokens(storage, slug);
  const next = current.filter((item) => item !== token.trim());
  writeTokens(storage, slug, next);
  return readSavedBookingTokens(storage, slug);
}

export function clearSavedBookingTokens(
  storage: StorageLike | null | undefined,
  slug: string,
): void {
  if (!storage) return;
  try {
    storage.removeItem(savedBookingsStorageKey(slug));
  } catch {
    // Nada a limpar.
  }
}

/** Persiste o token no aparelho e avisa cards abertos na mesma aba. */
export function rememberBookingToken(slug: string, token: string): void {
  if (typeof window === "undefined") return;
  saveBookingToken(window.localStorage, slug, token);
  window.dispatchEvent(new Event(SAVED_BOOKING_EVENT));
}

export function forgetBookingToken(slug: string, token: string): void {
  if (typeof window === "undefined") return;
  removeSavedBookingToken(window.localStorage, slug, token);
  window.dispatchEvent(new Event(SAVED_BOOKING_EVENT));
}
