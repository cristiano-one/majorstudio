import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  AppState,
  Platform,
  Pressable,
  SafeAreaView,
  ScrollView,
  StatusBar as RNStatusBar,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { StatusBar } from "expo-status-bar";

import {
  ApiError,
  getMe,
  logout,
  type AiCommandConfirmation,
  type AiDraft,
  type Appointment,
  type Me,
} from "./src/api";
import { hasStoredSession, hydrateTokens } from "./src/auth";
import {
  authenticateWithBiometrics,
  enableBiometricUnlock,
  getBiometricStatus,
  shouldLockSessionWithBiometrics,
} from "./src/biometrics";
import { shouldLockOnAppStateChange } from "./src/biometric-rules";
import { AssistantFloatingWidget } from "./src/components/AssistantFloatingWidget";
import { AgendaScreen } from "./src/screens/AgendaScreen";
import { AutomationsScreen } from "./src/screens/AutomationsScreen";
import { BiometricLockScreen } from "./src/screens/BiometricLockScreen";
import { ClientsScreen } from "./src/screens/ClientsScreen";
import { ComandaScreen } from "./src/screens/ComandaScreen";
import { CommandScreen } from "./src/screens/CommandScreen";
import { FinanceScreen } from "./src/screens/FinanceScreen";
import { HomeScreen } from "./src/screens/HomeScreen";
import { InboxScreen } from "./src/screens/InboxScreen";
import { LoginScreen } from "./src/screens/LoginScreen";
import { ManagementHubScreen } from "./src/screens/ManagementHubScreen";
import { ProfileScreen } from "./src/screens/ProfileScreen";
import { TeamScreen } from "./src/screens/TeamScreen";
import { CatalogScreen } from "./src/modules/catalog/CatalogScreen";
import { CommissionRulesScreen } from "./src/modules/commissions/CommissionRulesScreen";
import { MyCommissionScreen } from "./src/modules/commissions/MyCommissionScreen";
import { PartnerPayoutsScreen } from "./src/modules/finance/PartnerPayoutsScreen";
import { PayrollScreen } from "./src/modules/finance/PayrollScreen";
import { TitheScreen } from "./src/modules/finance/TitheScreen";
import { InventoryScreen } from "./src/modules/inventory/InventoryScreen";
import { PaymentsScreen } from "./src/modules/payments/PaymentsScreen";
import { MajorAdminScreen } from "./src/modules/major/MajorAdminScreen";
import { SubscriptionsScreen } from "./src/modules/subscriptions/SubscriptionsScreen";
import { WaitingRoomScreen } from "./src/modules/waiting/WaitingRoomScreen";
import type { ManagementModuleKey } from "./src/management";
import { I18nProvider, useI18n } from "./src/I18nProvider";
import {
  getActiveLocale,
  interpolate,
  translate,
  translateBiometricLabel,
  translateBiometricMessage,
} from "./src/i18n";
import { ThemeProvider, useTheme } from "./src/ThemeProvider";
import { terminologyFor } from "./src/profiles";
import { getVisibleTabs, type Tab } from "./src/tabs";
import type { ThemeColors } from "./src/theme";
import type { ChatMessage } from "./src/voice";

const topInset =
  Platform.OS === "android" ? (RNStatusBar.currentHeight ?? 0) + 8 : 0;

export default function App() {
  return (
    <I18nProvider>
      <ThemeProvider>
        <AppContent />
      </ThemeProvider>
    </I18nProvider>
  );
}

function AppContent() {
  const { colors, isDark, applyTenantTheme } = useTheme();
  const { t, locale } = useI18n();
  const styles = useMemo(() => createStyles(colors), [colors]);
  const safeAreaStyle = useMemo(
    () => ({
      flex: 1,
      backgroundColor: colors.bg,
      paddingTop: topInset,
    }),
    [colors.bg],
  );

  const [booting, setBooting] = useState(true);
  const [me, setMe] = useState<Me | null>(null);
  const [bootError, setBootError] = useState<string | null>(null);
  const [bootAttempt, setBootAttempt] = useState(0);
  const [tab, setTab] = useState<Tab>("home");
  const [managementModule, setManagementModule] =
    useState<ManagementModuleKey | null>(null);
  const [comandaAppointmentId, setComandaAppointmentId] = useState<
    string | null
  >(null);
  const [biometricLocked, setBiometricLocked] = useState(false);
  const [biometricLabel, setBiometricLabel] = useState("Biometria");
  const biometricPromptActive = useRef(false);
  const [commandMessages, setCommandMessages] = useState<ChatMessage[]>([]);
  const [commandConversationId, setCommandConversationId] = useState<
    string | null
  >(null);
  const [commandDrafts, setCommandDrafts] = useState<AiDraft[]>([]);
  const [commandConfirmation, setCommandConfirmation] =
    useState<AiCommandConfirmation | null>(null);

  const activeTabColor = colors.success;
  const statusBarStyle = isDark ? "light" : "dark";

  useEffect(() => {
    let active = true;
    async function boot() {
      try {
        await hydrateTokens();
        const hasSession = await hasStoredSession();
        if (hasSession) {
          const status = await shouldLockSessionWithBiometrics(true);
          if (status.locked) {
            if (!active) return;
            setBiometricLabel(status.label);
            setBiometricLocked(true);
            return;
          }
        }
        const user = await getMe();
        if (!active) return;
        setMe(user);
        void applyTenantTheme(user);
      } catch (err) {
        if (!active) return;
        if (err instanceof ApiError && err.status === 401) {
          setMe(null);
          return;
        }
        setBootError(
          err instanceof ApiError
            ? err.message
            : translate(
                getActiveLocale(),
                "app.connectionFallback",
                "Não foi possível conectar ao servidor. Verifique a conexão.",
              ),
        );
      } finally {
        if (active) setBooting(false);
      }
    }
    void boot();
    return () => {
      active = false;
    };
  }, [bootAttempt, applyTenantTheme]);

  useEffect(() => {
    if (!me) return;
    let active = true;
    const subscription = AppState.addEventListener("change", (nextState) => {
      if (!shouldLockOnAppStateChange(nextState)) return;
      if (biometricPromptActive.current || biometricLocked) return;
      void (async () => {
        try {
          const hasSession = await hasStoredSession();
          if (!active || !hasSession) return;
          const status = await getBiometricStatus();
          if (!active || !status.enabled) return;
          setBiometricLabel(status.label);
          setBiometricLocked(true);
        } catch {
          // Fail-closed em telas de sessão: se não for possível verificar a
          // preferência/listener, o bloqueio permanece para o próximo boot.
        }
      })();
    });
    return () => {
      active = false;
      subscription.remove();
    };
  }, [me, biometricLocked]);

  async function offerBiometricsAfterLogin() {
    try {
      const status = await getBiometricStatus();
      if (!status.available) return;
      const method = translateBiometricLabel(status.label, locale).toLowerCase();
      if (status.enabled) {
        // Oferece desbloquear a sessão com a biometria; se cancelar/falhar,
        // o login normal segue funcionando como fallback.
        biometricPromptActive.current = true;
        try {
          await authenticateWithBiometrics(
            t(
              "biometric.unlockSessionPrompt",
              "Desbloquear sessão Major Studio",
            ),
          );
        } finally {
          biometricPromptActive.current = false;
        }
        return;
      }
      Alert.alert(
        t("biometric.alertTitle", "Desbloqueio por biometria"),
        interpolate(
          t(
            "biometric.enablePrompt",
            "Deseja usar {method} para desbloquear sua sessão nas próximas vezes?",
          ),
          { method },
        ),
        [
          { text: t("common.notNow", "Agora não"), style: "cancel" },
          {
            text: t("common.activate", "Ativar"),
            onPress: () => {
              void (async () => {
                biometricPromptActive.current = true;
                let result: { ok: boolean; message?: string };
                try {
                  result = await enableBiometricUnlock();
                } finally {
                  biometricPromptActive.current = false;
                }
                if (
                  !result.ok &&
                  result.message &&
                  !result.message.includes("cancelado")
                ) {
                  Alert.alert(
                    t("biometric.label", "Biometria"),
                    translateBiometricMessage(result.message, locale),
                  );
                }
              })();
            },
          },
        ],
      );
    } catch {
      // Fallback silencioso para o login normal.
    }
  }

  function handleLoggedIn(user: Me) {
    setMe(user);
    setBootError(null);
    setBiometricLocked(false);
    setTab("home");
    setManagementModule(null);
    setComandaAppointmentId(null);
    setCommandMessages([]);
    setCommandConversationId(null);
    setCommandDrafts([]);
    setCommandConfirmation(null);
    void applyTenantTheme(user);
    void offerBiometricsAfterLogin();
  }

  function handleLoggedOut() {
    setMe(null);
    setBootError(null);
    setBiometricLocked(false);
    setTab("home");
    setManagementModule(null);
    setComandaAppointmentId(null);
    setCommandMessages([]);
    setCommandConversationId(null);
    setCommandDrafts([]);
    setCommandConfirmation(null);
    void applyTenantTheme(null);
  }

  const handleBiometricUnlocked = useCallback(async () => {
    setBooting(true);
    setBootError(null);
    try {
      const user = await getMe();
      setMe(user);
      setBiometricLocked(false);
      void applyTenantTheme(user);
    } catch (err) {
      setBiometricLocked(false);
      if (err instanceof ApiError && err.status === 401) {
        setMe(null);
      } else {
        setBootError(
          err instanceof ApiError
            ? err.message
            : t(
                "app.connectionFallback",
                "Não foi possível conectar ao servidor. Verifique a conexão.",
              ),
        );
      }
    } finally {
      setBooting(false);
    }
  }, [applyTenantTheme, t]);

  const handleBiometricUsePassword = useCallback(async () => {
    setBooting(true);
    try {
      await logout();
    } finally {
      setBiometricLocked(false);
      setMe(null);
      setBootError(null);
      setBooting(false);
      setTab("home");
      setManagementModule(null);
      setComandaAppointmentId(null);
      setCommandMessages([]);
      setCommandConversationId(null);
      setCommandDrafts([]);
      setCommandConfirmation(null);
      void applyTenantTheme(null);
    }
  }, [applyTenantTheme]);

  const handleInitialComandaHandled = useCallback(() => {
    setComandaAppointmentId(null);
  }, []);

  const handleOpenComanda = useCallback((appointment: Appointment) => {
    setComandaAppointmentId(appointment.id);
    setManagementModule("comandas");
    setTab("management");
  }, []);

  const selectTab = useCallback((next: Tab) => {
    setManagementModule(null);
    setTab(next);
  }, []);

  if (booting) {
    return (
      <SafeAreaView style={[styles.center, safeAreaStyle]}>
        <StatusBar style={statusBarStyle} />
        <ActivityIndicator color={colors.primaryText} />
        <Text style={styles.loading}>{t("app.loadingSession")}</Text>
      </SafeAreaView>
    );
  }

  if (biometricLocked) {
    return (
      <SafeAreaView style={safeAreaStyle}>
        <StatusBar style={statusBarStyle} />
        <BiometricLockScreen
          label={biometricLabel}
          onUnlocked={handleBiometricUnlocked}
          onUsePassword={handleBiometricUsePassword}
        />
      </SafeAreaView>
    );
  }

  if (!me) {
    if (bootError) {
      return (
        <SafeAreaView style={[styles.center, safeAreaStyle]}>
          <StatusBar style={statusBarStyle} />
          <Text style={styles.retryTitle}>{t("app.connectionError")}</Text>
          <Text style={styles.retryText}>{bootError}</Text>
          <Pressable
            accessibilityRole="button"
            onPress={() => {
              setBootError(null);
              setBooting(true);
              setBootAttempt((current) => current + 1);
            }}
            style={styles.retryButton}
          >
            <Text style={styles.retryButtonText}>{t("app.retry")}</Text>
          </Pressable>
        </SafeAreaView>
      );
    }
    return (
      <SafeAreaView style={safeAreaStyle}>
        <StatusBar style={statusBarStyle} />
        <LoginScreen onLogged={handleLoggedIn} />
      </SafeAreaView>
    );
  }

  const tabs = getVisibleTabs(me);
  const terminology = terminologyFor(me);

  return (
    <SafeAreaView style={safeAreaStyle}>
      <StatusBar style={statusBarStyle} />
      <View style={{ flex: 1 }}>
        {tab === "home" ? (
          <HomeScreen
            me={me}
            onOpenAgenda={() => selectTab("agenda")}
            onOpenClients={() => selectTab("clients")}
            onOpenProfile={() => selectTab("profile")}
            onOpenCommand={() => selectTab("command")}
          />
        ) : null}
        {tab === "agenda" ? (
          <AgendaScreen me={me} onOpenComanda={handleOpenComanda} />
        ) : null}
        {tab === "command" ? (
          <CommandScreen
            me={me}
            messages={commandMessages}
            setMessages={setCommandMessages}
            conversationId={commandConversationId}
            setConversationId={setCommandConversationId}
            drafts={commandDrafts}
            setDrafts={setCommandDrafts}
            confirmation={commandConfirmation}
            setConfirmation={setCommandConfirmation}
          />
        ) : null}
        {tab === "inbox" ? <InboxScreen me={me} /> : null}
        {tab === "clients" ? <ClientsScreen me={me} /> : null}
        {tab === "management" ? (
          managementModule ? (
            <ManagementModuleContent
              module={managementModule}
              me={me}
              comandaAppointmentId={comandaAppointmentId}
              onInitialComandaHandled={handleInitialComandaHandled}
              onBack={() => setManagementModule(null)}
            />
          ) : (
            <ManagementHubScreen
              me={me}
              onOpenModule={(key) => setManagementModule(key)}
            />
          )
        ) : null}
        {tab === "profile" ? (
          <ProfileScreen me={me} onLoggedOut={handleLoggedOut} />
        ) : null}
      </View>

      <View style={styles.tabBar}>
        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.tabBarContent}
        >
          {tabs.map((item) => {
            const active = tab === item.key;
            return (
              <Pressable
                key={item.key}
                accessibilityRole="tab"
                accessibilityState={{ selected: active }}
                onPress={() => selectTab(item.key)}
                style={[styles.tab, item.wide ? styles.tabWide : null]}
              >
                <Text
                  style={[
                    styles.tabIcon,
                    active ? styles.tabIconActive : null,
                    { color: active ? activeTabColor : colors.muted },
                  ]}
                >
                  {item.icon}
                </Text>
                <Text
                  numberOfLines={1}
                  ellipsizeMode="tail"
                  style={[
                    styles.tabLabel,
                    active ? styles.tabLabelActive : null,
                    { color: active ? activeTabColor : colors.muted },
                  ]}
                >
                  {item.key === "clients"
                    ? t(
                        `terms.customer.plural.${terminology.customer_term}`,
                        item.label,
                      )
                    : t(`tab.${item.key}`, item.label)}
                </Text>
              </Pressable>
            );
          })}
        </ScrollView>
      </View>

      <AssistantFloatingWidget
        me={me}
        visible={tab !== "command"}
        messages={commandMessages}
        setMessages={setCommandMessages}
        conversationId={commandConversationId}
        setConversationId={setCommandConversationId}
        drafts={commandDrafts}
        setDrafts={setCommandDrafts}
        confirmation={commandConfirmation}
        setConfirmation={setCommandConfirmation}
        topInset={topInset}
      />
    </SafeAreaView>
  );
}

function ManagementModuleContent({
  module,
  me,
  comandaAppointmentId,
  onInitialComandaHandled,
  onBack,
}: {
  module: ManagementModuleKey;
  me: Me;
  comandaAppointmentId: string | null;
  onInitialComandaHandled: () => void;
  onBack: () => void;
}) {
  switch (module) {
    case "comandas":
      return (
        <ComandaScreen
          me={me}
          initialAppointmentId={comandaAppointmentId}
          onInitialAppointmentHandled={onInitialComandaHandled}
          onBack={onBack}
        />
      );
    case "waiting_room":
      return <WaitingRoomScreen me={me} onBack={onBack} />;
    case "payments":
      return <PaymentsScreen me={me} onBack={onBack} />;
    case "catalog":
      return <CatalogScreen me={me} onBack={onBack} />;
    case "inventory":
      return <InventoryScreen me={me} onBack={onBack} />;
    case "team":
      return <TeamScreen me={me} onBack={onBack} />;
    case "commissions":
      return <CommissionRulesScreen me={me} onBack={onBack} />;
    case "subscriptions":
      return <SubscriptionsScreen me={me} onBack={onBack} />;
    case "finance":
      return <FinanceScreen me={me} onBack={onBack} />;
    case "payroll":
      return <PayrollScreen me={me} onBack={onBack} />;
    case "partner_payouts":
      return <PartnerPayoutsScreen me={me} onBack={onBack} />;
    case "tithe":
      return <TitheScreen me={me} onBack={onBack} />;
    case "automations":
      return <AutomationsScreen onBack={onBack} />;
    case "major":
      return <MajorAdminScreen me={me} onBack={onBack} />;
    case "my_commission":
      return <MyCommissionScreen me={me} onBack={onBack} />;
    default:
      return null;
  }
}

function createStyles(colors: ThemeColors) {
  return StyleSheet.create({
    center: {
      flex: 1,
      alignItems: "center",
      justifyContent: "center",
      backgroundColor: colors.bg,
    },
    loading: {
      color: colors.muted,
      fontSize: 13,
      marginTop: 10,
    },
    retryTitle: {
      color: colors.text,
      fontSize: 16,
      fontWeight: "700",
      marginBottom: 8,
    },
    retryText: {
      color: colors.muted,
      fontSize: 13,
      textAlign: "center",
      marginBottom: 16,
      paddingHorizontal: 24,
    },
    retryButton: {
      backgroundColor: colors.primary,
      borderRadius: 10,
      paddingHorizontal: 20,
      paddingVertical: 12,
    },
    retryButtonText: {
      color: colors.onPrimary,
      fontSize: 13,
      fontWeight: "700",
    },
    tabBar: {
      borderTopColor: colors.border,
      borderTopWidth: 1,
      backgroundColor: colors.surface,
    },
    tabBarContent: {
      flexGrow: 1,
      justifyContent: "space-between",
      alignItems: "center",
      paddingTop: 8,
      paddingBottom: 10,
      paddingHorizontal: 4,
    },
    tab: {
      minWidth: 64,
      paddingHorizontal: 6,
      alignItems: "center",
      gap: 2,
    },
    tabWide: {
      minWidth: 84,
    },
    tabIcon: {
      fontSize: 20,
      fontWeight: "600",
    },
    tabIconActive: {
      fontWeight: "800",
    },
    tabLabel: {
      fontSize: 11.5,
      fontWeight: "600",
    },
    tabLabelActive: {
      fontWeight: "800",
    },
  });
}
