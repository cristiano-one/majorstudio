"use client";

import { useEffect, useId, useRef, useState, type FormEvent } from "react";

import { useI18n } from "@/components/i18n-provider";
import { DashboardDialog } from "@/components/system/dashboard-dialog";
import type { SystemStepUpAction } from "@/lib/system-api";

type SystemStepUpDialogProps = {
  open: boolean;
  action: SystemStepUpAction | null;
  tenantId: string;
  tenantName?: string;
  onCancel: () => void;
  onConfirm: (token: string) => void;
};

export function SystemStepUpDialog({
  open,
  action,
  tenantId,
  tenantName,
  onCancel,
  onConfirm,
}: SystemStepUpDialogProps) {
  const { t } = useI18n();
  const [token, setToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const confirmedRef = useRef(false);
  const titleId = `step-up-title-${useId().replace(/:/g, "")}`;
  const inputId = `step-up-token-${useId().replace(/:/g, "")}`;

  useEffect(() => {
    setToken("");
    setError(null);
    confirmedRef.current = false;
  }, [open, action, tenantId]);

  function handleCancel() {
    setToken("");
    setError(null);
    onCancel();
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (confirmedRef.current) return;
    const trimmed = token.trim();
    if (!trimmed) {
      setError(t("system.stepUp.tokenRequired"));
      inputRef.current?.focus();
      return;
    }
    confirmedRef.current = true;
    setToken("");
    setError(null);
    onConfirm(trimmed);
  }

  const visible = open && action !== null;
  const actionLabel = action
    ? t(`system.stepUp.action.${action}`, undefined, action)
    : "";
  const tenantLabel = tenantName?.trim() || tenantId;
  const command = action
    ? `infra/scripts/system-step-up.sh ${action} ${tenantId}`
    : "";

  return (
    <DashboardDialog
      open={visible}
      titleId={titleId}
      onClose={handleCancel}
    >
      <form className="system-modal-form" onSubmit={handleSubmit} noValidate>
        <div className="system-modal-head">
          <div>
            <h2 id={titleId}>{t("system.stepUp.title")}</h2>
            <p className="muted-small">
              {t("system.stepUp.subtitle", {
                action: actionLabel,
                tenant: tenantLabel,
              })}
            </p>
          </div>
          <button
            type="button"
            className="system-icon-button"
            onClick={handleCancel}
            aria-label={t("system.dashboard.actions.close")}
          >
            ×
          </button>
        </div>

        <p className="muted-small">{t("system.stepUp.instructions")}</p>
        <code
          style={{
            display: "block",
            padding: "9px 10px",
            borderRadius: "10px",
            border: "1px solid var(--border)",
            background: "var(--surface-muted)",
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            fontSize: "12px",
            overflowWrap: "anywhere",
          }}
        >
          {command}
        </code>
        <p className="muted-small">{t("system.stepUp.expiryHint")}</p>

        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}

        <div className="field">
          <label htmlFor={inputId}>{t("system.stepUp.tokenLabel")}</label>
          <input
            ref={inputRef}
            id={inputId}
            type="password"
            value={token}
            onChange={(event) => {
              setToken(event.target.value);
              if (error) setError(null);
            }}
            placeholder={t("system.stepUp.tokenPlaceholder")}
            autoComplete="off"
            autoCapitalize="off"
            autoCorrect="off"
            spellCheck={false}
            data-autofocus
          />
          <span className="muted-small">{t("system.stepUp.tokenHint")}</span>
        </div>

        <div className="system-modal-actions">
          <button
            type="button"
            className="button button-ghost"
            onClick={handleCancel}
          >
            {t("system.dashboard.actions.cancel")}
          </button>
          <button type="submit" className="button">
            {t("system.stepUp.confirm")}
          </button>
        </div>
      </form>
    </DashboardDialog>
  );
}
