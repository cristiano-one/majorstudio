import { normalizeLocale, translate } from "./i18n";
import {
  CLINIC_SLUG_FALLBACK,
  normalizeClinicSlug,
} from "./public";
import { normalizeHexColor } from "./theme";

export const PWA_FALLBACK_NAME = "Major Studio";
export const PWA_DEFAULT_THEME_COLOR = "#4f46e5";
export const PWA_DEFAULT_BACKGROUND_COLOR = "#f8fafc";

export type ClinicManifestIcon = {
  src: string;
  sizes: string;
  type: string;
  purpose?: "any" | "maskable";
};

export type ClinicManifestShortcut = {
  name: string;
  short_name: string;
  url: string;
};

export type ClinicManifest = {
  id: string;
  name: string;
  short_name: string;
  start_url: string;
  scope: string;
  display: "standalone";
  theme_color: string;
  background_color: string;
  lang: string;
  icons: ClinicManifestIcon[];
  shortcuts: ClinicManifestShortcut[];
};

export type BuildClinicManifestInput = {
  slug: string;
  tenantName?: string | null;
  themeColor?: string | null;
  locale?: string | null;
};

export function buildClinicManifest(
  input: BuildClinicManifestInput,
): ClinicManifest {
  const slug = normalizeClinicSlug(input.slug) ?? CLINIC_SLUG_FALLBACK;
  const name = input.tenantName?.trim() || PWA_FALLBACK_NAME;
  const themeColor = normalizeHexColor(
    input.themeColor?.trim() || PWA_DEFAULT_THEME_COLOR,
    PWA_DEFAULT_THEME_COLOR,
  );
  const lang = normalizeLocale(input.locale);
  const base = `/cliente/${encodeURIComponent(slug)}`;

  return {
    id: base,
    name,
    short_name: name,
    start_url: base,
    scope: "/cliente/",
    display: "standalone",
    theme_color: themeColor,
    background_color: PWA_DEFAULT_BACKGROUND_COLOR,
    lang,
    icons: [
      {
        src: "/icons/icon-192.png",
        sizes: "192x192",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "any",
      },
      {
        src: "/icons/icon-maskable-512.png",
        sizes: "512x512",
        type: "image/png",
        purpose: "maskable",
      },
    ],
    shortcuts: [
      {
        name: translate(lang, "clinic.bookOptionTitle", undefined, "Agendar horário"),
        short_name: translate(lang, "clinic.bookOptionTitle", undefined, "Agendar"),
        url: `${base}/agendar`,
      },
      {
        name: translate(lang, "clinic.chatOptionTitle", undefined, "Conversar no chat"),
        short_name: translate(lang, "clinic.chatOptionTitle", undefined, "Chat"),
        url: `${base}/chat`,
      },
    ],
  };
}

export type BeforeInstallPromptEvent = Event & {
  prompt: () => Promise<void>;
  userChoice: Promise<{
    outcome: "accepted" | "dismissed";
    platform: string;
  }>;
};

type MajorInstallWindow = Window & {
  __majorInstallPrompt?: BeforeInstallPromptEvent | null;
};

let deferredInstallPrompt: BeforeInstallPromptEvent | null = null;
const installPromptListeners = new Set<
  (event: BeforeInstallPromptEvent | null) => void
>();

function readGlobalInstallPrompt(): BeforeInstallPromptEvent | null {
  if (typeof window === "undefined") return null;
  try {
    return (window as MajorInstallWindow).__majorInstallPrompt ?? null;
  } catch {
    return null;
  }
}

function writeGlobalInstallPrompt(event: BeforeInstallPromptEvent | null) {
  if (typeof window === "undefined") return;
  try {
    (window as MajorInstallWindow).__majorInstallPrompt = event;
  } catch {
    // Ambiente sem acesso ao window global.
  }
}

function notifyInstallPrompt(event: BeforeInstallPromptEvent | null) {
  for (const listener of installPromptListeners) {
    listener(event);
  }
}

/**
 * Captura o `beforeinstallprompt` uma única vez no layout do canal público.
 * O layout raiz também guarda o evento em `window.__majorInstallPrompt` antes da
 * hidratação; assim o convite não perde o evento quando só aparece depois
 * (ex.: após confirmar um agendamento).
 */
export function initInstallPromptCapture(): () => void {
  if (typeof window === "undefined") return () => {};
  const existing = readGlobalInstallPrompt();
  if (existing) {
    deferredInstallPrompt = existing;
  }

  const handlePrompt = (event: Event) => {
    event.preventDefault();
    deferredInstallPrompt = event as BeforeInstallPromptEvent;
    writeGlobalInstallPrompt(deferredInstallPrompt);
    notifyInstallPrompt(deferredInstallPrompt);
  };
  const handleInstalled = () => {
    deferredInstallPrompt = null;
    writeGlobalInstallPrompt(null);
    notifyInstallPrompt(null);
  };
  const handleEarlyEvent = () => {
    const early = readGlobalInstallPrompt();
    if (early) deferredInstallPrompt = early;
    notifyInstallPrompt(early);
  };
  window.addEventListener("beforeinstallprompt", handlePrompt);
  window.addEventListener("appinstalled", handleInstalled);
  window.addEventListener("major:installprompt", handleEarlyEvent);
  return () => {
    window.removeEventListener("beforeinstallprompt", handlePrompt);
    window.removeEventListener("appinstalled", handleInstalled);
    window.removeEventListener("major:installprompt", handleEarlyEvent);
  };
}

export function getDeferredInstallPrompt(): BeforeInstallPromptEvent | null {
  return deferredInstallPrompt ?? readGlobalInstallPrompt();
}

export function clearDeferredInstallPrompt(): void {
  deferredInstallPrompt = null;
  writeGlobalInstallPrompt(null);
}

export function subscribeInstallPrompt(
  listener: (event: BeforeInstallPromptEvent | null) => void,
): () => void {
  installPromptListeners.add(listener);
  return () => {
    installPromptListeners.delete(listener);
  };
}

export const INSTALL_DISMISS_TTL_MS = 7 * 24 * 60 * 60 * 1000;
export const INSTALL_DISMISS_KEY = "major.pwa.install_dismissed";

export function installDismissStorageKey(slug?: string | null): string {
  const normalized = slug ? normalizeClinicSlug(slug) : null;
  return normalized
    ? `${INSTALL_DISMISS_KEY}.${normalized}`
    : INSTALL_DISMISS_KEY;
}

export function isInstallPromptDismissed(
  storage: Pick<Storage, "getItem" | "removeItem"> | null | undefined,
  key: string,
  now: number = Date.now(),
  ttlMs: number = INSTALL_DISMISS_TTL_MS,
): boolean {
  if (!storage) return false;
  try {
    const raw = storage.getItem(key);
    if (!raw) return false;
    if (raw === "1") return true;
    const timestamp = Number(raw);
    if (!Number.isFinite(timestamp)) return false;
    if (now - timestamp < ttlMs) return true;
    storage.removeItem(key);
    return false;
  } catch {
    return false;
  }
}

export function markInstallPromptDismissed(
  storage: Pick<Storage, "setItem"> | null | undefined,
  key: string,
  now: number = Date.now(),
): void {
  if (!storage) return;
  try {
    storage.setItem(key, String(now));
  } catch {
    // Sem localStorage: dispensa apenas nesta sessão.
  }
}

export type StandaloneEnvironment = {
  matchMedia?: (query: string) => { matches: boolean } | null;
  navigator?: { standalone?: boolean } | null;
};

function envIsStandalone(env: StandaloneEnvironment): boolean {
  try {
    if (env.matchMedia?.("(display-mode: standalone)")?.matches) {
      return true;
    }
    if (env.navigator?.standalone === true) {
      return true;
    }
  } catch {
    return false;
  }
  return false;
}

/**
 * Detecta execução instalada/standalone (PWA). Não tenta detectar app nativo:
 * isso exigiria Universal Links/App Links e um app cliente publicado.
 */
export function isStandaloneDisplayMode(
  env?: StandaloneEnvironment,
): boolean {
  if (env) return envIsStandalone(env);
  if (typeof window === "undefined") return false;
  try {
    const matchMedia = window.matchMedia?.bind(window);
    const nav = window.navigator as Navigator & { standalone?: boolean };
    return envIsStandalone({
      matchMedia: matchMedia
        ? (query) => matchMedia(query)
        : undefined,
      navigator: { standalone: nav.standalone },
    });
  } catch {
    return false;
  }
}

export function isIOSDevice(
  userAgent?: string,
  maxTouchPoints?: number,
): boolean {
  const ua =
    userAgent ??
    (typeof navigator !== "undefined" ? navigator.userAgent : "");
  const touch =
    maxTouchPoints ??
    (typeof navigator !== "undefined" ? navigator.maxTouchPoints : 0);
  if (/iPad|iPhone|iPod/i.test(ua)) return true;
  return /Macintosh/i.test(ua) && touch > 1;
}

export type ServiceWorkerCacheOptions = {
  method?: string;
  headers?: Headers | Record<string, string | undefined>;
  origin?: string;
  mode?: string;
};

const TOKEN_QUERY_KEYS = new Set([
  "t",
  "token",
  "booking_token",
  "session_token",
  "access_token",
  "refresh_token",
  "_rsc",
]);

function readHeader(
  headers: Headers | Record<string, string | undefined> | undefined,
  name: string,
): string | null {
  if (!headers) return null;
  if (typeof Headers !== "undefined" && headers instanceof Headers) {
    return headers.get(name);
  }
  const record = headers as Record<string, string | undefined>;
  const direct = record[name] ?? record[name.toLowerCase()];
  if (typeof direct === "string" && direct.length > 0) return direct;
  const key = Object.keys(record).find(
    (candidate) => candidate.toLowerCase() === name,
  );
  if (!key) return null;
  const value = record[key];
  return typeof value === "string" && value.length > 0 ? value : null;
}

/**
 * Decide se uma requisição deve ficar fora de qualquer cache do service
 * worker. Espelhado em `public/cliente/sw.js`.
 */
export function shouldBypassServiceWorkerCache(
  input: string | URL,
  options: ServiceWorkerCacheOptions = {},
): boolean {
  if ((options.method ?? "GET").toUpperCase() !== "GET") return true;

  let url: URL;
  try {
    const base = options.origin ?? "http://localhost";
    url = typeof input === "string" ? new URL(input, base) : input;
  } catch {
    return true;
  }

  if (options.origin && url.origin !== options.origin) return true;

  const path = url.pathname.toLowerCase();

  if (path === "/api" || path.startsWith("/api/")) return true;
  if (path === "/cliente/sw.js") return true;
  if (path.startsWith("/checkin/")) return true;
  if (path.startsWith("/cliente/") && path.includes("/agendamento/")) {
    return true;
  }

  for (const key of url.searchParams.keys()) {
    const normalized = key.toLowerCase();
    if (
      TOKEN_QUERY_KEYS.has(normalized) ||
      normalized.includes("token")
    ) {
      return true;
    }
  }

  if (
    readHeader(options.headers, "rsc") ||
    readHeader(options.headers, "next-router-state-tree") ||
    readHeader(options.headers, "next-router-prefetch") ||
    readHeader(options.headers, "authorization")
  ) {
    return true;
  }

  const isStaticAsset =
    path.startsWith("/_next/static/") || path.startsWith("/icons/");
  if (isStaticAsset) return false;

  // Somente o canal público /cliente é elegível a cache do service worker.
  if (path === "/cliente" || path.startsWith("/cliente/")) return false;

  return true;
}
