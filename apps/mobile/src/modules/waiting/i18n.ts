import { getActiveLocale, type Locale } from "../../i18n";

const ptBR: Record<string, string> = {
  title: "Sala de espera",
  back: "← Voltar",
  restrictedTitle: "Acesso restrito",
  restrictedText:
    "A sala de espera está disponível para gestão e para quem possui acesso ao atendimento (inbox) da clínica, com a capability de sala de espera habilitada.",
  loadError: "Não foi possível atualizar a sala de espera.",
  badgeTv: "Modo TV",
  headerSummary: "{date} · {count} cliente(s) aguardando · {time}",
  refreshNow: "Atualizar agora",
  refreshing: "Atualizando…",
  loading: "Carregando sala de espera…",
  emptyTitle: "Nenhum cliente aguardando agora",
  emptyText:
    "Os check-ins do dia aparecem aqui automaticamente a cada {seconds} segundos.",
  waitMinutes: "{minutes} min",
  scheduledFor: "Agendado para {time}",
  checkinAt: "Check-in às {time}",
  footer:
    "Modo TV: nomes abreviados e detalhes do procedimento ocultos. · Atualização automática a cada {seconds}s",
  lastUpdated: "última atualização {time}",
};

const enUS: Record<string, string> = {
  title: "Waiting room",
  back: "← Back",
  restrictedTitle: "Restricted access",
  restrictedText:
    "The waiting room is available to management and to those with access to the clinic's support inbox, with the waiting room capability enabled.",
  loadError: "Could not refresh the waiting room.",
  badgeTv: "TV mode",
  headerSummary: "{date} · {count} client(s) waiting · {time}",
  refreshNow: "Refresh now",
  refreshing: "Refreshing…",
  loading: "Loading waiting room…",
  emptyTitle: "No clients waiting right now",
  emptyText:
    "Today's check-ins appear here automatically every {seconds} seconds.",
  waitMinutes: "{minutes} min",
  scheduledFor: "Scheduled for {time}",
  checkinAt: "Checked in at {time}",
  footer:
    "TV mode: abbreviated names and hidden procedure details. · Auto refresh every {seconds}s",
  lastUpdated: "last updated {time}",
};

const esES: Record<string, string> = {
  title: "Sala de espera",
  back: "← Volver",
  restrictedTitle: "Acceso restringido",
  restrictedText:
    "La sala de espera está disponible para la gestión y para quienes tienen acceso a la atención (inbox) de la clínica, con la capability de sala de espera habilitada.",
  loadError: "No se pudo actualizar la sala de espera.",
  badgeTv: "Modo TV",
  headerSummary: "{date} · {count} cliente(s) esperando · {time}",
  refreshNow: "Actualizar ahora",
  refreshing: "Actualizando…",
  loading: "Cargando sala de espera…",
  emptyTitle: "Ningún cliente esperando ahora",
  emptyText:
    "Los check-ins del día aparecen aquí automáticamente cada {seconds} segundos.",
  waitMinutes: "{minutes} min",
  scheduledFor: "Agendado para {time}",
  checkinAt: "Check-in a las {time}",
  footer:
    "Modo TV: nombres abreviados y detalles del procedimiento ocultos. · Actualización automática cada {seconds}s",
  lastUpdated: "última actualización {time}",
};

const DICTIONARIES: Record<Locale, Record<string, string>> = {
  "pt-BR": ptBR,
  "en-US": enUS,
  "es-ES": esES,
};

export function waitingRoomText(
  locale: Locale = getActiveLocale(),
  key: string,
  fallback?: string,
): string {
  return (
    DICTIONARIES[locale]?.[key] ??
    DICTIONARIES["pt-BR"][key] ??
    fallback ??
    key
  );
}
