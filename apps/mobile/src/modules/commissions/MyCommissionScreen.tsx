import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";

import {
  getCommission,
  getMyCommission,
  type Commission,
  type CommissionSummary,
  type Me,
} from "../../api";
import { friendlyApiError } from "../../errors";
import { monthLabel, monthRange, shiftMonth } from "../../finance";
import { formatPrice, todayInTenant } from "../../format";
import { useI18n } from "../../I18nProvider";
import { useTheme } from "../../ThemeProvider";
import {
  commissionPercentageLabel,
  myCommissionBaseLine,
  myCommissionEmploymentTag,
  myCommissionItemCounts,
  myCommissionProductsLine,
  primaryCommissionItem,
} from "./helpers";
import { managementText } from "./messages";

function StatCard({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: string;
  note: string;
  tone?: string;
}) {
  const { colors, ui } = useTheme();
  return (
    <View style={[ui.card, { flex: 1, minWidth: "45%", marginBottom: 0 }]}>
      <Text style={{ color: colors.muted, fontSize: 9, fontWeight: "700" }}>
        {label.toUpperCase()}
      </Text>
      <Text
        style={{
          color: tone ?? colors.text,
          fontSize: 17,
          fontWeight: "800",
          marginTop: 2,
        }}
      >
        {value}
      </Text>
      <Text
        style={{
          color: colors.muted,
          fontSize: 10,
          lineHeight: 14,
          marginTop: 3,
        }}
      >
        {note}
      </Text>
    </View>
  );
}

export function MyCommissionScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const mt = useCallback(
    (key: string, vars?: Record<string, string | number>) =>
      managementText(locale, key, vars),
    [locale],
  );
  const [anchor, setAnchor] = useState(todayInTenant());
  const period = useMemo(() => monthRange(anchor), [anchor]);
  const [summary, setSummary] = useState<CommissionSummary | null>(null);
  const [rule, setRule] = useState<Commission | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (isRefresh = false) => {
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const [summaryData, ruleData] = await Promise.all([
          getMyCommission(period.fromDate, period.toDate),
          getCommission(),
        ]);
        setSummary(summaryData);
        setRule(ruleData);
        setError(null);
      } catch (err) {
        setError(
          friendlyApiError(err, mt("myCommission.loadError"), {
            403: mt("management.restricted"),
          }),
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [mt, period.fromDate, period.toDate],
  );

  useEffect(() => {
    // Carrega a comissão do mês selecionado.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const item = primaryCommissionItem(summary);
  const summaryItems = summary?.items ?? [];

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
          <Pressable onPress={onBack} hitSlop={8}>
            <Text
              style={{
                color: colors.primaryText,
                fontSize: 12,
                fontWeight: "700",
                marginBottom: 6,
              }}
            >
              {mt("management.back")}
            </Text>
          </Pressable>
          <Text style={ui.title}>{mt("myCommission.title")}</Text>
          <Text style={ui.subtitle}>{mt("myCommission.subtitle")}</Text>
          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              marginTop: 2,
            }}
          >
            {me.full_name}
          </Text>
        </View>
      </View>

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

      {error ? <Text style={ui.error}>{error}</Text> : null}

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : (
        <>
          {rule ? (
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 16,
              }}
            >
              <StatCard
                label={mt("myCommission.rule")}
                value={commissionPercentageLabel(rule.commission_percentage)}
                note={`${myCommissionBaseLine(rule, locale)} · ${myCommissionProductsLine(
                  rule,
                  locale,
                )}`}
              />
              <StatCard
                label={mt("myCommission.scheduleSales")}
                value={`${item?.completed_appointments ?? 0} / ${
                  item?.completed_sales ?? 0
                }`}
                note={mt("myCommission.completedInPeriod")}
              />
              <StatCard
                label={mt("myCommission.servedRevenue")}
                value={formatPrice(item?.gross_revenue ?? "0.00")}
                note={mt("myCommission.servedRevenueNote")}
              />
              <StatCard
                label={mt("myCommission.commission")}
                value={formatPrice(summary?.total ?? "0.00")}
                note={mt("myCommission.commissionNote")}
                tone={colors.success}
              />
            </View>
          ) : null}

          <View style={ui.card}>
            <View style={ui.spaceBetween}>
              <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
                {mt("myCommission.detailsTitle")}
              </Text>
              <Text style={{ color: colors.muted, fontSize: 10 }}>
                {period.fromDate} → {period.toDate}
              </Text>
            </View>

            {!item ? (
              <Text style={[ui.empty, { marginTop: 12 }]}>
                {mt("myCommission.empty")}
              </Text>
            ) : (
              <>
                {summaryItems.map((summaryItem) => {
                  const tag = myCommissionEmploymentTag(
                    summaryItem.employment_type,
                    locale,
                  );
                  const isPayout =
                    summaryItem.employment_type === "PARTNER" ||
                    summaryItem.employment_type === "MEI";
                  return (
                    <View
                      key={summaryItem.collaborator_id}
                      style={[
                        ui.spaceBetween,
                        {
                          marginTop: 12,
                          paddingTop: 12,
                          borderTopColor: colors.divider,
                          borderTopWidth: 1,
                        },
                      ]}
                    >
                      <View style={{ flex: 1 }}>
                        <View
                          style={{
                            flexDirection: "row",
                            alignItems: "center",
                            flexWrap: "wrap",
                            gap: 6,
                          }}
                        >
                          <Text
                            style={{
                              color: colors.text,
                              fontSize: 13,
                              fontWeight: "700",
                            }}
                          >
                            {summaryItem.collaborator_name}
                          </Text>
                          {tag ? (
                            <Text
                              style={{
                                color: isPayout
                                  ? colors.warning
                                  : colors.muted,
                                backgroundColor: isPayout
                                  ? colors.warningSoft
                                  : colors.neutralSoft,
                                fontSize: 9,
                                fontWeight: "700",
                                paddingHorizontal: 6,
                                paddingVertical: 1,
                                borderRadius: 6,
                                overflow: "hidden",
                              }}
                            >
                              {tag}
                            </Text>
                          ) : null}
                        </View>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 10,
                            marginTop: 3,
                          }}
                        >
                          {myCommissionItemCounts(summaryItem, locale)}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 10,
                            marginTop: 2,
                          }}
                        >
                          {mt("myCommission.grossRevenue", {
                            value: formatPrice(summaryItem.gross_revenue),
                          })}
                        </Text>
                      </View>
                      <Text
                        style={{
                          color: colors.success,
                          fontSize: 14,
                          fontWeight: "800",
                        }}
                      >
                        {formatPrice(summaryItem.commission_amount)}
                      </Text>
                    </View>
                  );
                })}
                <View
                  style={[
                    ui.spaceBetween,
                    {
                      marginTop: 12,
                      paddingTop: 10,
                      borderTopColor: colors.divider,
                      borderTopWidth: 1,
                    },
                  ]}
                >
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 13,
                      fontWeight: "700",
                    }}
                  >
                    {mt("myCommission.total")}
                  </Text>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 14,
                      fontWeight: "800",
                    }}
                  >
                    {formatPrice(summary?.total ?? "0.00")}
                  </Text>
                </View>
              </>
            )}
          </View>

          <Text
            style={{
              color: colors.muted,
              fontSize: 10,
              lineHeight: 15,
              marginTop: 4,
            }}
          >
            {mt("myCommission.footnote")}
          </Text>
        </>
      )}
    </ScrollView>
  );
}
