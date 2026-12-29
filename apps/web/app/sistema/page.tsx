"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useI18n } from "@/components/i18n-provider";
import { SystemTenantCard } from "@/components/system/system-tenant-card";
import {
  getSystemTenants,
  getSystemToken,
  setSystemToken,
  systemLogin,
  systemLogout,
  type SystemTenant,
} from "@/lib/system-api";

export default function SystemConsolePage() {
  const { t } = useI18n();
  const [authenticated, setAuthenticated] = useState(false);
  const [password, setPassword] = useState("");
  const [tenants, setTenants] = useState<SystemTenant[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadTenants = useCallback(async () => {
    const data = await getSystemTenants();
    setTenants(data);
  }, []);

  useEffect(() => {
    let active = true;
    if (!getSystemToken()) {
      setLoading(false);
      return;
    }
    loadTenants()
      .then(() => {
        if (active) setAuthenticated(true);
      })
      .catch(() => {
        if (active) setSystemToken(null);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [loadTenants]);

  async function handleLogin(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setLoading(true);
    try {
      await systemLogin(password);
      await loadTenants();
      setPassword("");
      setAuthenticated(true);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : t("system.authError"),
      );
    } finally {
      setLoading(false);
    }
  }

  async function handleLogout() {
    await systemLogout();
    setAuthenticated(false);
    setTenants([]);
    setError(null);
    setNotice(null);
  }

  const handleTenantUpdated = useCallback((updated: SystemTenant) => {
    setTenants((current) =>
      current.map((item) => (item.id === updated.id ? updated : item)),
    );
  }, []);

  if (loading) {
    return (
      <main className="shell">
        <section className="card">
          <p className="subtitle">{t("system.loading")}</p>
        </section>
      </main>
    );
  }

  if (!authenticated) {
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
          <h1>{t("system.title")}</h1>
          <p className="subtitle">{t("system.subtitle")}</p>
          {error ? (
            <p className="error" role="alert">
              {error}
            </p>
          ) : null}
          <form onSubmit={handleLogin}>
            <div className="field">
              <label htmlFor="master-password">
                {t("system.masterPassword")}
              </label>
              <input
                id="master-password"
                type="password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                autoComplete="current-password"
                required
              />
            </div>
            <button className="button" type="submit">
              {t("system.loginSubmit")}
            </button>
          </form>
        </section>
      </main>
    );
  }

  return (
    <main className="system-shell">
      <header className="system-header">
        <div>
          <span className="badge">{t("system.providerConsole")}</span>
          <h1>{t("system.profilesTitle")}</h1>
          <p className="muted-small">{t("system.profilesSubtitle")}</p>
        </div>
        <button
          className="button button-ghost button-small"
          type="button"
          onClick={() => void handleLogout()}
        >
          {t("system.logout")}
        </button>
      </header>

      {error || notice ? (
        <div className="system-feedback" aria-live="polite">
          {error ? (
            <p className="error" role="alert">
              {error}
            </p>
          ) : null}
          {notice ? <p className="public-notice">{notice}</p> : null}
        </div>
      ) : null}

      <section className="system-grid">
        {tenants.map((tenant) => (
          <SystemTenantCard
            key={tenant.id}
            tenant={tenant}
            onTenantUpdated={handleTenantUpdated}
            onReloadTenants={loadTenants}
            onNotice={setNotice}
            onError={setError}
          />
        ))}
      </section>
    </main>
  );
}
