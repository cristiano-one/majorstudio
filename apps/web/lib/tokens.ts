import { clearSessionCache } from "./session-cache";

export type TokenPair = {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
};

const ACCESS_TOKEN_KEY = "major.access_token";
const REFRESH_TOKEN_KEY = "major.refresh_token";
const SESSION_GENERATION_KEY = "major.session_generation";

function createSessionGeneration(): string {
  const random =
    typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
      ? crypto.randomUUID()
      : `${Math.random().toString(36).slice(2)}${Math.random()
          .toString(36)
          .slice(2)}`;
  return `${Date.now()}-${random}`;
}

if (typeof window !== "undefined" && typeof window.addEventListener === "function") {
  // Outra aba pode trocar usuário/tenant no localStorage; limpa o cache local
  // para nunca reaproveitar dados da sessão anterior.
  window.addEventListener("storage", (event) => {
    if (
      event.key === null ||
      event.key === ACCESS_TOKEN_KEY ||
      event.key === REFRESH_TOKEN_KEY ||
      event.key === SESSION_GENERATION_KEY
    ) {
      clearSessionCache();
    }
  });
}

export function getSessionGeneration(): string {
  return window.localStorage.getItem(SESSION_GENERATION_KEY) ?? "";
}

function bumpSessionGeneration(): string {
  const next = createSessionGeneration();
  window.localStorage.setItem(SESSION_GENERATION_KEY, next);
  return next;
}

export function saveTokens(pair: TokenPair): void {
  window.localStorage.setItem(ACCESS_TOKEN_KEY, pair.access_token);
  window.localStorage.setItem(REFRESH_TOKEN_KEY, pair.refresh_token);
  clearSessionCache();
}

/**
 * Persiste os tokens apenas se a geração da sessão não mudou desde o início
 * da operação (ex.: logout em outra aba durante um refresh em andamento).
 */
export function saveTokensIfGeneration(
  pair: TokenPair,
  expectedGeneration: string,
): boolean {
  if (getSessionGeneration() !== expectedGeneration) return false;
  saveTokens(pair);
  if (getSessionGeneration() !== expectedGeneration) {
    // Logout concorrente em outra aba entre a checagem e a escrita.
    clearTokens();
    return false;
  }
  return true;
}

export function getAccessToken(): string | null {
  return window.localStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getRefreshToken(): string | null {
  return window.localStorage.getItem(REFRESH_TOKEN_KEY);
}

export function clearTokens(): void {
  // Registra um novo epoch antes de remover os tokens: qualquer refresh em
  // andamento em outra aba não pode re-persistir um par antigo depois disso.
  bumpSessionGeneration();
  window.localStorage.removeItem(ACCESS_TOKEN_KEY);
  window.localStorage.removeItem(REFRESH_TOKEN_KEY);
  clearSessionCache();
}

export function decodeJwtPayload(token: string): Record<string, unknown> | null {
  const parts = token.split(".");
  if (parts.length !== 3) return null;

  try {
    const normalized = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
    return JSON.parse(window.atob(padded)) as Record<string, unknown>;
  } catch {
    return null;
  }
}

export function isTokenExpired(token: string, skewSeconds = 5): boolean {
  const payload = decodeJwtPayload(token);
  const exp = payload?.exp;

  if (typeof exp !== "number") return true;
  return Date.now() / 1000 + skewSeconds >= exp;
}
