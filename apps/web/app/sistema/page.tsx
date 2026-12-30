"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { useI18n } from "@/components/i18n-provider";
import { SystemLoginCard } from "@/components/system/system-login-card";
import { SystemTenantCard } from "@/components/system/system-tenant-card";
import {
  SYSTEM_UNAUTHORIZED_EVENT,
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

  useEffect(() => {
    function handleUnauthorized() {
      setSystemToken(null);
      setAuthenticated(false);
      setTenants([]);
      setError(null);
      setNotice(null);
    }
    window.addEventListener(SYSTEM_UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => {
      window.removeEventListener(
        SYSTEM_UNAUTHORIZED_EVENT,
        handleUnauthorized,
      );
    };
  }, []);

  async function handleLogin(password: string) {
    setError(null);
    setNotice(null);
    await systemLogin(password);
    await loadTenants();
    setAuthenticated(true);
  }

  async function handleLogout() {
    try {
      await systemLogout();
    } finally {
      setAuthenticated(false);
      setTenants([]);
      setError(null);
      setNotice(null);
    }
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
      <SystemLoginCard
        title={t("system.title")}
        subtitle={t("system.subtitle")}
        onSubmit={handleLogin}
      />
    );
  }

  return (
    <main className="system-shell">
      <header className="system-header">
        <div>
          <span className="badge">{t("system.providerConsole")}</span>
          <h1>{t("system.profilesTitle")}</h1>
          <p className="muted-small">{t("system.profilesSubtitle")}</p>
          <p className="muted-small">{t("system.stepUp.pageHint")}</p>
        </div>
        <div className="system-header-actions">
          <Link href="/gestao" className="button button-ghost button-small">
            {t("system.openManagementPanel")}
          </Link>
          <button
            className="button button-ghost button-small"
            type="button"
            onClick={() => void handleLogout()}
          >
            {t("system.logout")}
          </button>
        </div>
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
