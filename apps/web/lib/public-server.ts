import { normalizeClinicSlug } from "./public";

export type ServerClinicInfo = {
  tenant_name: string;
  tenant_slug: string;
  theme_primary_color: string;
  locale: string;
  booking_enabled: boolean;
  chat_enabled: boolean;
};

const DEFAULT_API_BASE = "http://127.0.0.1:8010";
const INFO_TIMEOUT_MS = 2500;

function apiBaseUrl(): string {
  const configured =
    process.env.INTERNAL_API_URL ??
    process.env.API_PROXY_TARGET ??
    DEFAULT_API_BASE;
  return configured.replace(/\/+$/, "");
}

/**
 * Busca os dados públicos da clínica no servidor (manifest/metadata) sem
 * importar `lib/api.ts` (que depende de APIs de navegador). Falhas e timeout
 * retornam `null` para o chamador aplicar fallback seguro.
 */
export async function getPublicClinicInfoServer(
  slug: string,
): Promise<ServerClinicInfo | null> {
  const normalized = normalizeClinicSlug(slug);
  if (!normalized) return null;

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), INFO_TIMEOUT_MS);
  try {
    const response = await fetch(
      `${apiBaseUrl()}/api/v1/public/${encodeURIComponent(normalized)}/info`,
      {
        method: "GET",
        headers: { Accept: "application/json" },
        cache: "no-store",
        signal: controller.signal,
      },
    );
    if (!response.ok) return null;

    const data: unknown = await response.json();
    if (!data || typeof data !== "object") return null;
    const record = data as Record<string, unknown>;
    if (
      typeof record.tenant_name !== "string" ||
      typeof record.theme_primary_color !== "string" ||
      typeof record.locale !== "string"
    ) {
      return null;
    }

    return {
      tenant_name: record.tenant_name,
      tenant_slug:
        typeof record.tenant_slug === "string"
          ? record.tenant_slug
          : normalized,
      theme_primary_color: record.theme_primary_color,
      locale: record.locale,
      booking_enabled: record.booking_enabled !== false,
      chat_enabled: record.chat_enabled !== false,
    };
  } catch {
    return null;
  } finally {
    clearTimeout(timeout);
  }
}
