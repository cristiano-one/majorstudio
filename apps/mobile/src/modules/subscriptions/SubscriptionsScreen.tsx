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
  getClients,
  getServices,
  type Client,
  type Me,
  type Service,
} from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { formatIsoDate, formatPrice } from "../../format";
import { useI18n } from "../../I18nProvider";
import { interpolate } from "../../i18n";
import { useTheme } from "../../ThemeProvider";
import {
  cancelSubscription,
  createClientSubscription,
  createSubscriptionPlan,
  deleteSubscription,
  deleteSubscriptionPlan,
  getSubscriptionPlans,
  getSubscriptions,
  updateSubscriptionPlan,
  type BillingCycle,
  type ClientSubscription,
  type SubscriptionPlan,
} from "./api";
import {
  activeSubscriptionPlans,
  billingCycleLabel,
  billingCycleSuffix,
  canAccessSubscriptions,
  canCancelSubscription,
  canDeleteSubscription,
  emptyPlanItemDraft,
  formatPlanItemLabel,
  normalizeAllowedWeekdays,
  subscriptionStatusLabel,
  subscriptionStatusTone,
  validatePlanDraft,
  validatePlanUpdateDraft,
  weekdayLabel,
  WEEKDAY_VALUES,
  type SubscriptionPlanItemDraft,
} from "./helpers";
import { subscriptionsText } from "./i18n";

type Section = "subscribers" | "plans" | "contract" | "new-plan";

const SECTIONS: {
  key: Section;
  labelKey: string;
  fallback: string;
}[] = [
  { key: "subscribers", labelKey: "tabSubscribers", fallback: "Assinantes" },
  { key: "plans", labelKey: "tabPlans", fallback: "Planos" },
  { key: "contract", labelKey: "tabContract", fallback: "Contratar" },
  { key: "new-plan", labelKey: "tabNewPlan", fallback: "Novo plano" },
];

const CLIENT_VISIBLE_LIMIT = 30;
const DEFAULT_PLAN_PRICE = "149.90";

export function SubscriptionsScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { t, locale } = useI18n();
  const tx = useCallback(
    (key: string, fallback?: string) =>
      subscriptionsText(locale, key, fallback),
    [locale],
  );
  const allowed = canAccessSubscriptions(me);

  const [section, setSection] = useState<Section>("subscribers");
  const [plans, setPlans] = useState<SubscriptionPlan[]>([]);
  const [subscriptions, setSubscriptions] = useState<ClientSubscription[]>([]);
  const [clients, setClients] = useState<Client[]>([]);
  const [services, setServices] = useState<Service[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const [editingPlan, setEditingPlan] = useState<SubscriptionPlan | null>(null);
  const [planName, setPlanName] = useState("");
  const [planDescription, setPlanDescription] = useState("");
  const [planPrice, setPlanPrice] = useState(DEFAULT_PLAN_PRICE);
  const [planCycle, setPlanCycle] = useState<BillingCycle>("MONTHLY");
  const [planItems, setPlanItems] = useState<SubscriptionPlanItemDraft[]>(() => [
    emptyPlanItemDraft(),
  ]);
  const [savingPlan, setSavingPlan] = useState(false);

  const [contractClientId, setContractClientId] = useState("");
  const [contractPlanId, setContractPlanId] = useState("");
  const [clientSearch, setClientSearch] = useState("");
  const [savingContract, setSavingContract] = useState(false);

  const serviceNames = useMemo(
    () => new Map(services.map((service) => [service.id, service.name])),
    [services],
  );
  const activePlans = useMemo(() => activeSubscriptionPlans(plans), [plans]);
  const filteredClients = useMemo(() => {
    const query = clientSearch.trim().toLowerCase();
    if (!query) return clients;
    return clients.filter((client) =>
      client.full_name.toLowerCase().includes(query),
    );
  }, [clientSearch, clients]);
  const visibleClients = useMemo(
    () => filteredClients.slice(0, CLIENT_VISIBLE_LIMIT),
    [filteredClients],
  );

  const load = useCallback(
    async (mode: "initial" | "refresh" | "silent" = "initial") => {
      if (!allowed) return;
      if (mode === "refresh") setRefreshing(true);
      else if (mode === "initial") setLoading(true);
      try {
        const [planData, subscriptionData, clientData, serviceData] =
          await Promise.all([
            getSubscriptionPlans(),
            getSubscriptions(),
            getClients(),
            getServices(),
          ]);
        const activeServices = serviceData.filter(
          (service) => service.is_active,
        );
        setPlans(planData);
        setSubscriptions(subscriptionData);
        setClients(clientData);
        setServices(activeServices);
        setPlanItems((current) =>
          current.map((item, index) =>
            index === 0 && !item.service_id && activeServices[0]
              ? { ...item, service_id: activeServices[0].id }
              : item,
          ),
        );
        setContractClientId((current) =>
          current && clientData.some((client) => client.id === current)
            ? current
            : (clientData[0]?.id ?? ""),
        );
        setContractPlanId((current) => {
          const active = planData.filter((plan) => plan.is_active);
          return current && active.some((plan) => plan.id === current)
            ? current
            : (active[0]?.id ?? "");
        });
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setPlans([]);
          setSubscriptions([]);
          setClients([]);
          setServices([]);
        } else {
          setError(
            friendlyApiError(
              err,
              tx("loadError", "Falha ao carregar assinaturas."),
              {
                403: tx(
                  "restrictedText",
                  "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
                ),
              },
            ),
          );
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [allowed, tx],
  );

  useEffect(() => {
    // Carga inicial do módulo de assinaturas.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load("initial");
  }, [load]);

  function resetPlanForm(serviceId = services[0]?.id ?? "") {
    setEditingPlan(null);
    setPlanName("");
    setPlanDescription("");
    setPlanPrice(DEFAULT_PLAN_PRICE);
    setPlanCycle("MONTHLY");
    setPlanItems([emptyPlanItemDraft(serviceId)]);
  }

  function selectSection(next: Section) {
    setSection(next);
    setError(null);
    setNotice(null);
    if (next === "new-plan" && editingPlan) {
      resetPlanForm();
    }
  }

  function updatePlanItem(
    index: number,
    patch: Partial<SubscriptionPlanItemDraft>,
  ) {
    setPlanItems((current) =>
      current.map((item, itemIndex) =>
        itemIndex === index ? { ...item, ...patch } : item,
      ),
    );
  }

  function addPlanItem() {
    const used = new Set(planItems.map((item) => item.service_id));
    const nextService = services.find((service) => !used.has(service.id));
    setPlanItems((current) => [
      ...current,
      emptyPlanItemDraft(nextService?.id ?? ""),
    ]);
  }

  function removePlanItem(index: number) {
    setPlanItems((current) =>
      current.filter((_, itemIndex) => itemIndex !== index),
    );
  }

  function togglePlanItemWeekday(index: number, day: number) {
    setPlanItems((current) =>
      current.map((item, itemIndex) => {
        if (itemIndex !== index) return item;
        const hasDay = item.allowed_weekdays.includes(day);
        const nextDays = hasDay
          ? item.allowed_weekdays.filter((value) => value !== day)
          : [...item.allowed_weekdays, day];
        return {
          ...item,
          allowed_weekdays: normalizeAllowedWeekdays(nextDays) ?? [],
        };
      }),
    );
  }

  function startEditPlan(plan: SubscriptionPlan) {
    setEditingPlan(plan);
    setPlanName(plan.name);
    setPlanDescription(plan.description ?? "");
    setPlanPrice(plan.price);
    setPlanCycle(plan.billing_cycle);
    setPlanItems(
      plan.items.length > 0
        ? plan.items.map((item) => ({
            service_id: item.service_id,
            uses_per_cycle: String(item.uses_per_cycle),
            min_interval_days:
              item.min_interval_days === null
                ? ""
                : String(item.min_interval_days),
            allowed_weekdays: item.allowed_weekdays ?? [],
          }))
        : [emptyPlanItemDraft()],
    );
    setSection("plans");
    setError(null);
    setNotice(null);
  }

  function cancelEditPlan() {
    resetPlanForm();
    setError(null);
    setNotice(null);
  }

  async function handleSavePlan() {
    setError(null);
    setNotice(null);
    if (editingPlan) {
      const result = validatePlanUpdateDraft(
        {
          name: planName,
          description: planDescription,
          price: planPrice,
          billing_cycle: planCycle,
        },
        locale,
      );
      if (!result.ok) {
        setError(result.message);
        return;
      }
      setSavingPlan(true);
      try {
        const updated = await updateSubscriptionPlan(
          editingPlan.id,
          result.value,
        );
        setPlans((current) =>
          current.map((plan) => (plan.id === updated.id ? updated : plan)),
        );
        resetPlanForm();
        setNotice(tx("planUpdated", "Plano atualizado."));
      } catch (err) {
        setError(
          friendlyApiError(err, tx("planSaveError", "Falha ao salvar plano."), {
            403: tx(
              "restrictedText",
              "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
            ),
            404: tx(
              "planServiceNotFound",
              "Serviço ou plano não encontrado.",
            ),
          }),
        );
      } finally {
        setSavingPlan(false);
      }
      return;
    }

    const result = validatePlanDraft(
      {
        name: planName,
        description: planDescription,
        price: planPrice,
        billing_cycle: planCycle,
        items: planItems,
      },
      locale,
    );
    if (!result.ok) {
      setError(result.message);
      return;
    }
    setSavingPlan(true);
    try {
      const created = await createSubscriptionPlan(result.value);
      setPlans((current) =>
        [...current, created].sort((left, right) =>
          left.name.localeCompare(right.name),
        ),
      );
      setContractPlanId((current) => current || created.id);
      resetPlanForm();
      setNotice(tx("planCreated", "Plano criado."));
      setSection("plans");
    } catch (err) {
      setError(
        friendlyApiError(err, tx("planSaveError", "Falha ao salvar plano."), {
          403: tx(
            "restrictedText",
            "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
          ),
          404: tx("planServiceNotFound", "Serviço ou plano não encontrado."),
        }),
      );
    } finally {
      setSavingPlan(false);
    }
  }

  async function handleTogglePlan(plan: SubscriptionPlan) {
    setBusyId(`plan:${plan.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateSubscriptionPlan(plan.id, {
        is_active: !plan.is_active,
      });
      setPlans((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setContractPlanId((current) => {
        if (!updated.is_active && current === updated.id) {
          return (
            plans.find((item) => item.is_active && item.id !== updated.id)
              ?.id ?? ""
          );
        }
        if (updated.is_active && !current) return updated.id;
        return current;
      });
      setNotice(
        updated.is_active
          ? tx("planActivated", "Plano ativado.")
          : tx("planDeactivated", "Plano desativado."),
      );
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          tx("planUpdateError", "Falha ao atualizar plano."),
          {
            403: tx(
              "restrictedText",
              "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
            ),
          },
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  function confirmDeletePlan(plan: SubscriptionPlan) {
    Alert.alert(
      tx("planDeleteTitle", "Excluir plano"),
      interpolate(tx("planDeleteConfirm", "Excluir o plano {name}?"), {
        name: plan.name,
      }),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: t("common.delete", "Excluir"),
          style: "destructive",
          onPress: () => void handleDeletePlan(plan),
        },
      ],
    );
  }

  async function handleDeletePlan(plan: SubscriptionPlan) {
    setBusyId(`plan:${plan.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteSubscriptionPlan(plan.id);
      setPlans((current) => current.filter((item) => item.id !== plan.id));
      if (editingPlan?.id === plan.id) resetPlanForm();
      setContractPlanId((current) =>
        current === plan.id
          ? (plans.find((item) => item.is_active && item.id !== plan.id)
              ?.id ?? "")
          : current,
      );
      setNotice(tx("planDeleted", "Plano excluído."));
    } catch (err) {
      setError(
        friendlyApiError(err, tx("planDeleteError", "Falha ao excluir plano."), {
          403: tx(
            "restrictedText",
            "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
          ),
          409: tx(
            "planDeleteConflict",
            "Plano possui assinaturas e não pode ser excluído.",
          ),
        }),
      );
    } finally {
      setBusyId(null);
    }
  }

  function confirmCancelSubscription(subscription: ClientSubscription) {
    Alert.alert(
      tx("cancelTitle", "Cancelar assinatura"),
      interpolate(
        tx("cancelConfirm", "Cancelar a assinatura de {name}?"),
        { name: subscription.client_name },
      ),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: tx("cancelSubscription", "Cancelar assinatura"),
          style: "destructive",
          onPress: () => void handleCancelSubscription(subscription),
        },
      ],
    );
  }

  async function handleCancelSubscription(subscription: ClientSubscription) {
    setBusyId(`sub:${subscription.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await cancelSubscription(subscription.id);
      setSubscriptions((current) =>
        current.map((item) => (item.id === updated.id ? updated : item)),
      );
      setNotice(tx("subscriptionCancelled", "Assinatura cancelada."));
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          tx("cancelError", "Não foi possível cancelar a assinatura."),
          {
            403: tx(
              "restrictedText",
              "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
            ),
            409: tx("cancelConflict", "Assinatura já encerrada."),
          },
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  function confirmDeleteSubscription(subscription: ClientSubscription) {
    Alert.alert(
      tx("deleteSubscriptionTitle", "Excluir assinatura"),
      interpolate(
        tx(
          "deleteSubscriptionConfirm",
          "Excluir a assinatura de {name}? Esta ação não pode ser desfeita.",
        ),
        { name: subscription.client_name },
      ),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: t("common.delete", "Excluir"),
          style: "destructive",
          onPress: () => void handleDeleteSubscription(subscription),
        },
      ],
    );
  }

  async function handleDeleteSubscription(subscription: ClientSubscription) {
    setBusyId(`sub:${subscription.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteSubscription(subscription.id);
      setSubscriptions((current) =>
        current.filter((item) => item.id !== subscription.id),
      );
      setNotice(tx("subscriptionDeleted", "Assinatura excluída."));
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          tx("deleteError", "Não foi possível excluir a assinatura."),
          {
            403: tx(
              "restrictedText",
              "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
            ),
            409: tx(
              "deleteConflict",
              "Cancele a assinatura antes de excluí-la.",
            ),
          },
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  async function handleContract() {
    setError(null);
    setNotice(null);
    if (!contractClientId || !contractPlanId) {
      setError(tx("contractValidation", "Selecione o cliente e o plano."));
      return;
    }
    setSavingContract(true);
    try {
      await createClientSubscription(contractClientId, contractPlanId);
      setNotice(
        tx("contractSuccess", "Assinatura ativada para o cliente."),
      );
      setSection("subscribers");
      await load("silent");
    } catch (err) {
      setError(
        friendlyApiError(err, tx("contractError", "Falha ao contratar plano."), {
          403: tx(
            "restrictedText",
            "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
          ),
          404: tx("contractNotFound", "Cliente ou plano não encontrado."),
          409: tx(
            "contractConflict",
            "Cliente já possui assinatura ativa.",
          ),
        }),
      );
    } finally {
      setSavingContract(false);
    }
  }

  function renderBack() {
    return (
      <Pressable
        accessibilityRole="button"
        onPress={onBack}
        style={{ alignSelf: "flex-start", marginBottom: 12 }}
      >
        <Text
          style={{
            color: colors.primaryText,
            fontSize: 13,
            fontWeight: "700",
          }}
        >
          {tx("back", "← Voltar")}
        </Text>
      </Pressable>
    );
  }

  if (!allowed || forbidden) {
    return (
      <ScrollView style={ui.screen} contentContainerStyle={ui.scroll}>
        {renderBack()}
        <View style={ui.header}>
          <View style={{ flex: 1 }}>
            <Text style={ui.title}>{tx("title", "Assinaturas")}</Text>
          </View>
        </View>
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>
            {tx("restrictedTitle", "Assinaturas indisponíveis")}
          </Text>
          <Text style={ui.subtitle}>
            {tx(
              "restrictedText",
              "As assinaturas são restritas a gestores (OWNER/ADMIN) e exigem a capability de assinaturas habilitada para a clínica.",
            )}
          </Text>
        </View>
      </ScrollView>
    );
  }

  function renderSubscribers() {
    const displayed = subscriptions;
    return (
      <>
        <View style={ui.spaceBetween}>
          <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
            {tx("tabSubscribers", "Assinantes")}
          </Text>
          <Text style={{ color: colors.muted, fontSize: 11 }}>
            {interpolate(
              tx("subscribersCount", "{count} assinatura(s)"),
              { count: subscriptions.length },
            )}
          </Text>
        </View>
        <View style={{ height: 10 }} />
        {displayed.length === 0 ? (
          <Text style={ui.empty}>
            {tx("subscribersEmpty", "Nenhuma assinatura contratada.")}
          </Text>
        ) : (
          displayed.map((subscription) => {
            const tone = subscriptionStatusTone(subscription.status, colors);
            const busy = busyId === `sub:${subscription.id}`;
            const cancelable = canCancelSubscription(subscription);
            const deletable = canDeleteSubscription(subscription);
            return (
              <View key={subscription.id} style={ui.card}>
                <View style={ui.spaceBetween}>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 14,
                        fontWeight: "700",
                      }}
                    >
                      {subscription.client_name}
                    </Text>
                    <Text
                      style={{
                        color: colors.muted,
                        fontSize: 11,
                        marginTop: 2,
                      }}
                    >
                      {subscription.plan_name}
                    </Text>
                  </View>
                  <Text
                    style={{
                      backgroundColor: tone.background,
                      color: tone.color,
                      borderRadius: 999,
                      paddingHorizontal: 8,
                      paddingVertical: 3,
                      fontSize: 10,
                      fontWeight: "700",
                      overflow: "hidden",
                    }}
                  >
                    {subscriptionStatusLabel(subscription.status, locale)}
                  </Text>
                </View>

                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 10,
                    fontWeight: "700",
                    marginTop: 10,
                    marginBottom: 2,
                  }}
                >
                  {tx("quotasLabel", "Cotas usadas").toUpperCase()}
                </Text>
                {subscription.quotas.length === 0 ? (
                  <Text style={{ color: colors.muted, fontSize: 11 }}>—</Text>
                ) : (
                  subscription.quotas.map((quota) => (
                    <View
                      key={`${subscription.id}:${quota.service_id}`}
                      style={[ui.spaceBetween, { marginTop: 4 }]}
                    >
                      <Text
                        style={{ color: colors.text, fontSize: 12, flex: 1 }}
                      >
                        {quota.service_name}
                      </Text>
                      <Text
                        style={{
                          color: colors.primaryText,
                          fontSize: 12,
                          fontWeight: "700",
                        }}
                      >
                        {quota.used}/{quota.uses_per_cycle}
                      </Text>
                    </View>
                  ))
                )}

                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    marginTop: 8,
                  }}
                >
                  {interpolate(tx("validUntil", "Válida até {date}"), {
                    date: formatIsoDate(subscription.current_period_end),
                  })}
                </Text>

                {cancelable || deletable ? (
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginTop: 10,
                    }}
                  >
                    {cancelable ? (
                      <Pressable
                        accessibilityRole="button"
                        disabled={busy}
                        onPress={() =>
                          confirmCancelSubscription(subscription)
                        }
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: colors.warningBorder,
                          },
                          busy ? ui.buttonDisabled : null,
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            { color: colors.warning },
                          ]}
                        >
                          {busy
                            ? t("common.wait", "Aguarde…")
                            : tx(
                                "cancelSubscription",
                                "Cancelar assinatura",
                              )}
                        </Text>
                      </Pressable>
                    ) : null}
                    {deletable ? (
                      <Pressable
                        accessibilityRole="button"
                        disabled={busy}
                        onPress={() =>
                          confirmDeleteSubscription(subscription)
                        }
                        style={[
                          ui.buttonGhost,
                          { borderColor: colors.dangerBorder },
                          busy ? ui.buttonDisabled : null,
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            { color: colors.danger },
                          ]}
                        >
                          {busy
                            ? t("common.wait", "Aguarde…")
                            : tx(
                                "deleteSubscription",
                                "Excluir assinatura",
                              )}
                        </Text>
                      </Pressable>
                    ) : null}
                  </View>
                ) : null}
              </View>
            );
          })
        )}
      </>
    );
  }

  function renderPlanForm(mode: "create" | "edit") {
    const editing = mode === "edit" ? editingPlan : null;
    return (
      <View style={[ui.card, { marginBottom: 16 }]}>
        <View style={ui.spaceBetween}>
          <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
            {editing
              ? tx("planFormEditTitle", "Editar plano")
              : tx("planFormNewTitle", "Novo plano")}
          </Text>
          {editing ? (
            <Pressable
              accessibilityRole="button"
              disabled={savingPlan}
              onPress={cancelEditPlan}
              style={[ui.buttonGhost, savingPlan ? ui.buttonDisabled : null]}
            >
              <Text style={ui.buttonGhostText}>
                {tx("planFormCancelEdit", "Cancelar edição")}
              </Text>
            </Pressable>
          ) : null}
        </View>

        <Text style={[ui.label, { marginTop: 12 }]}>
          {tx("planFormName", "Nome do plano")}
        </Text>
        <TextInput
          style={ui.input}
          value={planName}
          onChangeText={setPlanName}
          maxLength={255}
          placeholder={tx("planFormNamePlaceholder", "Ex.: Clube de cortes")}
          placeholderTextColor={colors.placeholder}
        />

        <Text style={ui.label}>
          {tx("planFormDescription", "Descrição (opcional)")}
        </Text>
        <TextInput
          style={[ui.input, { minHeight: 64, textAlignVertical: "top" }]}
          value={planDescription}
          onChangeText={setPlanDescription}
          multiline
          maxLength={2000}
          placeholder={tx(
            "planFormDescriptionPlaceholder",
            "Descreva os benefícios do plano",
          )}
          placeholderTextColor={colors.placeholder}
        />

        <Text style={ui.label}>{tx("planFormPrice", "Preço (R$)")}</Text>
        <TextInput
          style={ui.input}
          value={planPrice}
          onChangeText={setPlanPrice}
          keyboardType="decimal-pad"
          placeholder={t("common.moneyPlaceholder", "0,00")}
          placeholderTextColor={colors.placeholder}
        />

        <Text style={ui.label}>
          {tx("planFormCycle", "Ciclo de cobrança")}
        </Text>
        <View
          style={{
            flexDirection: "row",
            gap: 8,
            marginBottom: 12,
          }}
        >
          {(["MONTHLY", "QUARTERLY"] as BillingCycle[]).map((cycle) => {
            const selected = planCycle === cycle;
            return (
              <Pressable
                key={cycle}
                accessibilityRole="button"
                onPress={() => setPlanCycle(cycle)}
                style={[
                  ui.buttonGhost,
                  {
                    flex: 1,
                    borderColor: selected ? colors.primary : colors.border,
                    backgroundColor: selected
                      ? colors.primarySoft
                      : "transparent",
                  },
                ]}
              >
                <Text
                  style={[
                    ui.buttonGhostText,
                    selected ? { color: colors.primaryText } : null,
                  ]}
                >
                  {billingCycleLabel(cycle, locale)}
                </Text>
              </Pressable>
            );
          })}
        </View>

        <Text style={ui.sectionTitle}>
          {tx("planFormItems", "Itens e cotas")}
        </Text>

        {editing ? (
          <>
            {editing.items.length === 0 ? (
              <Text style={[ui.empty, { marginBottom: 10 }]}>—</Text>
            ) : (
              editing.items.map((item) => (
                <Text
                  key={item.id}
                  style={{
                    color: colors.text,
                    fontSize: 12,
                    lineHeight: 18,
                    marginBottom: 4,
                  }}
                >
                  •{" "}
                  {formatPlanItemLabel(
                    item,
                    serviceNames.get(item.service_id) ??
                      tx("serviceFallback", "Serviço"),
                    locale,
                  )}
                </Text>
              ))
            )}
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                lineHeight: 16,
                marginBottom: 12,
              }}
            >
              {tx(
                "planFormItemsReadOnly",
                "Os itens do plano não podem ser alterados após a criação.",
              )}
            </Text>
          </>
        ) : (
          <>
            {services.length === 0 ? (
              <Text style={[ui.empty, { marginBottom: 10 }]}>
                {tx(
                  "planFormNoServices",
                  "Nenhum serviço ativo cadastrado. Cadastre um serviço no painel web.",
                )}
              </Text>
            ) : null}

            {planItems.map((item, index) => (
              <View
                key={index}
                style={{
                  backgroundColor: colors.inputBg,
                  borderColor: colors.border,
                  borderWidth: 1,
                  borderRadius: 12,
                  padding: 12,
                  marginBottom: 10,
                }}
              >
                <View style={ui.spaceBetween}>
                  <Text
                    style={{
                      color: colors.label,
                      fontSize: 12,
                      fontWeight: "700",
                    }}
                  >
                    {interpolate(tx("planFormItemTitle", "Serviço {index}"), {
                      index: index + 1,
                    })}
                  </Text>
                  {planItems.length > 1 ? (
                    <Pressable
                      accessibilityRole="button"
                      disabled={savingPlan}
                      onPress={() => removePlanItem(index)}
                      style={[
                        ui.buttonGhost,
                        {
                          paddingVertical: 5,
                          paddingHorizontal: 8,
                        },
                      ]}
                    >
                      <Text
                        style={[
                          ui.buttonGhostText,
                          { color: colors.danger, fontSize: 11 },
                        ]}
                      >
                        {tx("planFormRemoveItem", "Remover")}
                      </Text>
                    </Pressable>
                  ) : null}
                </View>

                <Text style={[ui.label, { marginTop: 8 }]}>
                  {tx("planFormService", "Serviço")}
                </Text>
                {services.length > 0 ? (
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 6,
                      marginBottom: 10,
                    }}
                  >
                    {services.map((service) => {
                      const selected = item.service_id === service.id;
                      return (
                        <Pressable
                          key={service.id}
                          accessibilityRole="button"
                          disabled={savingPlan}
                          onPress={() =>
                            updatePlanItem(index, {
                              service_id: service.id,
                            })
                          }
                          style={[
                            ui.buttonGhost,
                            {
                              paddingVertical: 6,
                              paddingHorizontal: 9,
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              { fontSize: 11 },
                              selected
                                ? { color: colors.primaryText }
                                : null,
                            ]}
                          >
                            {service.name}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                ) : null}

                <View style={{ flexDirection: "row", gap: 10 }}>
                  <View style={{ flex: 1 }}>
                    <Text style={ui.label}>
                      {tx("planFormUses", "Usos por ciclo")}
                    </Text>
                    <TextInput
                      style={ui.input}
                      value={item.uses_per_cycle}
                      onChangeText={(value) =>
                        updatePlanItem(index, { uses_per_cycle: value })
                      }
                      keyboardType="number-pad"
                      maxLength={3}
                      placeholder="4"
                      placeholderTextColor={colors.placeholder}
                    />
                  </View>
                  <View style={{ flex: 1 }}>
                    <Text style={ui.label}>
                      {tx("planFormInterval", "Intervalo mínimo (dias)")}
                    </Text>
                    <TextInput
                      style={ui.input}
                      value={item.min_interval_days}
                      onChangeText={(value) =>
                        updatePlanItem(index, { min_interval_days: value })
                      }
                      keyboardType="number-pad"
                      maxLength={3}
                      placeholder={tx("planFormOptional", "Opcional")}
                      placeholderTextColor={colors.placeholder}
                    />
                  </View>
                </View>

                <Text style={ui.label}>
                  {tx("planFormWeekdays", "Dias permitidos (opcional)")}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 6,
                    marginBottom: 4,
                  }}
                >
                  {WEEKDAY_VALUES.map((day) => {
                    const selected = item.allowed_weekdays.includes(day);
                    return (
                      <Pressable
                        key={day}
                        accessibilityRole="button"
                        disabled={savingPlan}
                        onPress={() => togglePlanItemWeekday(index, day)}
                        style={[
                          ui.buttonGhost,
                          {
                            paddingVertical: 6,
                            paddingHorizontal: 8,
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            { fontSize: 11 },
                            selected
                              ? { color: colors.primaryText }
                              : null,
                          ]}
                        >
                          {weekdayLabel(day, locale)}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
                {item.allowed_weekdays.length === 0 ? (
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 10,
                      marginBottom: 2,
                    }}
                  >
                    {tx("weekdayAll", "Todos os dias")}
                  </Text>
                ) : null}
              </View>
            ))}

            <Pressable
              accessibilityRole="button"
              disabled={savingPlan || services.length === 0}
              onPress={addPlanItem}
              style={[
                ui.buttonGhost,
                { marginBottom: 12 },
                savingPlan || services.length === 0
                  ? ui.buttonDisabled
                  : null,
              ]}
            >
              <Text style={ui.buttonGhostText}>
                {tx("planFormAddItem", "Adicionar serviço")}
              </Text>
            </Pressable>
          </>
        )}

        {editing ? (
          <View style={{ flexDirection: "row", gap: 8 }}>
            <Pressable
              accessibilityRole="button"
              disabled={savingPlan}
              onPress={() => void handleSavePlan()}
              style={[
                ui.button,
                { flex: 1 },
                savingPlan ? ui.buttonDisabled : null,
              ]}
            >
              <Text style={ui.buttonText}>
                {savingPlan
                  ? tx("planFormSaving", "Salvando…")
                  : tx("planFormSaveChanges", "Salvar alterações")}
              </Text>
            </Pressable>
            <Pressable
              accessibilityRole="button"
              disabled={savingPlan}
              onPress={cancelEditPlan}
              style={[
                ui.buttonGhost,
                { flex: 1 },
                savingPlan ? ui.buttonDisabled : null,
              ]}
            >
              <Text style={ui.buttonGhostText}>
                {t("common.cancel", "Cancelar")}
              </Text>
            </Pressable>
          </View>
        ) : (
          <Pressable
            accessibilityRole="button"
            disabled={savingPlan || services.length === 0}
            onPress={() => void handleSavePlan()}
            style={[
              ui.button,
              savingPlan || services.length === 0
                ? ui.buttonDisabled
                : null,
            ]}
          >
            <Text style={ui.buttonText}>
              {savingPlan
                ? tx("planFormSaving", "Salvando…")
                : tx("planFormCreate", "Criar plano")}
            </Text>
          </Pressable>
        )}
      </View>
    );
  }

  function renderPlans() {
    return (
      <>
        {editingPlan ? renderPlanForm("edit") : null}
        <View style={ui.spaceBetween}>
          <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
            {tx("plansTitle", "Planos")}
          </Text>
          <Text style={{ color: colors.muted, fontSize: 11 }}>
            {interpolate(tx("plansCount", "{count} plano(s)"), {
              count: plans.length,
            })}
          </Text>
        </View>
        <View style={{ height: 10 }} />
        {plans.length === 0 ? (
          <Text style={ui.empty}>
            {tx("plansEmpty", "Nenhum plano cadastrado.")}
          </Text>
        ) : (
          plans.map((plan) => {
            const busy = busyId === `plan:${plan.id}`;
            const tone = plan.is_active
              ? {
                  background: colors.successSoft,
                  color: colors.success,
                }
              : {
                  background: colors.neutralSoft,
                  color: colors.muted,
                };
            return (
              <View key={plan.id} style={ui.card}>
                <View style={ui.spaceBetween}>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 14,
                        fontWeight: "700",
                      }}
                    >
                      {plan.name}
                    </Text>
                    {plan.description ? (
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 11,
                          marginTop: 2,
                        }}
                      >
                        {plan.description}
                      </Text>
                    ) : null}
                  </View>
                  <Text
                    style={{
                      backgroundColor: tone.background,
                      color: tone.color,
                      borderRadius: 999,
                      paddingHorizontal: 8,
                      paddingVertical: 3,
                      fontSize: 10,
                      fontWeight: "700",
                      overflow: "hidden",
                    }}
                  >
                    {plan.is_active
                      ? tx("planActive", "Ativo")
                      : tx("planInactive", "Inativo")}
                  </Text>
                </View>

                <Text
                  style={{
                    color: colors.text,
                    fontSize: 13,
                    fontWeight: "700",
                    marginTop: 8,
                  }}
                >
                  {formatPrice(plan.price)}{" "}
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      fontWeight: "600",
                    }}
                  >
                    {billingCycleSuffix(plan.billing_cycle, locale)}
                  </Text>
                </Text>

                <View style={{ marginTop: 6 }}>
                  {plan.items.length === 0 ? (
                    <Text style={{ color: colors.muted, fontSize: 11 }}>
                      —
                    </Text>
                  ) : (
                    plan.items.map((item) => (
                      <Text
                        key={item.id}
                        style={{
                          color: colors.muted,
                          fontSize: 11,
                          lineHeight: 17,
                        }}
                      >
                        •{" "}
                        {formatPlanItemLabel(
                          item,
                          serviceNames.get(item.service_id) ??
                            tx("serviceFallback", "Serviço"),
                          locale,
                        )}
                      </Text>
                    ))
                  )}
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
                    accessibilityRole="button"
                    disabled={busy}
                    onPress={() => startEditPlan(plan)}
                    style={[
                      ui.buttonGhost,
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text style={ui.buttonGhostText}>
                      {tx("planEdit", "Editar")}
                    </Text>
                  </Pressable>
                  <Pressable
                    accessibilityRole="button"
                    disabled={busy}
                    onPress={() => void handleTogglePlan(plan)}
                    style={[
                      ui.buttonGhost,
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text style={ui.buttonGhostText}>
                      {busy
                        ? t("common.wait", "Aguarde…")
                        : plan.is_active
                          ? tx("planDeactivate", "Desativar")
                          : tx("planActivate", "Ativar")}
                    </Text>
                  </Pressable>
                  <Pressable
                    accessibilityRole="button"
                    disabled={busy}
                    onPress={() => confirmDeletePlan(plan)}
                    style={[
                      ui.buttonGhost,
                      { borderColor: colors.dangerBorder },
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text
                      style={[
                        ui.buttonGhostText,
                        { color: colors.danger },
                      ]}
                    >
                      {tx("planDelete", "Excluir")}
                    </Text>
                  </Pressable>
                </View>
              </View>
            );
          })
        )}
      </>
    );
  }

  function renderContract() {
    const canSubmit =
      !savingContract &&
      Boolean(contractClientId) &&
      Boolean(contractPlanId) &&
      activePlans.length > 0 &&
      clients.length > 0;
    return (
      <View style={ui.card}>
        <Text style={ui.sectionTitle}>
          {tx("contractTitle", "Contratar para cliente")}
        </Text>

        <Text style={ui.label}>
          {tx("contractClient", "Cliente")}
        </Text>
        <TextInput
          style={ui.input}
          value={clientSearch}
          onChangeText={setClientSearch}
          placeholder={tx("contractSearchClient", "Buscar cliente")}
          placeholderTextColor={colors.placeholder}
        />
        {clients.length === 0 ? (
          <Text style={[ui.empty, { marginBottom: 12 }]}>
            {tx("contractNoClients", "Nenhum cliente encontrado.")}
          </Text>
        ) : filteredClients.length === 0 ? (
          <Text style={[ui.empty, { marginBottom: 12 }]}>
            {tx("contractNoClients", "Nenhum cliente encontrado.")}
          </Text>
        ) : (
          visibleClients.map((client) => {
            const selected = contractClientId === client.id;
            return (
              <Pressable
                key={client.id}
                accessibilityRole="button"
                onPress={() => setContractClientId(client.id)}
                style={{
                  borderWidth: 1,
                  borderColor: selected ? colors.primary : colors.border,
                  backgroundColor: selected
                    ? colors.primarySoft
                    : colors.inputBg,
                  borderRadius: 10,
                  paddingHorizontal: 12,
                  paddingVertical: 10,
                  marginBottom: 8,
                }}
              >
                <Text
                  style={{
                    color: selected ? colors.primaryText : colors.text,
                    fontSize: 13,
                    fontWeight: selected ? "700" : "500",
                  }}
                >
                  {client.full_name}
                </Text>
              </Pressable>
            );
          })
        )}
        {filteredClients.length > visibleClients.length ? (
          <Text
            style={{
              color: colors.muted,
              fontSize: 11,
              marginBottom: 10,
            }}
          >
            {interpolate(
              tx(
                "contractMoreClients",
                "Mostrando {shown} de {total}. Refine a busca.",
              ),
              {
                shown: visibleClients.length,
                total: filteredClients.length,
              },
            )}
          </Text>
        ) : null}

        <Text style={[ui.label, { marginTop: 8 }]}>
          {tx("contractPlan", "Plano")}
        </Text>
        {activePlans.length === 0 ? (
          <Text style={[ui.empty, { marginBottom: 12 }]}>
            {tx(
              "contractNoPlans",
              "Nenhum plano ativo disponível. Crie ou ative um plano.",
            )}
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
            {activePlans.map((plan) => {
              const selected = contractPlanId === plan.id;
              return (
                <Pressable
                  key={plan.id}
                  accessibilityRole="button"
                  onPress={() => setContractPlanId(plan.id)}
                  style={[
                    ui.buttonGhost,
                    {
                      borderColor: selected ? colors.primary : colors.border,
                      backgroundColor: selected
                        ? colors.primarySoft
                        : "transparent",
                    },
                  ]}
                >
                  <Text
                    style={[
                      ui.buttonGhostText,
                      selected ? { color: colors.primaryText } : null,
                    ]}
                  >
                    {plan.name} · {formatPrice(plan.price)}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        )}

        <Pressable
          accessibilityRole="button"
          disabled={!canSubmit}
          onPress={() => void handleContract()}
          style={[ui.button, !canSubmit ? ui.buttonDisabled : null]}
        >
          <Text style={ui.buttonText}>
            {savingContract
              ? tx("contractSubmitting", "Ativando…")
              : tx("contractSubmit", "Ativar assinatura")}
          </Text>
        </Pressable>
      </View>
    );
  }

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void load("refresh")}
          tintColor={colors.primaryText}
        />
      }
    >
      {renderBack()}
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          <Text style={ui.title}>{tx("title", "Assinaturas")}</Text>
          <Text style={ui.subtitle}>
            {tx(
              "subtitle",
              "Assinantes, planos e contratação de assinaturas.",
            )}
          </Text>
        </View>
      </View>

      <View
        style={{
          flexDirection: "row",
          flexWrap: "wrap",
          gap: 8,
          marginBottom: 14,
        }}
      >
        {SECTIONS.map((item) => {
          const selected = section === item.key;
          return (
            <Pressable
              key={item.key}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              onPress={() => selectSection(item.key)}
              style={[
                ui.buttonGhost,
                {
                  borderColor: selected ? colors.primary : colors.border,
                  backgroundColor: selected
                    ? colors.primarySoft
                    : "transparent",
                },
              ]}
            >
              <Text
                style={[
                  ui.buttonGhostText,
                  selected ? { color: colors.primaryText } : null,
                ]}
              >
                {tx(item.labelKey, item.fallback)}
              </Text>
            </Pressable>
          );
        })}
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
      ) : (
        <>
          {section === "subscribers" ? renderSubscribers() : null}
          {section === "plans" ? renderPlans() : null}
          {section === "contract" ? renderContract() : null}
          {section === "new-plan" ? renderPlanForm("create") : null}
        </>
      )}
    </ScrollView>
  );
}
