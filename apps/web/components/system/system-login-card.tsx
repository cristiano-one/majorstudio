"use client";

import { useState, type FormEvent } from "react";

import { useI18n } from "@/components/i18n-provider";

type SystemLoginCardProps = {
  title: string;
  subtitle: string;
  onSubmit: (password: string) => Promise<void>;
};

export function SystemLoginCard({
  title,
  subtitle,
  onSubmit,
}: SystemLoginCardProps) {
  const { t } = useI18n();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await onSubmit(password);
      setPassword("");
    } catch (err) {
      setError(err instanceof Error ? err.message : t("system.authError"));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <main className="shell">
      <section className="card">
        <div className="brand">
          <span className="brand-mark">M</span>
          <div>
            <div className="brand-name">Major Studio</div>
            <div className="brand-tag">{t("system.providerConsole")}</div>
          </div>
        </div>
        <h1>{title}</h1>
        <p className="subtitle">{subtitle}</p>
        {error ? (
          <p className="error" role="alert">
            {error}
          </p>
        ) : null}
        <form onSubmit={handleSubmit}>
          <div className="field">
            <label htmlFor="master-password">{t("system.masterPassword")}</label>
            <input
              id="master-password"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              autoComplete="current-password"
              required
              disabled={submitting}
            />
          </div>
          <button className="button" type="submit" disabled={submitting}>
            {submitting
              ? t("system.loggingIn")
              : t("system.loginSubmit")}
          </button>
        </form>
      </section>
    </main>
  );
}
