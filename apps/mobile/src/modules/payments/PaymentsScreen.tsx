import { useCallback, useEffect, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  View,
} from "react-native";

import type { Me } from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import {
  formatDateLabel,
  formatPrice,
  formatTime,
} from "../../format";
import { useI18n } from "../../I18nProvider";
import { interpolate } from "../../i18n";
import { useTheme } from "../../ThemeProvider";
import {
  confirmAdminPayment,
  getAdminPayments,
  type AdminPayment,
} from "./api";
import {
  canAccessPayments,
  paymentConfirmMessage,
  paymentFilterStatus,
  paymentMomentIso,
  paymentOriginLabel,
  paymentStatusLabel,
  paymentStatusTone,
  type PaymentFilter,
} from "./helpers";
import { paymentsText } from "./i18n";

export function PaymentsScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { t, locale } = useI18n();
  const tx = useCallback(
    (key: string, fallback?: string) => paymentsText(locale, key, fallback),
    [locale],
  );
  const allowed = canAccessPayments(me);

  const [filter, setFilter] = useState<PaymentFilter>("PENDING");
  const [payments, setPayments] = useState<AdminPayment[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(
    async (mode: "initial" | "refresh" = "initial") => {
      if (!allowed) return;
      if (mode === "refresh") setRefreshing(true);
      else setLoading(true);
      try {
        const data = await getAdminPayments(paymentFilterStatus(filter));
        setPayments(data);
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setPayments([]);
        } else {
          setError(
            friendlyApiError(
              err,
              tx("loadError", "Falha ao carregar cobranças."),
              {
                403: tx(
                  "restrictedText",
                  "Acesso restrito a gestores e administradores.",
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
    [allowed, filter, tx],
  );

  useEffect(() => {
    // Carga inicial e ao alternar o filtro de cobranças.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load("initial");
  }, [load]);

  function selectFilter(next: PaymentFilter) {
    setFilter(next);
    setError(null);
    setNotice(null);
  }

  async function handleConfirm(payment: AdminPayment) {
    setBusyId(payment.id);
    setError(null);
    setNotice(null);
    try {
      const updated = await confirmAdminPayment(payment.id);
      setPayments((current) => {
        if (filter === "PENDING" && updated.status !== "PENDING") {
          return current.filter((item) => item.id !== updated.id);
        }
        return current.map((item) =>
          item.id === updated.id ? updated : item,
        );
      });
      setNotice(
        tx("confirmed", "Pagamento confirmado e compromisso liberado."),
      );
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          tx("confirmError", "Falha ao confirmar pagamento."),
          {
            403: tx(
              "restrictedText",
              "Acesso restrito a gestores e administradores.",
            ),
            404: tx("notFoundError", "Cobrança não encontrada."),
            409: tx("conflictError", "Cobrança não está pendente."),
          },
        ),
      );
    } finally {
      setBusyId(null);
    }
  }

  function confirmPayment(payment: AdminPayment) {
    Alert.alert(
      tx("confirmTitle", "Confirmar pagamento Pix"),
      paymentConfirmMessage(payment, locale),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: tx("confirmButton", "Confirmar Pix"),
          onPress: () => void handleConfirm(payment),
        },
      ],
    );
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
            <Text style={ui.title}>{tx("title", "Sinais Pix")}</Text>
          </View>
        </View>
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>
            {tx("restrictedTitle", "Acesso restrito")}
          </Text>
          <Text style={ui.subtitle}>
            {tx(
              "restrictedText",
              "Acesso restrito a gestores e administradores.",
            )}
          </Text>
        </View>
      </ScrollView>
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
          <Text style={ui.title}>{tx("title", "Sinais Pix")}</Text>
          <Text style={ui.subtitle}>
            {tx(
              "subtitle",
              "Acompanhe cobranças pendentes e confirme pagamentos recebidos fora do gateway.",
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
        {(["PENDING", "ALL"] as PaymentFilter[]).map((item) => {
          const selected = filter === item;
          return (
            <Pressable
              key={item}
              accessibilityRole="tab"
              accessibilityState={{ selected }}
              onPress={() => selectFilter(item)}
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
                {item === "PENDING"
                  ? tx("filterPending", "Pendentes")
                  : tx("filterAll", "Todas")}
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

      <View style={ui.spaceBetween}>
        <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
          {tx("chargesTitle", "Cobranças")}
        </Text>
        <Text style={{ color: colors.muted, fontSize: 11 }}>
          {interpolate(tx("count", "{count} cobrança(s)"), {
            count: payments.length,
          })}
        </Text>
      </View>
      <View style={{ height: 10 }} />

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : payments.length === 0 ? (
        <Text style={ui.empty}>
          {filter === "PENDING"
            ? tx("emptyPending", "Nenhuma cobrança pendente.")
            : tx("emptyAll", "Nenhuma cobrança.")}
        </Text>
      ) : (
        payments.map((payment) => {
          const tone = paymentStatusTone(payment.status, colors);
          const busy = busyId === payment.id;
          const momentIso = paymentMomentIso(payment);
          const momentDate = formatDateLabel(momentIso.slice(0, 10));
          const momentTime = formatTime(momentIso);
          const momentLabel = payment.paid_at
            ? interpolate(
                tx("paidAt", "Pago em {date} às {time}"),
                { date: momentDate, time: momentTime },
              )
            : interpolate(
                tx("expiresAt", "Expira em {date} às {time}"),
                { date: momentDate, time: momentTime },
              );
          return (
            <View key={payment.id} style={ui.card}>
              <View style={ui.spaceBetween}>
                <View style={{ flex: 1 }}>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 14,
                      fontWeight: "700",
                    }}
                  >
                    {payment.client_name}
                  </Text>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 10,
                      marginTop: 2,
                    }}
                  >
                    {paymentOriginLabel(payment, locale)} ·{" "}
                    {payment.provider}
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
                  {paymentStatusLabel(payment.status, locale)}
                </Text>
              </View>

              <Text
                style={{
                  color: colors.text,
                  fontSize: 18,
                  fontWeight: "800",
                  marginTop: 8,
                }}
              >
                {formatPrice(payment.amount)}
              </Text>

              <Text
                style={{
                  color: colors.muted,
                  fontSize: 11,
                  marginTop: 6,
                }}
              >
                {interpolate(
                  tx("createdAt", "Criada em {date} às {time}"),
                  {
                    date: formatDateLabel(
                      payment.created_at.slice(0, 10),
                    ),
                    time: formatTime(payment.created_at),
                  },
                )}
              </Text>
              <Text
                style={{
                  color: payment.paid_at ? colors.success : colors.muted,
                  fontSize: 11,
                  marginTop: 2,
                }}
              >
                {momentLabel}
              </Text>

              {payment.status === "PENDING" ? (
                <Pressable
                  accessibilityRole="button"
                  disabled={busy}
                  onPress={() => confirmPayment(payment)}
                  style={[
                    ui.button,
                    { marginTop: 10 },
                    busy ? ui.buttonDisabled : null,
                  ]}
                >
                  <Text style={ui.buttonText}>
                    {busy
                      ? tx("confirming", "Confirmando…")
                      : tx("confirmButton", "Confirmar Pix")}
                  </Text>
                </Pressable>
              ) : null}
            </View>
          );
        })
      )}
    </ScrollView>
  );
}
