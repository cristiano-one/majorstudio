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
  getInventory,
  getServices,
  getTenantSettings,
  getUsers,
  type InventoryItem,
  type Me,
  type Service,
  type UserSummary,
} from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { formatPrice } from "../../format";
import { useI18n } from "../../I18nProvider";
import { useTheme } from "../../ThemeProvider";
import {
  deleteCommissionRule,
  getCommissionRules,
  updateTenantCommissionDefaults,
  upsertCommissionRule,
  type CommissionRule,
  type CommissionTargetType,
} from "./api";
import {
  buildOverrideStates,
  buildRuleItems,
  buildTenantCommissionUpdate,
  canManageTeam,
  itemDefaultCommissionLabel,
  planCommissionRuleChanges,
  selectDefaultUserId,
  userDefaultCommissionLabel,
  type OverrideState,
  type RuleItem,
} from "./helpers";
import { managementText } from "./messages";

function OptionChip({
  label,
  selected,
  onPress,
  disabled,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  disabled?: boolean;
}) {
  const { colors, ui } = useTheme();
  return (
    <Pressable
      disabled={disabled}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected, disabled: Boolean(disabled) }}
      style={[
        ui.buttonGhost,
        {
          borderColor: selected ? colors.primary : colors.border,
          backgroundColor: selected ? colors.primarySoft : "transparent",
        },
        disabled ? ui.buttonDisabled : null,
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

export function CommissionRulesScreen({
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
  const isManager = canManageTeam(me.role);

  const [users, setUsers] = useState<UserSummary[]>([]);
  const [services, setServices] = useState<Service[]>([]);
  const [products, setProducts] = useState<InventoryItem[]>([]);
  const [selectedUserId, setSelectedUserId] = useState("");
  const [targetType, setTargetType] =
    useState<CommissionTargetType>("SERVICE");
  const [rules, setRules] = useState<CommissionRule[]>([]);
  const [overrides, setOverrides] = useState<Record<string, OverrideState>>({});
  const [companyPercentage, setCompanyPercentage] = useState("");
  const [companyBase, setCompanyBase] = useState<"GROSS" | "NET">("GROSS");
  const [rulesVersion, setRulesVersion] = useState(0);

  const [loading, setLoading] = useState(isManager);
  const [refreshing, setRefreshing] = useState(false);
  const [rulesLoading, setRulesLoading] = useState(false);
  const [forbidden, setForbidden] = useState(!isManager);
  const [savingCompany, setSavingCompany] = useState(false);
  const [savingRules, setSavingRules] = useState(false);
  const [removingRuleId, setRemovingRuleId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const items = useMemo(
    () => buildRuleItems(services, products, targetType),
    [products, services, targetType],
  );
  const selectedUser =
    users.find((user) => user.id === selectedUserId) ?? null;

  const loadAll = useCallback(
    async (mode: "initial" | "refresh" = "initial") => {
      if (!isManager) {
        setForbidden(true);
        setLoading(false);
        setRefreshing(false);
        return;
      }
      if (mode === "refresh") setRefreshing(true);
      else setLoading(true);
      try {
        const [team, serviceList, productList, settings] = await Promise.all([
          getUsers(),
          getServices(),
          getInventory(),
          getTenantSettings(),
        ]);
        setUsers(team);
        setServices(serviceList);
        setProducts(productList);
        setCompanyPercentage(settings.default_commission_percentage ?? "");
        setCompanyBase(
          settings.default_commission_base === "NET" ? "NET" : "GROSS",
        );
        setSelectedUserId((current) =>
          team.some((user) => user.id === current)
            ? current
            : selectDefaultUserId(team),
        );
        setRulesVersion((current) => current + 1);
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
        } else {
          setError(
            friendlyApiError(err, mt("commissions.loadError"), {
              403: mt("commissions.restricted"),
            }),
          );
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [isManager, mt],
  );

  useEffect(() => {
    // Carga inicial de usuários, catálogo e configurações da empresa.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadAll("initial");
  }, [loadAll]);

  const loadRules = useCallback(async () => {
    if (!isManager || forbidden || !selectedUserId) {
      setRules([]);
      return;
    }
    setRulesLoading(true);
    setRules([]);
    try {
      const data = await getCommissionRules({
        target_type: targetType,
        user_id: selectedUserId,
      });
      setRules(data);
    } catch (err) {
      if (isForbiddenError(err)) {
        setForbidden(true);
        setRules([]);
      } else {
        setError(
          friendlyApiError(err, mt("commissions.rulesLoadError"), {
            403: mt("commissions.restricted"),
          }),
        );
      }
    } finally {
      setRulesLoading(false);
    }
  }, [forbidden, isManager, mt, selectedUserId, targetType]);

  useEffect(() => {
    if (!isManager || forbidden) return;
    // Recarrega as regras ao trocar profissional/tipo ou após refresh.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadRules();
  }, [forbidden, isManager, loadRules, rulesVersion]);

  useEffect(() => {
    // Reconstrói os campos de override a partir das regras persistidas.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setOverrides(buildOverrideStates(items.map((item) => item.id), rules));
  }, [items, rules]);

  function updateOverride(
    itemId: string,
    patch: Partial<Pick<OverrideState, "percentage" | "base">>,
  ) {
    setOverrides((current) => {
      const state = current[itemId] ?? {
        percentage: "",
        base: "GROSS" as const,
        ruleId: null,
      };
      return {
        ...current,
        [itemId]: { ...state, ...patch },
      };
    });
  }

  async function handleSaveCompany() {
    const built = buildTenantCommissionUpdate(
      companyPercentage,
      companyBase,
    );
    if (!built.ok) {
      setError(mt("commissions.invalidCompany"));
      return;
    }
    setSavingCompany(true);
    setError(null);
    setNotice(null);
    try {
      const saved = await updateTenantCommissionDefaults(built.input);
      setCompanyPercentage(saved.default_commission_percentage ?? "");
      setCompanyBase(
        saved.default_commission_base === "NET" ? "NET" : "GROSS",
      );
      setNotice(mt("commissions.savedCompany"));
    } catch (err) {
      setError(
        friendlyApiError(err, mt("commissions.companyError"), {
          403: mt("commissions.restricted"),
        }),
      );
    } finally {
      setSavingCompany(false);
    }
  }

  async function handleSaveRules() {
    if (!selectedUserId) {
      setError(mt("commissions.noUser"));
      return;
    }
    const plan = planCommissionRuleChanges(
      items,
      overrides,
      selectedUserId,
      targetType,
    );
    if (!plan.ok) {
      if (plan.reason === "missing_user") {
        setError(mt("commissions.noUser"));
      } else {
        const itemName =
          items.find((item) => item.id === plan.itemId)?.name ?? "";
        setError(mt("commissions.invalidOverride", { name: itemName }));
      }
      return;
    }
    if (plan.operations.length === 0) {
      setNotice(mt("commissions.noChanges"));
      return;
    }
    setSavingRules(true);
    setError(null);
    setNotice(null);
    try {
      for (const operation of plan.operations) {
        if (operation.kind === "delete") {
          await deleteCommissionRule(operation.ruleId);
        } else {
          await upsertCommissionRule(operation.input);
        }
      }
      await loadRules();
      setNotice(mt("commissions.savedRules"));
    } catch (err) {
      setError(
        friendlyApiError(err, mt("commissions.rulesError"), {
          403: mt("commissions.restricted"),
          404: mt("commissions.ruleNotFound"),
        }),
      );
      try {
        const fresh = await getCommissionRules({
          target_type: targetType,
          user_id: selectedUserId,
        });
        setRules(fresh);
      } catch {
        // Mantém o estado atual se não for possível ressincronizar.
      }
    } finally {
      setSavingRules(false);
    }
  }

  async function handleRemoveRule(itemId: string, ruleId: string) {
    setRemovingRuleId(ruleId);
    setError(null);
    setNotice(null);
    try {
      await deleteCommissionRule(ruleId);
      setOverrides((current) => ({
        ...current,
        [itemId]: { percentage: "", base: "GROSS", ruleId: null },
      }));
      const fresh = await getCommissionRules({
        target_type: targetType,
        user_id: selectedUserId,
      });
      setRules(fresh);
      setNotice(mt("commissions.ruleRemoved"));
    } catch (err) {
      setError(
        friendlyApiError(err, mt("commissions.deleteRuleError"), {
          403: mt("commissions.restricted"),
          404: mt("commissions.ruleNotFound"),
        }),
      );
    } finally {
      setRemovingRuleId(null);
    }
  }

  function confirmRemoveRule(item: RuleItem, ruleId: string) {
    Alert.alert(
      mt("commissions.deleteRuleConfirmTitle"),
      mt("commissions.deleteRuleConfirm", { name: item.name }),
      [
        { text: mt("management.cancel"), style: "cancel" },
        {
          text: mt("commissions.deleteRule"),
          style: "destructive",
          onPress: () => void handleRemoveRule(item.id, ruleId),
        },
      ],
    );
  }

  const showRestricted = !loading && (!isManager || forbidden);

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void loadAll("refresh")}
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
          <Text style={ui.title}>{mt("commissions.title")}</Text>
          <Text style={ui.subtitle}>{mt("commissions.subtitle")}</Text>
        </View>
      </View>

      {error ? <Text style={ui.error}>{error}</Text> : null}
      {notice ? (
        <Text
          style={{
            color: colors.success,
            fontSize: 12,
            marginTop: 10,
            marginBottom: 4,
          }}
        >
          {notice}
        </Text>
      ) : null}

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : null}

      {showRestricted ? (
        <Text style={ui.empty}>{mt("commissions.restricted")}</Text>
      ) : null}

      {!loading && !showRestricted ? (
        <>
          <View style={ui.card}>
            <Text style={ui.sectionTitle}>{mt("commissions.companyTitle")}</Text>
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                lineHeight: 16,
                marginTop: -4,
                marginBottom: 12,
              }}
            >
              {mt("commissions.companySubtitle")}
            </Text>
            <Text style={ui.label}>{mt("commissions.percent")}</Text>
            <TextInput
              style={ui.input}
              value={companyPercentage}
              onChangeText={setCompanyPercentage}
              keyboardType="decimal-pad"
              placeholder={mt("commissions.percentPlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            <Text style={ui.label}>{mt("commissions.base")}</Text>
            <View
              style={{
                flexDirection: "row",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {(["GROSS", "NET"] as const).map((option) => (
                <View key={option} style={{ flex: 1 }}>
                  <OptionChip
                    label={mt(
                      option === "NET"
                        ? "commissions.net"
                        : "commissions.gross",
                    )}
                    selected={companyBase === option}
                    onPress={() => setCompanyBase(option)}
                  />
                </View>
              ))}
            </View>
            <Pressable
              disabled={savingCompany}
              onPress={() => void handleSaveCompany()}
              style={[ui.button, savingCompany ? ui.buttonDisabled : null]}
            >
              <Text style={ui.buttonText}>
                {savingCompany
                  ? mt("management.saving")
                  : mt("commissions.saveCompany")}
              </Text>
            </Pressable>
          </View>

          <Text style={[ui.sectionTitle, { marginTop: 8 }]}>
            {mt("commissions.overrideTitle")}
          </Text>
          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              lineHeight: 16,
              marginBottom: 10,
            }}
          >
            {mt("commissions.overrideSubtitle")}{" "}
            {selectedUser
              ? userDefaultCommissionLabel(selectedUser, locale)
              : mt("commissions.selectProfessional")}
            .
          </Text>

          <View style={ui.card}>
            <Text style={ui.label}>{mt("commissions.professional")}</Text>
            {users.length === 0 ? (
              <Text style={[ui.empty, { marginBottom: 12 }]}>
                {mt("commissions.noUsers")}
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
                {users.map((user) => (
                  <OptionChip
                    key={user.id}
                    label={user.full_name}
                    selected={selectedUserId === user.id}
                    onPress={() => {
                      setSelectedUserId(user.id);
                      setError(null);
                      setNotice(null);
                    }}
                  />
                ))}
              </View>
            )}

            <Text style={ui.label}>{mt("commissions.type")}</Text>
            <View style={{ flexDirection: "row", gap: 8, marginBottom: 6 }}>
              {(["SERVICE", "PRODUCT"] as const).map((option) => (
                <View key={option} style={{ flex: 1 }}>
                  <OptionChip
                    label={mt(
                      option === "PRODUCT"
                        ? "commissions.products"
                        : "commissions.services",
                    )}
                    selected={targetType === option}
                    onPress={() => {
                      setTargetType(option);
                      setError(null);
                      setNotice(null);
                    }}
                  />
                </View>
              ))}
            </View>

            {targetType === "PRODUCT" &&
            selectedUser &&
            !selectedUser.can_earn_product_commission ? (
              <Text
                style={{
                  color: colors.warningText,
                  backgroundColor: colors.warningSoft,
                  borderColor: colors.warningBorder,
                  borderWidth: 1,
                  borderRadius: 10,
                  fontSize: 11,
                  lineHeight: 16,
                  padding: 10,
                  marginTop: 6,
                }}
              >
                {mt("commissions.productCommissionDisabled")}
              </Text>
            ) : null}
          </View>

          {rulesLoading ? (
            <View style={[ui.card, { alignItems: "center" }]}>
              <ActivityIndicator color={colors.primaryText} />
              <Text style={{ color: colors.muted, fontSize: 11, marginTop: 6 }}>
                {mt("commissions.loadingRules")}
              </Text>
            </View>
          ) : items.length === 0 ? (
            <Text style={[ui.empty, { marginBottom: 12 }]}>
              {targetType === "SERVICE"
                ? mt("commissions.noServices")
                : mt("commissions.noProducts")}
            </Text>
          ) : (
            items.map((item) => {
              const state = overrides[item.id] ?? {
                percentage: "",
                base: "GROSS" as const,
                ruleId: null,
              };
              const hasOverride = state.percentage.trim().length > 0;
              const removing = state.ruleId === removingRuleId;
              return (
                <View key={item.id} style={ui.card}>
                  <View style={ui.spaceBetween}>
                    <View style={{ flex: 1 }}>
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 13,
                          fontWeight: "700",
                        }}
                      >
                        {item.name}
                      </Text>
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 10,
                          marginTop: 2,
                        }}
                      >
                        {mt("commissions.priceCost", {
                          price: formatPrice(item.price),
                          cost: formatPrice(item.cost),
                        })}
                      </Text>
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 10,
                          marginTop: 2,
                        }}
                      >
                        {mt("commissions.itemDefaultLabel", {
                          value: itemDefaultCommissionLabel(item, locale),
                        })}
                      </Text>
                    </View>
                    {state.ruleId ? (
                      <Text
                        style={{
                          backgroundColor: colors.primarySoft,
                          color: colors.primaryText,
                          borderRadius: 999,
                          paddingHorizontal: 8,
                          paddingVertical: 3,
                          fontSize: 9,
                          fontWeight: "700",
                        }}
                      >
                        {mt("commissions.ruleActive")}
                      </Text>
                    ) : null}
                  </View>

                  <Text style={[ui.label, { marginTop: 10 }]}>
                    {mt("commissions.override")}
                  </Text>
                  <TextInput
                    style={ui.input}
                    value={state.percentage}
                    onChangeText={(value) =>
                      updateOverride(item.id, { percentage: value })
                    }
                    keyboardType="decimal-pad"
                    placeholder={mt("commissions.overridePlaceholder")}
                    placeholderTextColor={colors.placeholder}
                  />

                  {hasOverride ? (
                    <>
                      <Text style={ui.label}>
                        {mt("commissions.overrideBase")}
                      </Text>
                      <View
                        style={{
                          flexDirection: "row",
                          gap: 8,
                          marginBottom: 10,
                        }}
                      >
                        {(["GROSS", "NET"] as const).map((base) => (
                          <View key={base} style={{ flex: 1 }}>
                            <OptionChip
                              label={mt(
                                base === "NET"
                                  ? "commissions.net"
                                  : "commissions.gross",
                              )}
                              selected={state.base === base}
                              onPress={() =>
                                updateOverride(item.id, { base })
                              }
                            />
                          </View>
                        ))}
                      </View>
                    </>
                  ) : (
                    <Text
                      style={{
                        color: colors.muted,
                        fontSize: 11,
                        marginBottom: 10,
                      }}
                    >
                      {mt("commissions.inheritItem")}
                    </Text>
                  )}

                  {state.ruleId ? (
                    <Pressable
                      disabled={removingRuleId !== null}
                      onPress={() =>
                        confirmRemoveRule(item, state.ruleId as string)
                      }
                      style={[
                        ui.buttonGhost,
                        { borderColor: colors.dangerBorder },
                        removingRuleId !== null ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text
                        style={[ui.buttonGhostText, { color: colors.danger }]}
                      >
                        {removing
                          ? mt("management.wait")
                          : mt("commissions.deleteRule")}
                      </Text>
                    </Pressable>
                  ) : null}
                </View>
              );
            })
          )}

          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              lineHeight: 16,
              marginTop: 4,
              marginBottom: 10,
            }}
          >
            {mt("commissions.saveRowHint")}
          </Text>
          <Pressable
            disabled={
              savingRules ||
              rulesLoading ||
              !selectedUserId ||
              removingRuleId !== null
            }
            onPress={() => void handleSaveRules()}
            style={[
              ui.button,
              savingRules ||
              rulesLoading ||
              !selectedUserId ||
              removingRuleId !== null
                ? ui.buttonDisabled
                : null,
            ]}
          >
            <Text style={ui.buttonText}>
              {savingRules
                ? mt("management.saving")
                : mt("commissions.saveOverrides")}
            </Text>
          </Pressable>
        </>
      ) : null}
    </ScrollView>
  );
}
