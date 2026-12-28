import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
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
  formatTime,
  TENANT_TIME_ZONE,
  todayInTenant,
} from "../../format";
import { useI18n } from "../../I18nProvider";
import { interpolate } from "../../i18n";
import { useTheme } from "../../ThemeProvider";
import { getWaitingRoom, type WaitingRoomItem } from "./api";
import {
  canAccessWaitingRoom,
  formatWaitingDuration,
  sortWaitingItems,
  waitingMinutes,
  WAITING_ROOM_REFRESH_MS,
} from "./helpers";
import { waitingRoomText } from "./i18n";

const CLOCK_TICK_MS = 15_000;

export function WaitingRoomScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const tx = useCallback(
    (key: string, fallback?: string) =>
      waitingRoomText(locale, key, fallback),
    [locale],
  );
  const allowed = canAccessWaitingRoom(me);
  const today = useMemo(() => todayInTenant(), []);

  const [items, setItems] = useState<WaitingRoomItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null);

  const load = useCallback(
    async (mode: "initial" | "manual" | "auto" = "auto") => {
      if (!allowed) return;
      if (mode === "manual") setRefreshing(true);
      else if (mode === "initial") setLoading(true);
      try {
        const data = await getWaitingRoom(today);
        setItems(data);
        setUpdatedAt(new Date());
        setNow(Date.now());
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setItems([]);
        } else {
          setError(
            friendlyApiError(
              err,
              tx(
                "loadError",
                "Não foi possível atualizar a sala de espera.",
              ),
              {
                403: tx(
                  "restrictedText",
                  "A sala de espera está disponível para gestão e para quem possui acesso ao atendimento (inbox) da clínica, com a capability de sala de espera habilitada.",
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
    [allowed, today, tx],
  );

  useEffect(() => {
    if (!allowed || forbidden) return;
    // Carga inicial, atualização automática (30s) e relógio de espera.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load("initial");
    const refreshTimer = setInterval(() => {
      void load("auto");
    }, WAITING_ROOM_REFRESH_MS);
    const clockTimer = setInterval(() => {
      setNow(Date.now());
    }, CLOCK_TICK_MS);
    return () => {
      clearInterval(refreshTimer);
      clearInterval(clockTimer);
    };
  }, [allowed, forbidden, load]);

  const checkedIn = useMemo(() => sortWaitingItems(items), [items]);
  const clockLabel = useMemo(
    () =>
      new Intl.DateTimeFormat(locale, {
        hour: "2-digit",
        minute: "2-digit",
        second: "2-digit",
        timeZone: TENANT_TIME_ZONE,
      }).format(new Date(now)),
    [locale, now],
  );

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
            <Text style={ui.title}>{tx("title", "Sala de espera")}</Text>
          </View>
        </View>
        <View style={ui.card}>
          <Text style={ui.sectionTitle}>
            {tx("restrictedTitle", "Acesso restrito")}
          </Text>
          <Text style={ui.subtitle}>
            {tx(
              "restrictedText",
              "A sala de espera está disponível para gestão e para quem possui acesso ao atendimento (inbox) da clínica, com a capability de sala de espera habilitada.",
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
          onRefresh={() => void load("manual")}
          tintColor={colors.primaryText}
        />
      }
    >
      {renderBack()}
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          <Text
            style={{
              color: colors.primaryText,
              fontSize: 11,
              fontWeight: "800",
              letterSpacing: 0.6,
              marginBottom: 4,
            }}
          >
            {tx("badgeTv", "Modo TV").toUpperCase()}
          </Text>
          <Text style={[ui.title, { fontSize: 30 }]}>
            {tx("title", "Sala de espera")}
          </Text>
          <Text style={[ui.subtitle, { fontSize: 15, lineHeight: 22 }]}>
            {interpolate(
              tx(
                "headerSummary",
                "{date} · {count} cliente(s) aguardando · {time}",
              ),
              {
                date: formatDateLabel(today),
                count: checkedIn.length,
                time: clockLabel,
              },
            )}
          </Text>
        </View>
      </View>

      <Pressable
        accessibilityRole="button"
        disabled={refreshing}
        onPress={() => void load("manual")}
        style={[
          ui.buttonGhost,
          { alignSelf: "flex-start", marginBottom: 14 },
          refreshing ? ui.buttonDisabled : null,
        ]}
      >
        <Text style={ui.buttonGhostText}>
          {refreshing
            ? tx("refreshing", "Atualizando…")
            : tx("refreshNow", "Atualizar agora")}
        </Text>
      </Pressable>

      {error ? <Text style={ui.error}>{error}</Text> : null}

      {loading && items.length === 0 ? (
        <View style={{ alignItems: "center", paddingVertical: 24 }}>
          <ActivityIndicator color={colors.primaryText} />
          <Text
            style={{
              color: colors.muted,
              fontSize: 13,
              marginTop: 8,
            }}
          >
            {tx("loading", "Carregando sala de espera…")}
          </Text>
        </View>
      ) : checkedIn.length === 0 ? (
        <View
          style={[
            ui.card,
            { alignItems: "center", paddingVertical: 28 },
          ]}
        >
          <Text
            style={{
              fontSize: 36,
              color: colors.primaryText,
              marginBottom: 8,
            }}
          >
            ⌂
          </Text>
          <Text
            style={{
              color: colors.text,
              fontSize: 20,
              fontWeight: "800",
              textAlign: "center",
            }}
          >
            {tx("emptyTitle", "Nenhum cliente aguardando agora")}
          </Text>
          <Text
            style={{
              color: colors.muted,
              fontSize: 14,
              lineHeight: 20,
              textAlign: "center",
              marginTop: 8,
            }}
          >
            {interpolate(
              tx(
                "emptyText",
                "Os check-ins do dia aparecem aqui automaticamente a cada {seconds} segundos.",
              ),
              { seconds: WAITING_ROOM_REFRESH_MS / 1000 },
            )}
          </Text>
        </View>
      ) : (
        <View
          style={{
            flexDirection: "row",
            flexWrap: "wrap",
            gap: 12,
          }}
        >
          {checkedIn.map((item) => {
            const minutes = waitingMinutes(item.checked_in_at, now);
            return (
              <View
                key={item.id}
                style={[
                  ui.card,
                  {
                    flexGrow: 1,
                    flexBasis: "45%",
                    minWidth: 260,
                    marginBottom: 0,
                    padding: 18,
                  },
                ]}
              >
                <View
                  style={[
                    ui.spaceBetween,
                    { alignItems: "flex-start" },
                  ]}
                >
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 28,
                      fontWeight: "800",
                      flex: 1,
                      letterSpacing: -0.4,
                    }}
                  >
                    {item.client_display_name}
                  </Text>
                  <View
                    style={{
                      backgroundColor: colors.primarySoft,
                      borderColor: colors.primaryBorder,
                      borderWidth: 1,
                      borderRadius: 999,
                      paddingHorizontal: 12,
                      paddingVertical: 6,
                    }}
                  >
                    <Text
                      style={{
                        color: colors.primaryText,
                        fontSize: 18,
                        fontWeight: "800",
                      }}
                    >
                      {formatWaitingDuration(minutes, locale)}
                    </Text>
                  </View>
                </View>
                <View style={{ marginTop: 14, gap: 4 }}>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 16,
                      fontWeight: "600",
                    }}
                  >
                    {interpolate(
                      tx("scheduledFor", "Agendado para {time}"),
                      { time: formatTime(item.starts_at) },
                    )}
                  </Text>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 15,
                    }}
                  >
                    {interpolate(
                      tx("checkinAt", "Check-in às {time}"),
                      { time: formatTime(item.checked_in_at) },
                    )}
                  </Text>
                </View>
              </View>
            );
          })}
        </View>
      )}

      <Text
        style={{
          color: colors.muted,
          fontSize: 11,
          lineHeight: 17,
          marginTop: 16,
        }}
      >
        {interpolate(
          tx(
            "footer",
            "Modo TV: nomes abreviados e detalhes do procedimento ocultos. · Atualização automática a cada {seconds}s",
          ),
          { seconds: WAITING_ROOM_REFRESH_MS / 1000 },
        )}
        {updatedAt
          ? ` · ${interpolate(
              tx("lastUpdated", "última atualização {time}"),
              { time: formatTime(updatedAt.toISOString()) },
            )}`
          : ""}
      </Text>
    </ScrollView>
  );
}
