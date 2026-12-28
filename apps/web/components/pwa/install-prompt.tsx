"use client";

import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  clearDeferredInstallPrompt,
  getDeferredInstallPrompt,
  installDismissStorageKey,
  isIOSDevice,
  isInstallPromptDismissed,
  isStandaloneDisplayMode,
  markInstallPromptDismissed,
  subscribeInstallPrompt,
  type BeforeInstallPromptEvent,
} from "@/lib/pwa";

type InstallPromptProps = {
  slug?: string;
  variant?: "banner" | "booking";
};

/**
 * Convite de instalação do PWA. Cobre apenas PWA/standalone (beforeinstallprompt
 * e dica manual do iOS Safari). Detecção de app nativo fica para depois, quando
 * existirem Universal Links/App Links publicados.
 */
export function InstallPrompt({
  slug,
  variant = "banner",
}: InstallPromptProps) {
  const { t } = useI18n();
  const [mounted, setMounted] = useState(false);
  const [promptEvent, setPromptEvent] =
    useState<BeforeInstallPromptEvent | null>(null);
  const [installed, setInstalled] = useState(false);
  const [standalone, setStandalone] = useState(false);
  const [iosHint, setIosHint] = useState(false);
  const [dismissed, setDismissed] = useState(false);

  useEffect(() => {
    setMounted(true);
    setStandalone(isStandaloneDisplayMode());
    setIosHint(isIOSDevice());
    const dismissKey = installDismissStorageKey(slug);
    setDismissed(
      isInstallPromptDismissed(window.localStorage, dismissKey),
    );
    setPromptEvent(getDeferredInstallPrompt());

    const unsubscribe = subscribeInstallPrompt((event) => {
      setPromptEvent(event);
    });
    const handleInstalled = () => {
      setInstalled(true);
      setPromptEvent(null);
    };
    window.addEventListener("appinstalled", handleInstalled);
    return () => {
      unsubscribe();
      window.removeEventListener("appinstalled", handleInstalled);
    };
  }, [slug]);

  const handleDismiss = useCallback(() => {
    setDismissed(true);
    const dismissKey = installDismissStorageKey(slug);
    markInstallPromptDismissed(window.localStorage, dismissKey);
  }, [slug]);

  const handleInstall = useCallback(async () => {
    if (!promptEvent) return;
    try {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      if (choice.outcome === "accepted") setInstalled(true);
    } catch {
      // Prompt nativo indisponível ou cancelado.
    } finally {
      clearDeferredInstallPrompt();
      setPromptEvent(null);
    }
  }, [promptEvent]);

  if (!mounted || installed || standalone || dismissed) return null;

  const isBookingVariant = variant === "booking";
  if (!isBookingVariant && !promptEvent && !iosHint) return null;

  const titleKey = isBookingVariant
    ? "pwa.bookingTitle"
    : "pwa.installTitle";
  const descriptionKey = isBookingVariant
    ? "pwa.bookingDescription"
    : "pwa.installDescription";
  const buttonKey = isBookingVariant
    ? "pwa.bookingButton"
    : "pwa.installButton";
  const hint = promptEvent
    ? null
    : iosHint
      ? t("pwa.iosHint")
      : isBookingVariant
        ? t("pwa.genericHint")
        : null;

  return (
    <aside
      className={`install-prompt ${
        isBookingVariant ? "install-prompt-booking" : ""
      }`}
      aria-label={t(titleKey)}
    >
      {isBookingVariant ? (
        <span className="install-prompt-icon" aria-hidden="true">
          📲
        </span>
      ) : null}
      <div className="install-prompt-copy">
        <strong>{t(titleKey)}</strong>
        <span>{t(descriptionKey)}</span>
        {hint ? <span className="install-prompt-hint">{hint}</span> : null}
      </div>
      <div className="install-prompt-actions">
        {promptEvent ? (
          <button
            className="button button-small"
            type="button"
            onClick={() => void handleInstall()}
          >
            {t(buttonKey)}
          </button>
        ) : null}
        <button
          className="button button-ghost button-small"
          type="button"
          onClick={handleDismiss}
        >
          {t("pwa.dismiss")}
        </button>
      </div>
    </aside>
  );
}
