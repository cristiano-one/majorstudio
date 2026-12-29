import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";

import { getAiSummary, type AiSummary, type Me } from "../../api";
import { formatPrice, todayInTenant } from "../../format";
import { useI18n } from "../../I18nProvider";
import { useTheme } from "../../ThemeProvider";
import {
  getBirthdayCredits,
  runBirthdayCredits,
  simulateWhatsApp,
} from "./api";
import {
  birthdayCreditsYear,
  canAccessMajorAdmin,
  formatDateOnly,
  isMajorAdminForbidden,
  mergeBirthdayCredits,
  majorAdminErrorMessage,
  majorIntentLabel,
  majorStatusLabel,
  validateWhatsAppSimulation,
} from "./helpers";
import { translateMajorAdmin, type MajorAdminMessageKey } from "./i18n";
import type {
  BirthdayCredit,
  BirthdayCreditRun,
  WhatsAppSimulationResult,
} from "./types";

type MajorAdminScreenProps = {
  me: Me;
  onBack: () => void;
};

function BackButton({
  onBack,
  label,
}: {
  onBack: () => void;
  label: string;
}) {
  const { colors } = useTheme();
  return (
    <Pressable
      onPress={onBack}
      accessibilityRole="button"
      style={{ marginBottom: 12, alignSelf: "flex-start" }}
    >
      <Text
        style={{ color: colors.primaryText, fontSize: 13, fontWeight: "700" }}
      >
        {label}
      </Text>
    </Pressable>
  );
}

function MetricCard({
  label,
  value,
  note,
}: {
  label: string;
  value: string | number;
  note: string;
}) {
  const { colors, ui } = useTheme();
  return (
    <View style={[ui.card, { flex: 1, minWidth: "45%", marginBottom: 0 }]}>
      <Text style={{ color: colors.muted, fontSize: 9, fontWeight: "700" }}>
        {label}
      </Text>
      <Text
        numberOfLines={1}
        style={{
          color: colors.text,
          fontSize: typeof value === "number" ? 24 : 16,
          fontWeight: "800",
          marginTop: 2,
        }}
      >
        {value}
      </Text>
      <Text style={{ color: colors.muted, fontSize: 9, lineHeight: 13 }}>
        {note}
      </Text>
    </View>
  );
}

export function MajorAdminScreen({ me, onBack }: MajorAdminScreenProps) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const tx = useCallback(
    (key: MajorAdminMessageKey, values?: Record<string, string | number>) =>
      translateMajorAdmin(locale, key, values),
    [locale],
  );
  const allowed = canAccessMajorAdmin(me);
  const today = todayInTenant();
  const year = birthdayCreditsYear(today);
  const [summary, setSummary] = useState<AiSummary | null>(null);
  const [credits, setCredits] = useState<BirthdayCredit[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [simPhone, setSimPhone] = useState("11999999999");
  const [simText, setSimText] = useState("");
  const [simBusy, setSimBusy] = useState(false);
  const [simError, setSimError] = useState<string | null>(null);
  const [simulation, setSimulation] =
    useState<WhatsAppSimulationResult | null>(null);
  const [creditBusy, setCreditBusy] = useState(false);
  const [creditError, setCreditError] = useState<string | null>(null);
  const [runResult, setRunResult] = useState<BirthdayCreditRun | null>(null);

  const load = useCallback(
    async (isRefresh = false) => {
      if (!allowed) {
        setLoading(false);
        return;
      }
      if (isRefresh) setRefreshing(true);
      try {
        const [summaryData, creditData] = await Promise.all([
          getAiSummary(today),
          getBirthdayCredits(year),
        ]);
        setSummary(summaryData);
        setCredits(creditData);
        setError(null);
        setForbidden(false);
      } catch (err) {
        if (isMajorAdminForbidden(err)) {
          setForbidden(true);
          setError(null);
        } else {
          setError(majorAdminErrorMessage(err, locale, "majorAdmin.loadError"));
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [allowed, locale, today, year],
  );

  useEffect(() => {
    // Carga inicial do painel administrativo da MAJOR IA.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  async function handleSimulate() {
    if (simBusy) return;
    setSimError(null);
    const validation = validateWhatsAppSimulation({
      phone: simPhone,
      text: simText,
    });
    if (!validation.valid) {
      setSimError(tx(validation.messageKey));
      return;
    }
    setSimBusy(true);
    setSimulation(null);
    try {
      const result = await simulateWhatsApp({
        phone: validation.phone,
        text: validation.text,
      });
      setSimulation(result);
    } catch (err) {
      if (isMajorAdminForbidden(err)) {
        setForbidden(true);
      } else {
        setSimError(
          majorAdminErrorMessage(err, locale, "majorAdmin.simulator.error"),
        );
      }
    } finally {
      setSimBusy(false);
    }
  }

  async function handleRunCredits() {
    if (creditBusy) return;
    setCreditBusy(true);
    setCreditError(null);
    try {
      const result = await runBirthdayCredits();
      setRunResult(result);
      if (result.credits.length > 0) {
        setCredits((current) => mergeBirthdayCredits(result.credits, current));
      }
    } catch (err) {
      if (isMajorAdminForbidden(err)) {
        setForbidden(true);
      } else {
        setCreditError(
          majorAdminErrorMessage(err, locale, "majorAdmin.credits.error"),
        );
      }
    } finally {
      setCreditBusy(false);
    }
  }

  if (!allowed || forbidden) {
    return (
      <ScrollView style={ui.screen} contentContainerStyle={ui.scroll}>
        <BackButton onBack={onBack} label={tx("majorAdmin.back")} />
        <View style={ui.card}>
          <Text style={{ color: colors.danger, fontSize: 15, fontWeight: "700" }}>
            {tx("majorAdmin.restricted.title")}
          </Text>
          <Text
            style={{
              color: colors.muted,
              fontSize: 12,
              lineHeight: 18,
              marginTop: 6,
            }}
          >
            {tx("majorAdmin.restricted.message")}
          </Text>
        </View>
      </ScrollView>
    );
  }

  return (
    <KeyboardAvoidingView
      style={ui.screen}
      behavior={Platform.OS === "ios" ? "padding" : undefined}
    >
      <ScrollView
        style={ui.screen}
        contentContainerStyle={ui.scroll}
        keyboardShouldPersistTaps="handled"
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void load(true)}
            tintColor={colors.primaryText}
          />
        }
      >
        <BackButton onBack={onBack} label={tx("majorAdmin.back")} />
        <View style={ui.header}>
          <View style={{ flex: 1 }}>
            <Text style={ui.title}>{tx("majorAdmin.title")}</Text>
            <Text style={ui.subtitle}>{tx("majorAdmin.subtitle")}</Text>
          </View>
          <View
            style={{
              backgroundColor: colors.primarySoft,
              borderRadius: 999,
              paddingHorizontal: 10,
              paddingVertical: 5,
            }}
          >
            <Text
              style={{
                color: colors.primaryText,
                fontSize: 10,
                fontWeight: "700",
              }}
            >
              {tx("majorAdmin.badge")}
            </Text>
          </View>
        </View>

        {error ? (
          <>
            <Text style={ui.error}>{error}</Text>
            {!summary ? (
              <Pressable
                onPress={() => {
                  setLoading(true);
                  void load();
                }}
                accessibilityRole="button"
                style={[
                  ui.buttonGhost,
                  { alignSelf: "flex-start", marginTop: 8, marginBottom: 8 },
                ]}
              >
                <Text style={ui.buttonGhostText}>
                  {tx("majorAdmin.retry")}
                </Text>
              </Pressable>
            ) : null}
          </>
        ) : null}

        {loading ? (
          <ActivityIndicator
            style={{ marginVertical: 24 }}
            color={colors.primaryText}
          />
        ) : error && !summary ? null : (
          <>
            <Text style={ui.sectionTitle}>
              {tx("majorAdmin.summary.title")}
            </Text>
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 16,
              }}
            >
              <MetricCard
                label={tx("majorAdmin.summary.agentLabel")}
                value={summary?.agent_name ?? "Major"}
                note={tx("majorAdmin.summary.agentNote")}
              />
              <MetricCard
                label={tx("majorAdmin.summary.openLabel")}
                value={summary?.open_conversations ?? "—"}
                note={tx("majorAdmin.summary.openNote")}
              />
              <MetricCard
                label={tx("majorAdmin.summary.humanLabel")}
                value={summary?.human_conversations ?? "—"}
                note={tx("majorAdmin.summary.humanNote")}
              />
              <MetricCard
                label={tx("majorAdmin.summary.approvalsLabel")}
                value={summary?.approvals_pending ?? "—"}
                note={tx("majorAdmin.summary.approvalsNote")}
              />
              <MetricCard
                label={tx("majorAdmin.summary.messagesLabel")}
                value={summary?.messages_today ?? "—"}
                note={tx("majorAdmin.summary.messagesNote", {
                  count: summary?.appointments_today ?? 0,
                })}
              />
            </View>

            <Text style={ui.sectionTitle}>
              {tx("majorAdmin.simulator.title")}
            </Text>
            <View style={ui.card}>
              <View style={ui.spaceBetween}>
                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    lineHeight: 16,
                    flex: 1,
                  }}
                >
                  {tx("majorAdmin.simulator.subtitle")}
                </Text>
                <Text
                  style={{
                    backgroundColor: colors.primarySoft,
                    color: colors.primaryText,
                    borderRadius: 999,
                    paddingHorizontal: 8,
                    paddingVertical: 3,
                    fontSize: 9,
                    fontWeight: "700",
                    overflow: "hidden",
                  }}
                >
                  {tx("majorAdmin.simulator.mock")}
                </Text>
              </View>

              <Text style={[ui.label, { marginTop: 12 }]}>
                {tx("majorAdmin.simulator.phoneLabel")}
              </Text>
              <TextInput
                style={ui.input}
                value={simPhone}
                onChangeText={setSimPhone}
                placeholder={tx("majorAdmin.simulator.phonePlaceholder")}
                placeholderTextColor={colors.placeholder}
                keyboardType="phone-pad"
                autoCapitalize="none"
                autoCorrect={false}
                maxLength={20}
                editable={!simBusy}
                accessibilityLabel={tx("majorAdmin.simulator.phoneLabel")}
              />

              <Text style={ui.label}>
                {tx("majorAdmin.simulator.messageLabel")}
              </Text>
              <TextInput
                style={[ui.input, { minHeight: 84, textAlignVertical: "top" }]}
                value={simText}
                onChangeText={setSimText}
                placeholder={tx("majorAdmin.simulator.messagePlaceholder")}
                placeholderTextColor={colors.placeholder}
                multiline
                maxLength={2000}
                editable={!simBusy}
                accessibilityLabel={tx("majorAdmin.simulator.messageLabel")}
              />

              {simError ? (
                <Text style={[ui.error, { marginBottom: 12 }]}>
                  {simError}
                </Text>
              ) : null}

              <Pressable
                onPress={() => void handleSimulate()}
                disabled={simBusy}
                accessibilityRole="button"
                style={[ui.button, simBusy ? ui.buttonDisabled : null]}
              >
                <Text style={ui.buttonText}>
                  {simBusy
                    ? tx("majorAdmin.simulator.sending")
                    : tx("majorAdmin.simulator.send")}
                </Text>
              </Pressable>

              {simulation ? (
                <View
                  style={{
                    marginTop: 12,
                    backgroundColor: colors.primarySoft,
                    borderColor: colors.primaryBorder,
                    borderWidth: 1,
                    borderRadius: 12,
                    padding: 12,
                  }}
                >
                  <View style={ui.spaceBetween}>
                    <Text
                      style={{
                        color: colors.primaryText,
                        fontSize: 11,
                        fontWeight: "700",
                        flex: 1,
                      }}
                    >
                      {tx("majorAdmin.simulator.replyTitle")} ·{" "}
                      {majorIntentLabel(simulation.intent, locale)}
                    </Text>
                    <Text
                      style={{
                        backgroundColor: colors.surface,
                        color: colors.muted,
                        borderRadius: 999,
                        paddingHorizontal: 8,
                        paddingVertical: 3,
                        fontSize: 9,
                        fontWeight: "700",
                        overflow: "hidden",
                      }}
                    >
                      {majorStatusLabel(simulation.status, locale)}
                    </Text>
                  </View>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 13,
                      lineHeight: 19,
                      marginTop: 8,
                    }}
                  >
                    {simulation.reply}
                  </Text>
                </View>
              ) : (
                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    lineHeight: 16,
                    marginTop: 10,
                  }}
                >
                  {tx("majorAdmin.simulator.hint")}
                </Text>
              )}
            </View>

            <View
              style={[
                ui.spaceBetween,
                { marginBottom: 8, marginTop: 6 },
              ]}
            >
              <Text
                style={[ui.sectionTitle, { marginBottom: 0, flex: 1 }]}
              >
                {tx("majorAdmin.credits.title")}
              </Text>
              <Pressable
                onPress={() => void handleRunCredits()}
                disabled={creditBusy}
                accessibilityRole="button"
                style={[
                  ui.buttonGhost,
                  { borderColor: colors.primaryBorder },
                  creditBusy ? ui.buttonDisabled : null,
                ]}
              >
                <Text
                  style={[
                    ui.buttonGhostText,
                    { color: colors.primaryText },
                  ]}
                >
                  {creditBusy
                    ? tx("majorAdmin.credits.running")
                    : tx("majorAdmin.credits.run")}
                </Text>
              </Pressable>
            </View>
            <View style={ui.card}>
              <Text
                style={{
                  color: colors.muted,
                  fontSize: 11,
                  lineHeight: 16,
                }}
              >
                {tx("majorAdmin.credits.subtitle")}
              </Text>

              {creditError ? (
                <Text style={ui.error}>{creditError}</Text>
              ) : null}

              {runResult ? (
                <View
                  style={{
                    marginTop: 12,
                    backgroundColor:
                      runResult.created > 0
                        ? colors.successSoft
                        : colors.neutralSoft,
                    borderColor:
                      runResult.created > 0
                        ? colors.successBorder
                        : colors.border,
                    borderWidth: 1,
                    borderRadius: 10,
                    padding: 10,
                  }}
                >
                  <Text
                    style={{
                      color:
                        runResult.created > 0
                          ? colors.success
                          : colors.muted,
                      fontSize: 12,
                      fontWeight: "700",
                      lineHeight: 18,
                    }}
                  >
                    {runResult.created > 0
                      ? tx("majorAdmin.credits.created", {
                          count: runResult.created,
                          amount: formatPrice(runResult.total_amount),
                        })
                      : tx("majorAdmin.credits.noneNew")}
                  </Text>
                </View>
              ) : null}

              <View style={{ marginTop: 12 }}>
                {credits.length === 0 ? (
                  <Text style={ui.empty}>
                    {tx("majorAdmin.credits.empty")}
                  </Text>
                ) : (
                  credits.map((credit, index) => (
                    <View
                      key={credit.id}
                      style={{
                        borderTopColor: colors.divider,
                        borderTopWidth: index === 0 ? 0 : 1,
                        paddingTop: index === 0 ? 0 : 10,
                        paddingBottom: 10,
                        flexDirection: "row",
                        alignItems: "flex-start",
                        justifyContent: "space-between",
                        gap: 10,
                      }}
                    >
                      <View style={{ flex: 1 }}>
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 13,
                            fontWeight: "700",
                          }}
                        >
                          {credit.client_name}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 10,
                            lineHeight: 15,
                            marginTop: 2,
                          }}
                        >
                          {tx("majorAdmin.credits.validUntil", {
                            date: formatDateOnly(credit.expires_at, locale),
                            used: formatPrice(credit.used_amount),
                          })}
                        </Text>
                      </View>
                      <Text
                        style={{
                          backgroundColor: colors.primarySoft,
                          color: colors.primaryText,
                          borderRadius: 999,
                          paddingHorizontal: 8,
                          paddingVertical: 3,
                          fontSize: 10,
                          fontWeight: "700",
                          overflow: "hidden",
                        }}
                      >
                        {formatPrice(credit.amount)}
                      </Text>
                    </View>
                  ))
                )}
              </View>
            </View>
          </>
        )}
      </ScrollView>
    </KeyboardAvoidingView>
  );
}
