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
  ApiError,
  createService,
  getAppointments,
  getClients,
  getMyCommission,
  getServices,
  getTenantProfile,
  type Appointment,
  type Me,
  type StarterServiceSuggestion,
} from "../api";
import { formatDateLabel, formatPrice, formatTime, todayInTenant } from "../format";
import { useI18n } from "../I18nProvider";
import { interpolate } from "../i18n";
import { hasCapability, terminologyFor } from "../profiles";
import { isManagerRole } from "../tabs";
import { roleLabel, statusLabel, statusTone } from "../theme";
import { useTheme } from "../ThemeProvider";

type StarterItemStatus = "idle" | "adding" | "added" | "error";

type StarterItem = {
  suggestion: StarterServiceSuggestion;
  status: StarterItemStatus;
};

function normalizeServiceName(name: string): string {
  return name.trim().toLowerCase();
}

function StarterServicesCard() {
  const { colors, ui } = useTheme();
  const { t } = useI18n();
  const [items, setItems] = useState<StarterItem[]>([]);
  const [addingName, setAddingName] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadSuggestions() {
      try {
        const [profile, services] = await Promise.all([
          getTenantProfile(),
          getServices(),
        ]);
        if (!active) return;
        const existing = new Set(
          services.map((service) => normalizeServiceName(service.name)),
        );
        const pending = profile.starter_services
          .filter(
            (suggestion) =>
              !existing.has(normalizeServiceName(suggestion.name)),
          )
          .map<StarterItem>((suggestion) => ({
            suggestion,
            status: "idle",
          }));
        setItems(pending);
      } catch {
        // Sugestões são opcionais e não devem quebrar o resumo.
      }
    }
    // Carrega sugestões pendentes do perfil de negócio.
    void loadSuggestions();
    return () => {
      active = false;
    };
  }, []);

  async function handleAdd(suggestion: StarterServiceSuggestion) {
    setAddingName(suggestion.name);
    setItems((current) =>
      current.map((item) =>
        item.suggestion.name === suggestion.name
          ? { ...item, status: "adding" }
          : item,
      ),
    );
    try {
      await createService({
        name: suggestion.name,
        description: suggestion.description,
        duration_minutes: suggestion.duration_minutes,
        buffer_minutes: suggestion.buffer_minutes,
        price: suggestion.price,
        cost: suggestion.cost,
        requires_deposit: false,
        deposit_amount: null,
        show_average_price: true,
        is_active: true,
      });
      setItems((current) =>
        current.map((item) =>
          item.suggestion.name === suggestion.name
            ? { ...item, status: "added" }
            : item,
        ),
      );
    } catch {
      setItems((current) =>
        current.map((item) =>
          item.suggestion.name === suggestion.name
            ? { ...item, status: "error" }
            : item,
        ),
      );
    } finally {
      setAddingName(null);
    }
  }

  if (items.length === 0) return null;
  if (!items.some((item) => item.status !== "added")) return null;

  return (
    <View style={ui.card}>
      <Text style={{ color: colors.text, fontSize: 14, fontWeight: "700" }}>
        {t(
          "onboarding.starter.title",
          "Comece com sugestões para o seu negócio",
        )}
      </Text>
      <Text
        style={{
          color: colors.muted,
          fontSize: 11,
          lineHeight: 17,
          marginTop: 3,
        }}
      >
        {t(
          "onboarding.starter.subtitle",
          "Selecione serviços iniciais para adicionar ao seu catálogo.",
        )}
      </Text>
      {items.map(({ suggestion, status }) => {
        const disabled = addingName !== null || status === "added";
        const label =
          status === "adding"
            ? t("onboarding.starter.adding", "Adicionando…")
            : status === "added"
              ? t("onboarding.starter.added", "Adicionado")
              : t("onboarding.starter.add", "Adicionar");
        return (
          <View
            key={suggestion.name}
            style={{
              marginTop: 12,
              paddingTop: 12,
              borderTopColor: colors.divider,
              borderTopWidth: 1,
            }}
          >
            <View style={ui.spaceBetween}>
              <View style={{ flex: 1 }}>
                <Text
                  style={{
                    color: colors.text,
                    fontSize: 13,
                    fontWeight: "700",
                  }}
                >
                  {suggestion.name}
                </Text>
                <Text
                  style={{ color: colors.muted, fontSize: 11, marginTop: 2 }}
                >
                  {interpolate(
                    t("onboarding.starter.minutes", "{minutes} min"),
                    { minutes: suggestion.duration_minutes },
                  )}{" "}
                  · {formatPrice(suggestion.price)}
                </Text>
                {suggestion.description ? (
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 10,
                      marginTop: 2,
                    }}
                  >
                    {suggestion.description}
                  </Text>
                ) : null}
              </View>
              <Pressable
                disabled={disabled}
                onPress={() => void handleAdd(suggestion)}
                style={[
                  ui.buttonGhost,
                  { borderColor: colors.primaryBorder },
                  disabled ? ui.buttonDisabled : null,
                ]}
              >
                <Text
                  style={[ui.buttonGhostText, { color: colors.primaryText }]}
                >
                  {label}
                </Text>
              </Pressable>
            </View>
            {status === "error" ? (
              <Text style={ui.error}>
                {t(
                  "onboarding.starter.error",
                  "Não foi possível adicionar o serviço.",
                )}
              </Text>
            ) : null}
          </View>
        );
      })}
    </View>
  );
}

export function HomeScreen({
  me,
  onOpenAgenda,
  onOpenClients,
  onOpenProfile,
  onOpenCommand,
}: {
  me: Me;
  onOpenAgenda: () => void;
  onOpenClients: () => void;
  onOpenProfile: () => void;
  onOpenCommand: () => void;
}) {
  const { colors, ui } = useTheme();
  const { t, locale } = useI18n();
  const today = todayInTenant();
  const monthStart = `${today.slice(0, 7)}-01`;
  const [appointments, setAppointments] = useState<Appointment[]>([]);
  const [clientsCount, setClientsCount] = useState(0);
  const [commission, setCommission] = useState("0.00");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (refresh = false) => {
      if (refresh) setRefreshing(true);
      try {
        const [agenda, clients, mine] = await Promise.all([
          getAppointments(today),
          getClients(),
          getMyCommission(monthStart, today),
        ]);
        setAppointments(agenda);
        setClientsCount(clients.length);
        setCommission(mine.total);
        setError(null);
      } catch (err) {
        setError(
          err instanceof ApiError
            ? err.message
            : t("home.loadError", "Falha ao carregar resumo."),
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [monthStart, t, today],
  );

  useEffect(() => {
    // Carga inicial do resumo.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const terminology = terminologyFor(me);
  const customersLabel = t(
    `terms.customer.plural.${terminology.customer_term}`,
    terminology.customer_term === "PATIENT" ? "Pacientes" : "Clientes",
  );
  const usesMedicalRecords = hasCapability(me, "medical_records");

  const completed = appointments.filter(
    (item) => item.status === "COMPLETED",
  ).length;
  const checkedIn = appointments.filter((item) => item.checked_in_at).length;
  const next = appointments
    .filter(
      (item) =>
        !["CANCELLED", "EXPIRED", "NO_SHOW"].includes(item.status),
    )
    .slice(0, 4);

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => load(true)}
          tintColor={colors.primaryText}
        />
      }
    >
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          <Text style={{ color: colors.primaryText, fontSize: 11, fontWeight: "700" }}>
            {roleLabel(me.role, locale)} · {formatDateLabel(today)}
          </Text>
          <Text style={ui.title}>
            {interpolate(t("home.greeting", "Olá, {name}"), {
              name: me.full_name.split(" ")[0],
            })}
          </Text>
          <Text style={ui.subtitle}>
            {t(
              "home.subtitle",
              "Seu resumo de hoje e os próximos atendimentos.",
            )}
          </Text>
        </View>
        <View
          style={{
            width: 44,
            height: 44,
            borderRadius: 15,
            backgroundColor: colors.primarySoft,
            alignItems: "center",
            justifyContent: "center",
          }}
        >
          <Text style={{ color: colors.primaryText, fontSize: 16, fontWeight: "800" }}>
            {me.full_name
              .split(" ")
              .slice(0, 2)
              .map((part) => part[0])
              .join("")
              .toUpperCase()}
          </Text>
        </View>
      </View>

      {error ? <Text style={ui.error}>{error}</Text> : null}

      {loading ? (
        <ActivityIndicator color={colors.primaryText} />
      ) : (
        <>
          <View style={{ flexDirection: "row", gap: 8, marginBottom: 14 }}>
            <View style={[ui.card, { flex: 1, marginBottom: 0 }]}>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {t("home.todayLabel", "HOJE")}
              </Text>
              <Text style={{ color: colors.text, fontSize: 24, fontWeight: "800" }}>
                {appointments.length}
              </Text>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {interpolate(
                  t("home.completedCount", "{count} concluído(s)"),
                  { count: completed },
                )}
              </Text>
            </View>
            <View style={[ui.card, { flex: 1, marginBottom: 0 }]}>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {t("home.arrivedLabel", "CHEGARAM")}
              </Text>
              <Text style={{ color: colors.text, fontSize: 24, fontWeight: "800" }}>
                {checkedIn}
              </Text>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {t("home.checkInDigital", "check-in digital")}
              </Text>
            </View>
            <View style={[ui.card, { flex: 1, marginBottom: 0 }]}>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {t("home.commissionLabel", "COMISSÃO")}
              </Text>
              <Text
                style={{ color: colors.success, fontSize: 17, fontWeight: "800" }}
              >
                {formatPrice(commission)}
              </Text>
              <Text style={{ color: colors.muted, fontSize: 9 }}>
                {t("home.monthSuffix", "no mês")}
              </Text>
            </View>
          </View>

          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 18,
            }}
          >
            <Pressable
              onPress={onOpenAgenda}
              style={[ui.button, { flexGrow: 1, flexBasis: "45%" }]}
            >
              <Text style={ui.buttonText}>
                {t("home.openAgenda", "Abrir agenda")}
              </Text>
            </Pressable>
            <Pressable
              onPress={onOpenClients}
              style={[ui.buttonGhost, { flexGrow: 1, flexBasis: "45%" }]}
            >
              <Text style={ui.buttonGhostText}>{customersLabel}</Text>
            </Pressable>
            <Pressable
              onPress={onOpenCommand}
              style={[ui.buttonGhost, { flexGrow: 1, flexBasis: "45%" }]}
            >
              <Text style={ui.buttonGhostText}>
                ✦ {t("home.command", "Comando")}
              </Text>
            </Pressable>
            <Pressable
              onPress={onOpenProfile}
              style={[ui.buttonGhost, { flexGrow: 1, flexBasis: "45%" }]}
            >
              <Text style={ui.buttonGhostText}>
                {t("home.profile", "Perfil")}
              </Text>
            </Pressable>
          </View>

          {isManagerRole(me.role) ? <StarterServicesCard /> : null}

          <Text style={ui.sectionTitle}>
            {t("home.upcomingTitle", "Próximos atendimentos")}
          </Text>
          {next.length === 0 ? (
            <Text style={ui.empty}>
              {t(
                "home.upcomingEmpty",
                "Nenhum atendimento restante hoje. Aproveite para revisar sua comissão ou cadastrar clientes.",
              )}
            </Text>
          ) : (
            next.map((appointment) => {
              const tone = statusTone(appointment.status, colors);
              return (
                <View
                  key={appointment.id}
                  style={[ui.card, { flexDirection: "row", gap: 10 }]}
                >
                  <View
                    style={{
                      width: 48,
                      borderRadius: 12,
                      backgroundColor: colors.primarySoft,
                      alignItems: "center",
                      justifyContent: "center",
                      paddingVertical: 8,
                    }}
                  >
                    <Text
                      style={{
                        color: colors.primaryText,
                        fontSize: 12,
                        fontWeight: "800",
                      }}
                    >
                      {formatTime(appointment.starts_at)}
                    </Text>
                  </View>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 13,
                        fontWeight: "700",
                      }}
                    >
                      {appointment.client_name}
                    </Text>
                    <Text style={{ color: colors.muted, fontSize: 11 }}>
                      {appointment.service_name}
                    </Text>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 6,
                        marginTop: 6,
                      }}
                    >
                      <Text
                        style={{
                          backgroundColor: tone.background,
                          color: tone.color,
                          borderRadius: 999,
                          paddingHorizontal: 7,
                          paddingVertical: 2,
                          fontSize: 9,
                          fontWeight: "700",
                        }}
                      >
                        {statusLabel(appointment.status, locale)}
                      </Text>
                      {appointment.checked_in_at ? (
                        <Text
                          style={{
                            backgroundColor: colors.successStrong,
                            color: colors.success,
                            borderRadius: 999,
                            paddingHorizontal: 7,
                            paddingVertical: 2,
                            fontSize: 9,
                            fontWeight: "700",
                          }}
                        >
                          {t("home.arrived", "Chegou")}
                        </Text>
                      ) : null}
                    </View>
                  </View>
                </View>
              );
            })
          )}

          <View style={[ui.card, { marginTop: 10 }]}>
            <Text style={{ color: colors.text, fontSize: 13, fontWeight: "700" }}>
              {interpolate(
                t("home.clientsCount", "{count} cliente(s) na base"),
                { count: clientsCount },
              )}
            </Text>
            <Text style={{ color: colors.muted, fontSize: 11, marginTop: 3 }}>
              {usesMedicalRecords
                ? t(
                    "home.medicalProfileNote",
                    "Seu perfil usa prontuário e ficha clínica.",
                  )
                : t(
                    "home.commercialProfileNote",
                    "Seu perfil usa ficha comercial, sem prontuário clínico.",
                  )}
            </Text>
          </View>
        </>
      )}
    </ScrollView>
  );
}
