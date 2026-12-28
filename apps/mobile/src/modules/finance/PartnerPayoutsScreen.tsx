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
  getFinancialAccounts,
  getUsers,
  type FinancialAccount,
  type Me,
  type UserSummary,
} from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { monthLabel, monthRange, shiftMonth, sumMoney } from "../../finance";
import { formatDateLabel, formatPrice, todayInTenant } from "../../format";
import { useI18n } from "../../I18nProvider";
import { useTheme } from "../../ThemeProvider";
import {
  createPayroll,
  deletePayroll,
  getPartnerPayrollSummary,
  getPartnerStatement,
  updatePayroll,
} from "./specializedApi";
import {
  buildPartnerOptions,
  canManagePartnerPayouts,
  validatePartnerPayoutForm,
  validateQuickPay,
} from "./specializedHelpers";
import {
  commissionRuleText,
  employmentTypeLabel,
  payrollKindLabel,
  payrollStatusLabel,
  specializedText,
} from "./specializedMessages";
import type {
  PartnerPayoutItem,
  PartnerStatement,
  PartnerSummaryItem,
  PayrollStatus,
} from "./specializedTypes";

export function PartnerPayoutsScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const allowed = canManagePartnerPayouts(me);
  const [anchor, setAnchor] = useState(() => todayInTenant());
  const period = useMemo(() => monthRange(anchor), [anchor]);
  const [summary, setSummary] = useState<PartnerSummaryItem[]>([]);
  const [users, setUsers] = useState<UserSummary[]>([]);
  const [accounts, setAccounts] = useState<FinancialAccount[]>([]);
  const [selectedUserId, setSelectedUserId] = useState("");
  const [statement, setStatement] = useState<PartnerStatement | null>(null);
  const [statementLoading, setStatementLoading] = useState(false);
  const [statementReloadKey, setStatementReloadKey] = useState(0);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editing, setEditing] = useState<PartnerPayoutItem | null>(null);

  const [partnerId, setPartnerId] = useState("");
  const [description, setDescription] = useState("");
  const [amountInput, setAmountInput] = useState("");
  const [competenceDate, setCompetenceDate] = useState(() => todayInTenant());
  const [status, setStatus] = useState<PayrollStatus>("PENDING");
  const [cashDate, setCashDate] = useState(() => todayInTenant());
  const [accountId, setAccountId] = useState("");

  const [payingId, setPayingId] = useState<string | null>(null);
  const [payDate, setPayDate] = useState(() => todayInTenant());
  const [payAccountId, setPayAccountId] = useState("");

  const text = useCallback(
    (
      key: Parameters<typeof specializedText>[1],
      values?: Record<string, string | number>,
    ) => specializedText(locale, key, values),
    [locale],
  );

  const partnerOptions = useMemo(
    () => buildPartnerOptions(users, summary),
    [summary, users],
  );

  const loadSummary = useCallback(
    async (isRefresh = false) => {
      if (!allowed) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const [summaryData, userData, accountData] = await Promise.all([
          getPartnerPayrollSummary(period.fromDate, period.toDate),
          getUsers(),
          getFinancialAccounts(),
        ]);
        const activeAccounts = accountData.filter((item) => item.is_active);
        setSummary(summaryData);
        setUsers(userData.filter((item) => item.is_active));
        setAccounts(activeAccounts);
        setSelectedUserId((current) =>
          current && summaryData.some((item) => item.user_id === current)
            ? current
            : (summaryData[0]?.user_id ?? ""),
        );
        setPayAccountId((current) =>
          current && activeAccounts.some((item) => item.id === current)
            ? current
            : (activeAccounts[0]?.id ?? ""),
        );
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setSummary([]);
        } else {
          setError(
            friendlyApiError(err, text("partner.loadError"), {
              403: text("common.ownerOnly"),
            }),
          );
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [allowed, period.fromDate, period.toDate, text],
  );

  useEffect(() => {
    if (!allowed) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setLoading(false);
      return;
    }
    void loadSummary();
  }, [allowed, loadSummary]);

  useEffect(() => {
    if (!editing && accounts.length > 0 && !accountId) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setAccountId(accounts[0].id);
    }
  }, [accountId, accounts, editing]);

  useEffect(() => {
    if (!allowed || !selectedUserId) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setStatement(null);
      setStatementLoading(false);
      return;
    }
    let active = true;
    setStatementLoading(true);
    getPartnerStatement(selectedUserId, period.fromDate, period.toDate)
      .then((data) => {
        if (!active) return;
        setStatement(data);
        setError(null);
      })
      .catch((err) => {
        if (!active) return;
        if (isForbiddenError(err)) {
          setForbidden(true);
        } else {
          setError(
            friendlyApiError(err, text("partner.statementLoadError"), {
              403: text("common.ownerOnly"),
            }),
          );
        }
      })
      .finally(() => {
        if (active) setStatementLoading(false);
      });
    return () => {
      active = false;
    };
  }, [
    allowed,
    period.fromDate,
    period.toDate,
    selectedUserId,
    statementReloadKey,
    text,
  ]);

  function resetForm() {
    setEditing(null);
    setPartnerId("");
    setDescription("");
    setAmountInput("");
    setCompetenceDate(todayInTenant());
    setStatus("PENDING");
    setCashDate(todayInTenant());
    setAccountId(accounts[0]?.id ?? "");
    setError(null);
  }

  function startEdit(payout: PartnerPayoutItem) {
    setEditing(payout);
    setPartnerId(selectedUserId);
    setDescription(payout.description);
    setAmountInput(payout.amount);
    setCompetenceDate(payout.competence_date);
    setStatus(payout.status);
    setCashDate(payout.cash_date ?? todayInTenant());
    setAccountId(
      payout.status === "PAID" ? "" : (accounts[0]?.id ?? ""),
    );
    setPayingId(null);
    setError(null);
    setNotice(null);
  }

  async function refreshAll(isRefresh = false) {
    await loadSummary(isRefresh);
    setStatementReloadKey((current) => current + 1);
  }

  function selectPartner(id: string) {
    setSelectedUserId(id);
    setStatementReloadKey((current) => current + 1);
    setError(null);
    setNotice(null);
  }

  async function handleSave() {
    setError(null);
    setNotice(null);
    const validation = validatePartnerPayoutForm({
      editingId: editing?.id ?? null,
      editingStatus: editing?.status ?? null,
      partnerId: editing ? selectedUserId : partnerId,
      description,
      amountInput,
      competenceDate,
      status,
      cashDate,
      accountId,
    });
    if (!validation.ok) {
      setError(text(validation.error));
      return;
    }
    const data = validation.value;
    const targetUserId = editing ? selectedUserId : data.partnerId;
    setSaving(true);
    try {
      if (editing) {
        await updatePayroll(editing.id, {
          kind: "PARTNER_PAYOUT",
          description: data.description,
          amount: data.amount,
          competence_date: data.competenceDate,
          status: data.status,
          cash_date: data.cashDate,
          ...(data.accountId ? { account_id: data.accountId } : {}),
        });
      } else {
        await createPayroll({
          user_id: data.partnerId,
          kind: "PARTNER_PAYOUT",
          description: data.description,
          amount: data.amount,
          competence_date: data.competenceDate,
          status: data.status,
          cash_date: data.cashDate,
          account_id: data.accountId,
        });
      }
      resetForm();
      await loadSummary();
      setSelectedUserId(targetUserId);
      setStatementReloadKey((current) => current + 1);
      setNotice(text("partner.savedNotice"));
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
      } else {
        setError(
          friendlyApiError(err, text("partner.saveError"), {
            403: text("common.ownerOnly"),
          }),
        );
      }
    } finally {
      setSaving(false);
    }
  }

  function startPaying(payout: PartnerPayoutItem) {
    setPayingId(payout.id);
    setPayDate(todayInTenant());
    setPayAccountId(accounts[0]?.id ?? "");
    setError(null);
    setNotice(null);
  }

  async function handleQuickPay(payout: PartnerPayoutItem) {
    setError(null);
    setNotice(null);
    const validation = validateQuickPay({
      cashDate: payDate,
      accountId: payAccountId,
    });
    if (!validation.ok) {
      setError(text(validation.error));
      return;
    }
    setSaving(true);
    try {
      await updatePayroll(payout.id, {
        status: "PAID",
        cash_date: validation.value.cashDate,
        account_id: validation.value.accountId,
      });
      setPayingId(null);
      if (editing?.id === payout.id) resetForm();
      await loadSummary();
      setStatementReloadKey((current) => current + 1);
      setNotice(text("partner.paidNotice"));
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
      } else {
        setError(
          friendlyApiError(err, text("partner.saveError"), {
            403: text("common.ownerOnly"),
          }),
        );
      }
    } finally {
      setSaving(false);
    }
  }

  async function handleDelete(payout: PartnerPayoutItem) {
    setError(null);
    setNotice(null);
    try {
      await deletePayroll(payout.id);
      if (editing?.id === payout.id) resetForm();
      if (payingId === payout.id) setPayingId(null);
      await loadSummary();
      setStatementReloadKey((current) => current + 1);
      setNotice(text("partner.deletedNotice"));
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
      } else {
        setError(
          friendlyApiError(err, text("partner.deleteError"), {
            403: text("common.ownerOnly"),
          }),
        );
      }
    }
  }

  function confirmDelete(payout: PartnerPayoutItem) {
    Alert.alert(
      text("partner.confirmDeleteTitle"),
      text("partner.confirmDelete", { description: payout.description }),
      [
        { text: text("common.cancel"), style: "cancel" },
        {
          text: text("common.delete"),
          style: "destructive",
          onPress: () => void handleDelete(payout),
        },
      ],
    );
  }

  if (!allowed || forbidden) {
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
            <Text style={ui.title}>{text("partner.title")}</Text>
          </View>
        </View>
        <Text style={ui.empty}>{text("common.ownerOnly")}</Text>
      </ScrollView>
    );
  }

  const totalAccrued = sumMoney(
    summary.map((item) => item.commission_accrued),
  );
  const totalPaid = sumMoney(summary.map((item) => item.payouts_paid));
  const totalPending = sumMoney(summary.map((item) => item.payouts_pending));
  const selectedPartnerName =
    partnerOptions.find((option) => option.id === partnerId)?.full_name ??
    statement?.partner.full_name ??
    "—";

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void refreshAll(true)}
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
          <Text style={ui.title}>{text("partner.title")}</Text>
          <Text style={ui.subtitle}>{text("partner.subtitle")}</Text>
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

      <View
        style={{
          flexDirection: "row",
          flexWrap: "wrap",
          gap: 8,
          marginBottom: 14,
        }}
      >
        <SummaryCard
          label={text("partner.commissionAccrued")}
          value={formatPrice(totalAccrued)}
          tone={colors.primaryText}
        />
        <SummaryCard
          label={text("partner.payoutsPaid")}
          value={formatPrice(totalPaid)}
          tone={colors.success}
        />
        <SummaryCard
          label={text("partner.payoutsPending")}
          value={formatPrice(totalPending)}
          tone={colors.warning}
        />
      </View>

      {error ? <Text style={ui.error}>{error}</Text> : null}
      {notice ? (
        <Text
          style={{ color: colors.success, fontSize: 12, marginVertical: 8 }}
        >
          {notice}
        </Text>
      ) : null}

      <View style={ui.spaceBetween}>
        <Text style={ui.sectionTitle}>{text("partner.summaryTitle")}</Text>
        <Text style={{ color: colors.muted, fontSize: 11 }}>
          {text("partner.summaryCount", { count: summary.length })}
        </Text>
      </View>

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : summary.length === 0 ? (
        <Text style={[ui.empty, { marginBottom: 14 }]}>
          {text("partner.empty")}
        </Text>
      ) : (
        summary.map((item) => {
          const selected = selectedUserId === item.user_id;
          return (
            <View
              key={item.user_id}
              style={[
                ui.card,
                selected
                  ? {
                      borderColor: colors.primary,
                      backgroundColor: colors.primarySoft,
                    }
                  : null,
              ]}
            >
              <View style={ui.spaceBetween}>
                <View style={{ flex: 1 }}>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 14,
                      fontWeight: "700",
                    }}
                  >
                    {item.full_name}
                  </Text>
                  <Text
                    style={{ color: colors.muted, fontSize: 10, marginTop: 2 }}
                  >
                    {employmentTypeLabel(item.employment_type, locale)}
                    {" · "}
                    {commissionRuleText(item, locale)}
                  </Text>
                </View>
                <Pressable
                  style={[
                    ui.buttonGhost,
                    selected
                      ? {
                          borderColor: colors.primary,
                          backgroundColor: colors.primarySoft,
                        }
                      : null,
                  ]}
                  onPress={() => selectPartner(item.user_id)}
                >
                  <Text
                    style={[
                      ui.buttonGhostText,
                      selected ? { color: colors.primaryText } : null,
                    ]}
                  >
                    {text("partner.viewStatement")}
                  </Text>
                </Pressable>
              </View>

              <View
                style={{
                  flexDirection: "row",
                  flexWrap: "wrap",
                  gap: 8,
                  marginTop: 10,
                }}
              >
                <MetricItem
                  label={text("partner.appointments")}
                  value={String(item.completed_appointments)}
                />
                <MetricItem
                  label={text("partner.sales")}
                  value={String(item.completed_sales)}
                />
                <MetricItem
                  label={text("partner.grossRevenue")}
                  value={formatPrice(item.gross_revenue)}
                />
                <MetricItem
                  label={text("partner.commissionAccrued")}
                  value={formatPrice(item.commission_accrued)}
                  tone={colors.primaryText}
                />
                <MetricItem
                  label={text("partner.payoutsPaid")}
                  value={formatPrice(item.payouts_paid)}
                  tone={colors.success}
                />
                <MetricItem
                  label={text("partner.payoutsPending")}
                  value={formatPrice(item.payouts_pending)}
                  tone={colors.warning}
                />
                <MetricItem
                  label={text("partner.balance")}
                  value={formatPrice(item.balance)}
                  tone={colors.text}
                />
              </View>
            </View>
          );
        })
      )}

      <Text style={ui.sectionTitle}>
        {statement
          ? text("partner.statementTitle", {
              name: statement.partner.full_name,
            })
          : text("partner.statementHeading")}
      </Text>

      {!selectedUserId ? (
        <Text style={[ui.empty, { marginBottom: 14 }]}>
          {text("partner.statementEmpty")}
        </Text>
      ) : statementLoading ? (
        <View style={{ marginBottom: 14 }}>
          <ActivityIndicator color={colors.primaryText} />
          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              textAlign: "center",
              marginTop: 6,
            }}
          >
            {text("partner.statementLoading")}
          </Text>
        </View>
      ) : !statement ? (
        <Text style={[ui.empty, { marginBottom: 14 }]}>
          {text("partner.statementEmpty")}
        </Text>
      ) : (
        <>
          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              marginBottom: 10,
            }}
          >
            {employmentTypeLabel(statement.partner.employment_type, locale)}
            {" · "}
            {commissionRuleText(statement.partner, locale)}
          </Text>
          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 14,
            }}
          >
            <SummaryCard
              label={text("partner.appointmentsSales")}
              value={`${statement.completed_appointments} / ${statement.completed_sales}`}
              tone={colors.text}
            />
            <SummaryCard
              label={text("partner.grossRevenue")}
              value={formatPrice(statement.gross_revenue)}
              tone={colors.text}
            />
            <SummaryCard
              label={text("partner.commissionAccrued")}
              value={formatPrice(statement.commission_accrued)}
              tone={colors.primaryText}
            />
            <SummaryCard
              label={text("partner.payoutsPaid")}
              value={formatPrice(statement.payouts_paid)}
              tone={colors.success}
            />
            <SummaryCard
              label={text("partner.payoutsPending")}
              value={formatPrice(statement.payouts_pending)}
              tone={colors.warning}
            />
            <SummaryCard
              label={text("partner.balance")}
              value={formatPrice(statement.balance)}
              tone={colors.text}
            />
          </View>

          <View style={ui.spaceBetween}>
            <Text style={ui.sectionTitle}>
              {text("partner.payoutsTitle")}
            </Text>
            <Text style={{ color: colors.muted, fontSize: 11 }}>
              {text("partner.payoutsCount", {
                count: statement.payouts.length,
              })}
            </Text>
          </View>

          {statement.payouts.length === 0 ? (
            <Text style={[ui.empty, { marginBottom: 14 }]}>
              {text("partner.payoutsEmpty")}
            </Text>
          ) : (
            statement.payouts.map((payout) => {
              const isPaid = payout.status === "PAID";
              return (
                <View key={payout.id} style={ui.card}>
                  <View style={ui.spaceBetween}>
                    <View style={{ flex: 1 }}>
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 13,
                          fontWeight: "700",
                        }}
                      >
                        {payout.description}
                      </Text>
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 10,
                          marginTop: 2,
                        }}
                      >
                        {formatDateLabel(payout.competence_date)}
                        {payout.cash_date
                          ? ` · ${text("partner.cashDate")}: ${formatDateLabel(
                              payout.cash_date,
                            )}`
                          : ""}
                      </Text>
                    </View>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 13,
                        fontWeight: "800",
                      }}
                    >
                      {formatPrice(payout.amount)}
                    </Text>
                  </View>

                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      alignItems: "center",
                      gap: 6,
                      marginTop: 8,
                    }}
                  >
                    <Badge
                      label={payrollKindLabel("PARTNER_PAYOUT", locale)}
                      background={colors.neutralSoft}
                      color={colors.muted}
                    />
                    <Badge
                      label={payrollStatusLabel(payout.status, locale)}
                      background={
                        isPaid ? colors.successSoft : colors.warningSoft
                      }
                      color={isPaid ? colors.success : colors.warning}
                    />
                  </View>

                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginTop: 10,
                    }}
                  >
                    <Pressable
                      style={ui.buttonGhost}
                      onPress={() => startEdit(payout)}
                    >
                      <Text style={ui.buttonGhostText}>
                        {text("common.edit")}
                      </Text>
                    </Pressable>
                    {!isPaid ? (
                      <Pressable
                        style={ui.buttonGhost}
                        onPress={() => startPaying(payout)}
                      >
                        <Text style={ui.buttonGhostText}>
                          {text("payroll.markPaid")}
                        </Text>
                      </Pressable>
                    ) : null}
                    <Pressable
                      style={ui.buttonGhost}
                      onPress={() => confirmDelete(payout)}
                    >
                      <Text
                        style={[
                          ui.buttonGhostText,
                          { color: colors.danger },
                        ]}
                      >
                        {text("common.delete")}
                      </Text>
                    </Pressable>
                  </View>

                  {payingId === payout.id ? (
                    <View
                      style={[
                        ui.card,
                        {
                          marginTop: 10,
                          marginBottom: 0,
                          backgroundColor: colors.inputBg,
                        },
                      ]}
                    >
                      <Text style={ui.label}>
                        {text("payroll.paymentPanelTitle")}
                      </Text>
                      <Text style={ui.label}>
                        {text("payroll.cashDate")}
                      </Text>
                      <TextInput
                        style={ui.input}
                        value={payDate}
                        onChangeText={setPayDate}
                        autoCapitalize="none"
                        placeholder={text("payroll.datePlaceholder")}
                        placeholderTextColor={colors.placeholder}
                      />
                      <Text style={ui.label}>{text("payroll.account")}</Text>
                      {accounts.length === 0 ? (
                        <Text style={[ui.empty, { marginBottom: 12 }]}>
                          {text("payroll.noAccounts")}
                        </Text>
                      ) : (
                        <View
                          style={{
                            flexDirection: "row",
                            flexWrap: "wrap",
                            gap: 8,
                            marginBottom: 12,
                          }}
                        >
                          {accounts.map((account) => (
                            <SelectChip
                              key={account.id}
                              label={account.name}
                              selected={payAccountId === account.id}
                              onPress={() => setPayAccountId(account.id)}
                            />
                          ))}
                        </View>
                      )}
                      <View style={{ flexDirection: "row", gap: 8 }}>
                        <Pressable
                          disabled={saving}
                          style={[
                            ui.button,
                            { flex: 1 },
                            saving ? ui.buttonDisabled : null,
                          ]}
                          onPress={() => void handleQuickPay(payout)}
                        >
                          <Text style={ui.buttonText}>
                            {saving
                              ? text("common.saving")
                              : text("payroll.confirmPayment")}
                          </Text>
                        </Pressable>
                        <Pressable
                          style={[ui.buttonGhost, { flex: 1 }]}
                          onPress={() => setPayingId(null)}
                        >
                          <Text style={ui.buttonGhostText}>
                            {text("common.cancel")}
                          </Text>
                        </Pressable>
                      </View>
                    </View>
                  ) : null}
                </View>
              );
            })
          )}
        </>
      )}

      <View style={[ui.card, { marginTop: 14 }]}>
        <View style={ui.spaceBetween}>
          <Text style={ui.sectionTitle}>
            {editing ? text("partner.editTitle") : text("partner.newTitle")}
          </Text>
          {editing ? (
            <Pressable style={ui.buttonGhost} onPress={resetForm}>
              <Text style={ui.buttonGhostText}>
                {text("partner.cancelEdit")}
              </Text>
            </Pressable>
          ) : null}
        </View>

        <Text style={ui.label}>{text("partner.professional")}</Text>
        {editing ? (
          <Text
            style={{
              color: colors.text,
              fontSize: 13,
              fontWeight: "700",
              marginBottom: 12,
            }}
          >
            {selectedPartnerName}
          </Text>
        ) : partnerOptions.length === 0 ? (
          <Text style={[ui.empty, { marginBottom: 12 }]}>
            {text("partner.noPartners")}
          </Text>
        ) : (
          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 12,
            }}
          >
            {partnerOptions.map((option) => (
              <SelectChip
                key={option.id}
                label={`${option.full_name} · ${employmentTypeLabel(
                  option.employment_type,
                  locale,
                )}`}
                selected={partnerId === option.id}
                onPress={() => setPartnerId(option.id)}
              />
            ))}
          </View>
        )}

        <Text style={ui.label}>{text("payroll.description")}</Text>
        <TextInput
          style={ui.input}
          value={description}
          onChangeText={setDescription}
          placeholder={text("payroll.descriptionPlaceholder")}
          placeholderTextColor={colors.placeholder}
          maxLength={2000}
        />

        <Text style={ui.label}>{text("payroll.amount")}</Text>
        <TextInput
          style={ui.input}
          value={amountInput}
          onChangeText={setAmountInput}
          keyboardType="decimal-pad"
          placeholder={text("common.moneyPlaceholder")}
          placeholderTextColor={colors.placeholder}
        />

        <Text style={ui.label}>{text("payroll.competence")}</Text>
        <TextInput
          style={ui.input}
          value={competenceDate}
          onChangeText={setCompetenceDate}
          autoCapitalize="none"
          placeholder={text("payroll.datePlaceholder")}
          placeholderTextColor={colors.placeholder}
        />

        <Text style={ui.label}>{text("payroll.status")}</Text>
        <View style={{ flexDirection: "row", gap: 8, marginBottom: 12 }}>
          {(["PENDING", "PAID"] as PayrollStatus[]).map((option) => (
            <SelectChip
              key={option}
              label={payrollStatusLabel(option, locale)}
              selected={status === option}
              onPress={() => setStatus(option)}
              flex
            />
          ))}
        </View>

        {status === "PAID" ? (
          <>
            <Text style={ui.label}>{text("payroll.cashDate")}</Text>
            <TextInput
              style={ui.input}
              value={cashDate}
              onChangeText={setCashDate}
              autoCapitalize="none"
              placeholder={text("payroll.datePlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            <Text style={ui.label}>{text("payroll.account")}</Text>
            {accounts.length === 0 ? (
              <Text style={[ui.empty, { marginBottom: 12 }]}>
                {text("payroll.noAccounts")}
              </Text>
            ) : (
              <View
                style={{
                  flexDirection: "row",
                  flexWrap: "wrap",
                  gap: 8,
                  marginBottom: 12,
                }}
              >
                {editing?.status === "PAID" ? (
                  <SelectChip
                    label={text("payroll.keepAccount")}
                    selected={accountId === ""}
                    onPress={() => setAccountId("")}
                  />
                ) : null}
                {accounts.map((account) => (
                  <SelectChip
                    key={account.id}
                    label={account.name}
                    selected={accountId === account.id}
                    onPress={() => setAccountId(account.id)}
                  />
                ))}
              </View>
            )}
          </>
        ) : null}

        <Pressable
          disabled={saving}
          onPress={() => void handleSave()}
          style={[ui.button, saving ? ui.buttonDisabled : null]}
        >
          <Text style={ui.buttonText}>
            {saving
              ? text("common.saving")
              : editing
                ? text("partner.saveChanges")
                : text("partner.create")}
          </Text>
        </Pressable>
        <Text style={{ color: colors.muted, fontSize: 11, marginTop: 8 }}>
          {text("partner.paidNote")}
        </Text>
      </View>
    </ScrollView>
  );
}

function SummaryCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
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
    </View>
  );
}

function MetricItem({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  const { colors } = useTheme();
  return (
    <View style={{ minWidth: "45%", flexGrow: 1 }}>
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
          color: tone ?? colors.text,
          fontSize: 13,
          fontWeight: "800",
          marginTop: 2,
        }}
      >
        {value}
      </Text>
    </View>
  );
}

function SelectChip({
  label,
  selected,
  onPress,
  flex,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  flex?: boolean;
}) {
  const { colors, ui } = useTheme();
  return (
    <Pressable
      onPress={onPress}
      style={[
        ui.buttonGhost,
        flex ? { flex: 1 } : null,
        {
          borderColor: selected ? colors.primary : colors.border,
          backgroundColor: selected ? colors.primarySoft : "transparent",
        },
      ]}
    >
      <Text
        style={[
          ui.buttonGhostText,
          selected ? { color: colors.primaryText } : null,
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

function Badge({
  label,
  background,
  color,
}: {
  label: string;
  background: string;
  color: string;
}) {
  return (
    <Text
      style={{
        color,
        backgroundColor: background,
        fontSize: 9,
        fontWeight: "700",
        paddingHorizontal: 6,
        paddingVertical: 2,
        borderRadius: 999,
        overflow: "hidden",
      }}
    >
      {label}
    </Text>
  );
}
