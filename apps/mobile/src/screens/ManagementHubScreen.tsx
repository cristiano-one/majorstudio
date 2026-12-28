import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";

import {
  getTenantSettings,
  type Me,
  type TenantSettings,
} from "../api";
import { useI18n } from "../I18nProvider";
import {
  canAccessManagementHub,
  getVisibleManagementModules,
  managementHubText,
  managementModuleLabel,
  managementModuleSubtitle,
  type ManagementModuleDefinition,
  type ManagementModuleKey,
  type ManagementModuleSection,
} from "../management";
import { useTheme } from "../ThemeProvider";

function ModuleCard({
  module,
  locale,
  onOpenModule,
}: {
  module: ManagementModuleDefinition;
  locale: "pt-BR" | "en-US" | "es-ES";
  onOpenModule: (key: ManagementModuleKey) => void;
}) {
  const { colors, ui } = useTheme();
  const title = managementModuleLabel(module, locale);
  const subtitle = managementModuleSubtitle(module, locale);
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${title}. ${subtitle}`}
      onPress={() => onOpenModule(module.key)}
      style={({ pressed }) => [
        ui.card,
        {
          width: "48%",
          marginBottom: 0,
          minHeight: 118,
          opacity: pressed ? 0.75 : 1,
        },
      ]}
    >
      <View
        style={{
          width: 34,
          height: 34,
          borderRadius: 10,
          backgroundColor: colors.primarySoft,
          alignItems: "center",
          justifyContent: "center",
          marginBottom: 8,
        }}
      >
        <Text
          style={{
            color: colors.primaryText,
            fontSize: 16,
            fontWeight: "800",
          }}
        >
          {module.icon}
        </Text>
      </View>
      <Text
        style={{
          color: colors.text,
          fontSize: 13,
          fontWeight: "700",
        }}
      >
        {title}
      </Text>
      <Text
        style={{
          color: colors.muted,
          fontSize: 10,
          lineHeight: 14,
          marginTop: 3,
        }}
        numberOfLines={3}
      >
        {subtitle}
      </Text>
    </Pressable>
  );
}

function ModuleSection({
  section,
  modules,
  locale,
  onOpenModule,
}: {
  section: ManagementModuleSection;
  modules: ManagementModuleDefinition[];
  locale: "pt-BR" | "en-US" | "es-ES";
  onOpenModule: (key: ManagementModuleKey) => void;
}) {
  const { ui } = useTheme();
  if (modules.length === 0) return null;
  return (
    <View style={{ marginBottom: 8 }}>
      <Text style={[ui.sectionTitle, { marginTop: 10 }]}>
        {managementHubText(
          locale,
          section === "operation" ? "section.operation" : "section.management",
        )}
      </Text>
      <View
        style={{
          flexDirection: "row",
          flexWrap: "wrap",
          justifyContent: "space-between",
          rowGap: 10,
        }}
      >
        {modules.map((module) => (
          <ModuleCard
            key={module.key}
            module={module}
            locale={locale}
            onOpenModule={onOpenModule}
          />
        ))}
      </View>
    </View>
  );
}

export function ManagementHubScreen({
  me,
  onOpenModule,
}: {
  me: Me;
  onOpenModule: (key: ManagementModuleKey) => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const isManager = canAccessManagementHub(me);
  const [settings, setSettings] = useState<TenantSettings | null>(null);
  const [loading, setLoading] = useState(isManager);
  const [refreshing, setRefreshing] = useState(false);
  const [settingsFailed, setSettingsFailed] = useState(false);

  const load = useCallback(
    async (isRefresh = false) => {
      if (!isManager) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const data = await getTenantSettings();
        setSettings(data);
        setSettingsFailed(false);
      } catch {
        // Sem flags do tenant o hub continua funcional; só o dízimo fica oculto.
        setSettings(null);
        setSettingsFailed(true);
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [isManager],
  );

  useEffect(() => {
    if (!isManager) return;
    // Carga inicial das flags do tenant (dízimo/oferta etc.).
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [isManager, load]);

  if (!isManager) {
    return (
      <View style={[ui.screen, { padding: 18 }]}>
        <Text style={ui.title}>{managementHubText(locale, "title")}</Text>
        <Text style={[ui.empty, { marginTop: 12 }]}>
          {managementHubText(locale, "restricted")}
        </Text>
      </View>
    );
  }

  const modules = getVisibleManagementModules(me, settings);
  const operationModules = modules.filter(
    (module) => module.section === "operation",
  );
  const managementModules = modules.filter(
    (module) => module.section === "management",
  );

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void load(true)}
          tintColor={colors.primaryText}
        />
      }
    >
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          <Text style={ui.title}>
            {managementHubText(locale, "title")}
          </Text>
          <Text style={ui.subtitle}>
            {managementHubText(locale, "subtitle")}
          </Text>
        </View>
      </View>

      {settingsFailed ? (
        <View
          style={[
            ui.card,
            {
              backgroundColor: colors.warningSoft,
              borderColor: colors.warningBorder,
            },
          ]}
        >
          <Text
            style={{
              color: colors.warningText,
              fontSize: 12,
              lineHeight: 18,
            }}
          >
            {managementHubText(locale, "settingsError")}
          </Text>
          <Pressable
            accessibilityRole="button"
            onPress={() => void load(true)}
            style={[
              ui.buttonGhost,
              { marginTop: 10, alignSelf: "flex-start" },
            ]}
          >
            <Text style={ui.buttonGhostText}>
              {managementHubText(locale, "retry")}
            </Text>
          </Pressable>
        </View>
      ) : null}

      {loading ? (
        <View style={{ alignItems: "center", paddingVertical: 24, gap: 8 }}>
          <ActivityIndicator color={colors.primaryText} />
          <Text style={ui.subtitle}>
            {managementHubText(locale, "loading")}
          </Text>
        </View>
      ) : modules.length === 0 ? (
        <Text style={ui.empty}>
          {managementHubText(locale, "empty")}
        </Text>
      ) : (
        <>
          <ModuleSection
            section="operation"
            modules={operationModules}
            locale={locale}
            onOpenModule={onOpenModule}
          />
          <ModuleSection
            section="management"
            modules={managementModules}
            locale={locale}
            onOpenModule={onOpenModule}
          />
        </>
      )}
    </ScrollView>
  );
}
