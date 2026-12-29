"use client";

import { useEffect, useMemo, type CSSProperties } from "react";

import { useI18n } from "@/components/i18n-provider";
import { useTheme } from "@/components/theme-provider";
import { normalizeLocale } from "@/lib/i18n";
import { buildThemeVariables, normalizeHexColor } from "@/lib/theme";

export type ClinicIdentity = {
  tenant_name: string;
  theme_primary_color: string;
  locale: string;
};

/**
 * Aplica idioma, título do documento, theme-color e variáveis CSS derivadas da
 * cor primária da clínica para o tema claro/escuro atual.
 */
export function useClinicIdentity(
  identity: ClinicIdentity | null,
): CSSProperties | undefined {
  const { resolvedTheme } = useTheme();
  const { setLocale } = useI18n();

  useEffect(() => {
    if (!identity) return;
    setLocale(normalizeLocale(identity.locale));
    document.title = `${identity.tenant_name} · Major Studio`;

    const color = normalizeHexColor(identity.theme_primary_color);
    let meta = document.querySelector<HTMLMetaElement>(
      'meta[name="theme-color"]',
    );
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "theme-color";
      document.head.appendChild(meta);
    }
    meta.content = color;
  }, [identity, setLocale]);

  return useMemo(() => {
    if (!identity) return undefined;
    return buildThemeVariables(
      identity.theme_primary_color,
      resolvedTheme,
    ) as CSSProperties;
  }, [identity, resolvedTheme]);
}
