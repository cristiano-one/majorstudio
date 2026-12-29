"use client";

import type { ReactNode } from "react";

import { useI18n } from "@/components/i18n-provider";

function Brand() {
  const { t } = useI18n();
  return (
    <div className="brand">
      <div className="brand-mark">M</div>
      <div>
        <div className="brand-name">Major Studio</div>
        <div className="brand-tag">{t("clinic.brandTag")}</div>
      </div>
    </div>
  );
}

export function ClinicLoadingCard({ message }: { message: string }) {
  return (
    <main className="public-shell">
      <div className="public-card public-card-narrow clinic-status-card">
        <Brand />
        <p className="subtitle clinic-loading-text">{message}</p>
      </div>
    </main>
  );
}

export function ClinicStatusCard({
  title,
  message,
  tone = "neutral",
  children,
}: {
  title: string;
  message: string;
  tone?: "neutral" | "error";
  children?: ReactNode;
}) {
  return (
    <main className="public-shell">
      <div className="public-card public-card-narrow clinic-status-card">
        <Brand />
        <div
          className={`clinic-status-mark ${tone === "error" ? "is-error" : ""}`}
          aria-hidden="true"
        >
          {tone === "error" ? "!" : "?"}
        </div>
        <h1>{title}</h1>
        <p className="subtitle">{message}</p>
        {children}
      </div>
    </main>
  );
}

export function ClinicNotFoundCard({
  title,
  message,
}: {
  title?: string;
  message?: string;
} = {}) {
  const { t } = useI18n();
  return (
    <ClinicStatusCard
      title={title ?? t("clinic.notFoundTitle")}
      message={message ?? t("clinic.notFoundMessage")}
    />
  );
}

export function ClinicErrorCard({
  message,
  onRetry,
}: {
  message?: string;
  onRetry?: () => void;
}) {
  const { t } = useI18n();
  return (
    <ClinicStatusCard
      title={t("clinic.loadErrorTitle")}
      message={message ?? t("clinic.loadErrorFallback")}
      tone="error"
    >
      {onRetry ? (
        <button className="button" type="button" onClick={onRetry}>
          {t("clinic.retry")}
        </button>
      ) : null}
    </ClinicStatusCard>
  );
}
