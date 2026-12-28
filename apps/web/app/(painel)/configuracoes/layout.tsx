"use client";

import type { ReactNode } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  SettingsProvider,
  useSettings,
} from "@/components/settings/settings-context";

function SettingsLayoutInner({ children }: { children: ReactNode }) {
  const { me, loading } = useSettings();
  const { t } = useI18n();
  const isManager = me?.role === "OWNER" || me?.role === "ADMIN";

  if (loading || !me) {
    return (
      <div className="page">
        <p className="table-empty">{t("settings.loading")}</p>
      </div>
    );
  }

  if (!isManager) {
    return (
      <div className="page">
        <p className="error">{t("settings.restricted")}</p>
      </div>
    );
  }

  return <>{children}</>;
}

export default function SettingsLayout({ children }: { children: ReactNode }) {
  return (
    <SettingsProvider>
      <SettingsLayoutInner>{children}</SettingsLayoutInner>
    </SettingsProvider>
  );
}
