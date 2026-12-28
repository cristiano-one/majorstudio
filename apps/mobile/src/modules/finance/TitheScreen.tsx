import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";

import {
  getTenantSettings,
  type Me,
} from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { monthLabel, monthRange, shiftMonth } from "../../finance";
import { formatDateLabel, formatPrice, todayInTenant } from "../../format";
import { useI18n } from "../../I18nProvider";
import { useTheme } from "../../ThemeProvider";
import {
  createTitheDelivery,
  deleteTitheDelivery,
  getTitheSummary,
} from "./specializedApi";
import {
  canManagePayroll,
  isTitheModuleEnabled,
  validateTitheForm,
} from "./specializedHelpers";
import { specializedText } from "./specializedMessages";
import type { TitheDelivery, TitheSummary } from "./specializedTypes";

export function TitheScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const owner = canManagePayroll(me);
  const [anchor, setAnchor] = useState(() => todayInTenant());
  const period = useMemo(() => monthRange(anchor), [anchor]);
  const [summary, setSummary] = useState<TitheSummary | null>(null);
  const [moduleEnabled, setModuleEnabled] = useState<boolean | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [competenceDate, setCompetenceDate] = useState(() => todayInTenant());
  const [titheInput, setTitheInput] = useState("0.00");
  const [offeringInput, setOfferingInput] = useState("0.00");
  const [note, setNote] = useState("");

  const text = useCallback(
    (
      key: Parameters<typeof specializedText>[1],
      values?: Record<string, string | number>,
    ) => specializedText(locale, key, values),
    [locale],
  );

  const load = useCallback(
    async (isRefresh = false) => {
      if (!owner) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const settings = await getTenantSettings();
        const enabled = isTitheModuleEnabled(settings);
        setModuleEnabled(enabled);
        if (!enabled) {
          setSummary(null);
          setError(null);
          setForbidden(false);
          return;
        }
        const data = await getTitheSummary(period.fromDate, period.toDate);
        setSummary(data);
        setTitheInput(data.pending_tithe);
        setOfferingInput(data.pending_offering);
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setSummary(null);
        } else {
          setError(
            friendlyApiError(err, text("tithe.loadError"), {
              403: text("common.ownerOnly"),
            }),
          );
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [owner, period.fromDate, period.toDate, text],
  );

  useEffect(() => {
    if (!owner) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLoading(false);
      return;
    }
    void load();
  }, [load, owner]);

  async function handleSubmit() {
    setError(null);
    setNotice(null);
    const validation = validateTitheForm({
      competenceDate,
      titheInput,
      offeringInput,
      note,
    });
    if (!validation.ok) {
      setError(text(validation.error));
      return;
    }
    setSaving(true);
    try {
      await createTitheDelivery({
        competence_date: validation.value.competenceDate,
        tithe_amount: validation.value.titheAmount,
        offering_amount: validation.value.offeringAmount,
        note: validation.value.note,
      });
      setNote("");
      await load();
      setNotice(text("tithe.deliveryRecorded"));
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
      } else {
        setError(
          friendlyApiError(err, text("tithe.saveError"), {
            403: text("common.ownerOnly"),
          }),
        );
      }
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(delivery: TitheDelivery) {
    setError(null);
    setNotice(null);
    setDeletingId(delivery.id);
    try {
      await deleteTitheDelivery(delivery.id);
      await load();
      setNotice(text("tithe.deletedNotice"));
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
      } else {
        setError(
          friendlyApiError(err, text("tithe.deleteError"), {
            403: text("common.ownerOnly"),
          }),
        );
      }
    } finally {
      setDeletingId(null);
    }
  }

  function confirmDelete(delivery: TitheDelivery) {
    Alert.alert(
      text("tithe.confirmDeleteTitle"),
      text("tithe.confirmDelete"),
      [
        { text: text("common.cancel"), style: "cancel" },
        {
          text: text("common.delete"),
          style: "destructive",
          onPress: () => void handleDelete(delivery),
        },
      ],
    );
  }

  if (!owner || forbidden) {
    return (
      <ScrollView style={ui.screen} contentContainerStyle={ui.scroll}>
        <View style={ui.header}>
          <View style={{ flex: 1 }}>
            <Pressable onPress={onBack}>
              <Text
                style={{
                  color: colors.primaryText,
                  fontSize: 12,
                  fontWeight: "700",
                }}
              >
                {text("back")}
              </Text>
            </Pressable>
            <Text style={ui.title}>{text("tithe.title")}</Text>
          </View>
        </View>
        <Text style={ui.empty}>{text("common.ownerOnly")}</Text>
      </ScrollView>
    );
  }

  const dre = summary?.dre;
  const disabled = moduleEnabled === false || (dre && !dre.tithe_enabled);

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
          <Pressable onPress={onBack}>
            <Text
              style={{
                color: colors.primaryText,
                fontSize: 12,
                fontWeight: "700",
              }}
            >
              {text("back")}
            </Text>
          </Pressable>
          <Text style={ui.title}>{text("tithe.title")}</Text>
          <Text style={ui.subtitle}>{text("tithe.subtitle")}</Text>
        </View>
      </View>

      {error ? <Text style={ui.error}>{error}</Text> : null}
      {notice ? (
        <Text
          style={{ color: colors.success, fontSize: 12, marginVertical: 8 }}
        >
          {notice}
        </Text>
      ) : null}

      {loading && moduleEnabled === null ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : disabled ? (
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>{text("tithe.disabledTitle")}</Text>
          <Text style={ui.subtitle}>{text("tithe.disabledDescription")}</Text>
          <Pressable
            style={[ui.buttonGhost, { marginTop: 12 }]}
            onPress={() => void load(true)}
          >
            <Text style={ui.buttonGhostText}>{text("common.refresh")}</Text>
          </Pressable>
        </View>
      ) : loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : summary && dre ? (
        <>
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              gap: 8,
              marginBottom: 14,
            }}
          >
            <Pressable
              style={ui.buttonGhost}
              onPress={() => setAnchor(shiftMonth(anchor, -1))}
            >
              <Text style={ui.buttonGhostText}>←</Text>
            </Pressable>
            <View style={[ui.buttonGhost, { flex: 1 }]}>
              <Text style={ui.buttonGhostText}>
                {monthLabel(anchor, locale)}
              </Text>
            </View>
            <Pressable
              style={ui.buttonGhost}
              onPress={() => setAnchor(shiftMonth(anchor, 1))}
            >
              <Text style={ui.buttonGhostText}>→</Text>
            </Pressable>
          </View>

          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 14,
            }}
          >
            <SummaryCard
              label={text("tithe.netProfit")}
              value={formatPrice(dre.net_profit)}
              note={text("tithe.titheBaseNote", {
                percentage: dre.tithe_percentage,
              })}
              tone={colors.text}
            />
            <SummaryCard
              label={text("tithe.titheProvision")}
              value={formatPrice(dre.tithe_amount)}
              note={text("tithe.delivered", {
                amount: formatPrice(summary.delivered_tithe),
              })}
              tone={colors.primaryText}
            />
            <SummaryCard
              label={text("tithe.offeringProvision")}
              value={formatPrice(dre.offering_amount)}
              note={text("tithe.delivered", {
                amount: formatPrice(summary.delivered_offering),
              })}
              tone={colors.primaryText}
            />
            <SummaryCard
              label={text("tithe.pending")}
              value={`${formatPrice(summary.pending_tithe)} + ${formatPrice(
                summary.pending_offering,
              )}`}
              note={text("tithe.pendingNote")}
              tone={colors.warning}
            />
          </View>

          <View style={ui.card}>
            <Text style={ui.sectionTitle}>{text("tithe.dreLinkTitle")}</Text>
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                lineHeight: 16,
                marginBottom: 8,
              }}
            >
              {text("tithe.dreLinkNote")}
            </Text>
            <InfoRow
              label={text("tithe.netProfitDre")}
              value={formatPrice(dre.net_profit)}
            />
            <InfoRow
              label={text("tithe.tithePercentage")}
              value={`${dre.tithe_percentage}%`}
            />
            <InfoRow
              label={text("tithe.titheAmountDre")}
              value={formatPrice(dre.tithe_amount)}
            />
            <InfoRow
              label={text("tithe.offeringAmountDre")}
              value={formatPrice(dre.offering_amount)}
            />
            <InfoRow
              label={text("tithe.afterTitheAndOffering")}
              value={formatPrice(dre.after_tithe_and_offering)}
              strong
            />
          </View>

          <View style={ui.spaceBetween}>
            <Text style={ui.sectionTitle}>{text("tithe.deliveries")}</Text>
            <Text style={{ color: colors.muted, fontSize: 11 }}>
              {text("tithe.deliveriesCount", {
                count: summary.deliveries.length,
              })}
            </Text>
          </View>

          {summary.deliveries.length === 0 ? (
            <Text style={[ui.empty, { marginBottom: 14 }]}>
              {text("tithe.noDeliveries")}
            </Text>
          ) : (
            summary.deliveries.map((delivery) => (
              <View key={delivery.id} style={ui.card}>
                <View style={ui.spaceBetween}>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 13,
                        fontWeight: "700",
                      }}
                    >
                      {formatDateLabel(delivery.competence_date)}
                    </Text>
                    <Text
                      style={{
                        color: colors.muted,
                        fontSize: 11,
                        marginTop: 3,
                      }}
                    >
                      {text("tithe.titheLabel", {
                        amount: formatPrice(delivery.tithe_amount),
                      })}
                      {" · "}
                      {text("tithe.offeringLabel", {
                        amount: formatPrice(delivery.offering_amount),
                      })}
                    </Text>
                    {delivery.note ? (
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 12,
                          marginTop: 4,
                        }}
                      >
                        {delivery.note}
                      </Text>
                    ) : null}
                  </View>
                  <Pressable
                    disabled={deletingId !== null}
                    style={ui.buttonGhost}
                    onPress={() => confirmDelete(delivery)}
                  >
                    <Text
                      style={[
                        ui.buttonGhostText,
                        { color: colors.danger },
                      ]}
                    >
                      {deletingId === delivery.id
                        ? text("common.saving")
                        : text("common.delete")}
                    </Text>
                  </Pressable>
                </View>
              </View>
            ))
          )}

          <View style={ui.card}>
            <Text style={ui.sectionTitle}>
              {text("tithe.registerTitle")}
            </Text>
            <Text style={ui.label}>{text("tithe.competence")}</Text>
            <TextInput
              style={ui.input}
              value={competenceDate}
              onChangeText={setCompetenceDate}
              autoCapitalize="none"
              placeholder={text("payroll.datePlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            <Text style={ui.label}>{text("tithe.titheValue")}</Text>
            <TextInput
              style={ui.input}
              value={titheInput}
              onChangeText={setTitheInput}
              keyboardType="decimal-pad"
              placeholder={text("common.moneyPlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            <Text style={ui.label}>{text("tithe.offeringValue")}</Text>
            <TextInput
              style={ui.input}
              value={offeringInput}
              onChangeText={setOfferingInput}
              keyboardType="decimal-pad"
              placeholder={text("common.moneyPlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            <Text style={ui.label}>{text("tithe.note")}</Text>
            <TextInput
              style={ui.input}
              value={note}
              onChangeText={setNote}
              placeholder={text("tithe.notePlaceholder")}
              placeholderTextColor={colors.placeholder}
              maxLength={2000}
            />
            <Pressable
              disabled={saving}
              onPress={() => void handleSubmit()}
              style={[ui.button, saving ? ui.buttonDisabled : null]}
            >
              <Text style={ui.buttonText}>
                {saving
                  ? text("tithe.registering")
                  : text("tithe.register")}
              </Text>
            </Pressable>
          </View>
        </>
      ) : null}
    </ScrollView>
  );
}

function SummaryCard({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note?: string;
  tone: string;
}) {
  const { colors, ui } = useTheme();
  return (
    <View style={[ui.card, { flex: 1, minWidth: "45%", marginBottom: 0 }]}>
      <Text
        style={{
          color: colors.muted,
          fontSize: 9,
          fontWeight: "700",
        }}
      >
        {label.toUpperCase()}
      </Text>
      <Text
        style={{
          color: tone,
          fontSize: 17,
          fontWeight: "800",
          marginTop: 2,
        }}
      >
        {value}
      </Text>
      {note ? (
        <Text style={{ color: colors.muted, fontSize: 10, marginTop: 2 }}>
          {note}
        </Text>
      ) : null}
    </View>
  );
}

function InfoRow({
  label,
  value,
  strong,
}: {
  label: string;
  value: string;
  strong?: boolean;
}) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        flexDirection: "row",
        alignItems: "center",
        justifyContent: "space-between",
        gap: 10,
        paddingVertical: 5,
        borderBottomColor: colors.divider,
        borderBottomWidth: 1,
      }}
    >
      <Text style={{ color: colors.muted, fontSize: 11, flex: 1 }}>
        {label}
      </Text>
      <Text
        style={{
          color: strong ? colors.primaryText : colors.text,
          fontSize: strong ? 13 : 12,
          fontWeight: "700",
        }}
      >
        {value}
      </Text>
    </View>
  );
}
