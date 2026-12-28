"use client";

import { useEffect, useState, type ReactNode } from "react";

import { useI18n } from "@/components/i18n-provider";
import { getMe, type Me, type ProfileCapability } from "@/lib/api";
import { hasCapability } from "@/lib/profiles";

export function ModuleGate({
  capability,
  children,
}: {
  capability: ProfileCapability;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    getMe()
      .then((user) => {
        if (!active) return;
        setMe(user);
        setFailed(false);
      })
      .catch(() => {
        if (active) setFailed(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  if (loading) {
    return (
      <div className="page">
        <section className="panel">
          <p className="subtitle">{t("common.loading")}</p>
        </section>
      </div>
    );
  }

  if (failed || !me) {
    return (
      <div className="page">
        <section className="panel">
          <p className="subtitle">{t("module.loadError")}</p>
        </section>
      </div>
    );
  }

  if (!hasCapability(me, capability)) {
    return (
      <div className="page">
        <section className="panel">
          <p className="subtitle">{t("module.restricted")}</p>
        </section>
      </div>
    );
  }

  return <>{children}</>;
}
