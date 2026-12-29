import { describe, expect, it } from "vitest";

import {
  INSTALL_DISMISS_TTL_MS,
  buildClinicManifest,
  installDismissStorageKey,
  isIOSDevice,
  isInstallPromptDismissed,
  isStandaloneDisplayMode,
  markInstallPromptDismissed,
  shouldBypassServiceWorkerCache,
} from "../lib/pwa";

describe("manifest PWA por clínica", () => {
  it("gera manifest com dados da clínica e ícones", () => {
    const manifest = buildClinicManifest({
      slug: "Minha-Clinica",
      tenantName: "Clínica Aurora",
      themeColor: "#abc",
      locale: "en",
    });

    expect(manifest.name).toBe("Clínica Aurora");
    expect(manifest.short_name).toBe("Clínica Aurora");
    expect(manifest.id).toBe("/cliente/minha-clinica");
    expect(manifest.start_url).toBe("/cliente/minha-clinica");
    expect(manifest.scope).toBe("/cliente/");
    expect(manifest.display).toBe("standalone");
    expect(manifest.theme_color).toBe("#aabbcc");
    expect(manifest.background_color).toBe("#f8fafc");
    expect(manifest.lang).toBe("en-US");
    expect(manifest.icons).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ src: "/icons/icon-192.png", sizes: "192x192" }),
        expect.objectContaining({ src: "/icons/icon-512.png", sizes: "512x512" }),
        expect.objectContaining({
          src: "/icons/icon-maskable-512.png",
          sizes: "512x512",
          purpose: "maskable",
        }),
      ]),
    );
    expect(manifest.shortcuts.map((item) => item.url)).toEqual([
      "/cliente/minha-clinica/agendar",
      "/cliente/minha-clinica/chat",
    ]);
    expect(JSON.stringify(manifest)).not.toMatch(/token|senha|secret/i);
  });

  it("aplica fallback seguro para slug inválido e dados ausentes", () => {
    const manifest = buildClinicManifest({
      slug: "../slug inválido",
      tenantName: "   ",
      themeColor: "não-é-cor",
      locale: "xx",
    });

    expect(manifest.name).toBe("Major Studio");
    expect(manifest.short_name).toBe("Major Studio");
    expect(manifest.start_url).toBe("/cliente/major-studio");
    expect(manifest.scope).toBe("/cliente/");
    expect(manifest.theme_color).toBe("#4f46e5");
    expect(manifest.lang).toBe("pt-BR");
  });
});

describe("detecção standalone/iOS", () => {
  it("detecta display-mode standalone e navigator.standalone", () => {
    expect(
      isStandaloneDisplayMode({
        matchMedia: (query) => ({ matches: query.includes("standalone") }),
      }),
    ).toBe(true);
    expect(
      isStandaloneDisplayMode({
        matchMedia: () => ({ matches: false }),
        navigator: { standalone: true },
      }),
    ).toBe(true);
    expect(
      isStandaloneDisplayMode({
        matchMedia: () => ({ matches: false }),
        navigator: { standalone: false },
      }),
    ).toBe(false);
    expect(isStandaloneDisplayMode({})).toBe(false);
  });

  it("reconhece iOS/iPadOS", () => {
    expect(
      isIOSDevice(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)",
        5,
      ),
    ).toBe(true);
    expect(
      isIOSDevice(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)",
        5,
      ),
    ).toBe(true);
    expect(
      isIOSDevice("Mozilla/5.0 (Linux; Android 14; Pixel 8)", 5),
    ).toBe(false);
  });
});

describe("convite de instalação PWA", () => {
  it("isola a dispensa por clínica", () => {
    expect(installDismissStorageKey("Minha-Clinica")).toBe(
      "major.pwa.install_dismissed.minha-clinica",
    );
    expect(installDismissStorageKey()).toBe("major.pwa.install_dismissed");
  });

  it("respeita cooldown e expira a dispensa após o prazo", () => {
    const values = new Map<string, string>();
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      setItem: (key: string, value: string) => {
        values.set(key, value);
      },
      removeItem: (key: string) => {
        values.delete(key);
      },
    };
    const key = installDismissStorageKey("demo");
    const now = 1_700_000_000_000;
    expect(isInstallPromptDismissed(storage, key, now)).toBe(false);
    markInstallPromptDismissed(storage, key, now);
    expect(isInstallPromptDismissed(storage, key, now + 1000)).toBe(true);

    const expiredAt = now + INSTALL_DISMISS_TTL_MS + 1;
    expect(isInstallPromptDismissed(storage, key, expiredAt)).toBe(false);
    expect(values.has(key)).toBe(false);
  });

  it("mantém compatibilidade com dispensa legada e falha fechada sem storage", () => {
    const values = new Map<string, string>([["k", "1"]]);
    const storage = {
      getItem: (key: string) => values.get(key) ?? null,
      removeItem: (key: string) => {
        values.delete(key);
      },
    };
    expect(isInstallPromptDismissed(storage, "k")).toBe(true);

    const broken = {
      getItem: () => {
        throw new Error("sem storage");
      },
      removeItem: () => {
        throw new Error("sem storage");
      },
    };
    expect(isInstallPromptDismissed(broken, "k")).toBe(false);
  });
});

describe("bypass de cache do service worker", () => {
  it("permite apenas canal público e assets estáticos", () => {
    expect(shouldBypassServiceWorkerCache("/cliente/minha-clinica")).toBe(false);
    expect(
      shouldBypassServiceWorkerCache("/cliente/minha-clinica/agendar"),
    ).toBe(false);
    expect(
      shouldBypassServiceWorkerCache("/_next/static/chunks/app.js"),
    ).toBe(false);
    expect(shouldBypassServiceWorkerCache("/icons/icon-192.png")).toBe(false);
  });

  it("nunca cacheia API, tokens, RSC, non-GET, cross-origin ou áreas autenticadas", () => {
    expect(
      shouldBypassServiceWorkerCache("/api/v1/public/clinica/info"),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica?t=magic"),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica?token=abc"),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica/agendamento/token123"),
    ).toBe(true);
    expect(shouldBypassServiceWorkerCache("/cliente/clinica?_rsc=abc")).toBe(
      true,
    );
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica", {
        headers: { rsc: "1" },
      }),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica", {
        headers: { "Next-Router-State-Tree": "tree" },
      }),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica", {
        headers: new Headers({ Authorization: "Bearer x" }),
      }),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("/cliente/clinica", { method: "POST" }),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("https://outro.example/cliente/clinica", {
        origin: "https://app.example",
      }),
    ).toBe(true);
    expect(
      shouldBypassServiceWorkerCache("https://app.example/cliente/clinica", {
        origin: "https://app.example",
      }),
    ).toBe(false);
    expect(shouldBypassServiceWorkerCache("/dashboard")).toBe(true);
    expect(shouldBypassServiceWorkerCache("/cliente/sw.js")).toBe(true);
  });
});
