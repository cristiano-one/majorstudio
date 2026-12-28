"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  clearDeferredInstallPrompt,
  getDeferredInstallPrompt,
  isIOSDevice,
  subscribeInstallPrompt,
  type BeforeInstallPromptEvent,
} from "@/lib/pwa";

export function BookingInstallDialog({
  open,
  onClose,
  onContinue,
}: {
  open: boolean;
  onClose: () => void;
  onContinue: () => void;
}) {
  const { t } = useI18n();
  const dialogRef = useRef<HTMLDivElement | null>(null);
  const [promptEvent, setPromptEvent] =
    useState<BeforeInstallPromptEvent | null>(null);
  const [iosHint, setIosHint] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!open) return;
    setPromptEvent(getDeferredInstallPrompt());
    setIosHint(isIOSDevice());
    const unsubscribe = subscribeInstallPrompt((event) => {
      setPromptEvent(event);
    });
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKeyDown);
    dialogRef.current?.focus();
    return () => {
      unsubscribe();
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [onClose, open]);

  const handleAddAndContinue = useCallback(async () => {
    if (busy) return;
    setBusy(true);
    try {
      if (promptEvent) {
        await promptEvent.prompt();
        await promptEvent.userChoice;
        clearDeferredInstallPrompt();
        setPromptEvent(null);
      }
    } catch {
      // Prompt nativo indisponível ou cancelado: segue para o agendamento.
    } finally {
      setBusy(false);
      onContinue();
    }
  }, [busy, onContinue, promptEvent]);

  if (!open) return null;

  return (
    <div
      className="install-gate-backdrop"
      role="presentation"
      onClick={onClose}
    >
      <div
        ref={dialogRef}
        className="install-gate-dialog"
        role="dialog"
        aria-modal="true"
        aria-labelledby="install-gate-title"
        tabIndex={-1}
        onClick={(event) => event.stopPropagation()}
      >
        <span className="install-gate-icon" aria-hidden="true">
          📲
        </span>
        <h2 id="install-gate-title">{t("clinic.installGateTitle")}</h2>
        <p>{t("clinic.installGateDescription")}</p>

        {promptEvent ? null : (
          <p className="install-gate-hint">
            {iosHint
              ? t("clinic.installGateIosSteps")
              : t("pwa.genericHint")}
          </p>
        )}

        <div className="install-gate-actions">
          {promptEvent ? (
            <>
              <button
                className="button"
                type="button"
                disabled={busy}
                onClick={() => void handleAddAndContinue()}
              >
                {busy
                  ? t("common.loading")
                  : t("clinic.installGateAddAndContinue")}
              </button>
              <button
                className="button button-ghost"
                type="button"
                disabled={busy}
                onClick={onContinue}
              >
                {t("clinic.installGateSkip")}
              </button>
            </>
          ) : (
            <button
              className="button"
              type="button"
              disabled={busy}
              onClick={() => void handleAddAndContinue()}
            >
              {t("clinic.installGateContinueBooking")}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
