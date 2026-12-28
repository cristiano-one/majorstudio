import { getActiveLocale, type Locale } from "../../i18n";

const ptBR: Record<string, string> = {
  title: "Sinais Pix",
  subtitle:
    "Acompanhe cobranças pendentes e confirme pagamentos recebidos fora do gateway.",
  back: "← Voltar",
  restrictedTitle: "Acesso restrito",
  restrictedText: "Acesso restrito a gestores e administradores.",
  loadError: "Falha ao carregar cobranças.",
  filterPending: "Pendentes",
  filterAll: "Todas",
  chargesTitle: "Cobranças",
  count: "{count} cobrança(s)",
  emptyPending: "Nenhuma cobrança pendente.",
  emptyAll: "Nenhuma cobrança.",
  originAppointmentDeposit: "Sinal de agendamento",
  originSubscription: "Assinatura",
  originCharge: "Cobrança",
  statusPending: "Pendente",
  statusPaid: "Pago",
  statusExpired: "Expirado",
  statusCancelled: "Cancelado",
  createdAt: "Criada em {date} às {time}",
  expiresAt: "Expira em {date} às {time}",
  paidAt: "Pago em {date} às {time}",
  confirmTitle: "Confirmar pagamento Pix",
  confirmMessage: "Confirmar manualmente o Pix de {amount} de {client}?",
  confirmButton: "Confirmar Pix",
  confirming: "Confirmando…",
  confirmed: "Pagamento confirmado e compromisso liberado.",
  confirmError: "Falha ao confirmar pagamento.",
  notFoundError: "Cobrança não encontrada.",
  conflictError: "Cobrança não está pendente.",
};

const enUS: Record<string, string> = {
  title: "Pix deposits",
  subtitle:
    "Track pending charges and confirm payments received outside the gateway.",
  back: "← Back",
  restrictedTitle: "Restricted access",
  restrictedText: "Restricted to managers and administrators.",
  loadError: "Failed to load charges.",
  filterPending: "Pending",
  filterAll: "All",
  chargesTitle: "Charges",
  count: "{count} charge(s)",
  emptyPending: "No pending charges.",
  emptyAll: "No charges.",
  originAppointmentDeposit: "Appointment deposit",
  originSubscription: "Subscription",
  originCharge: "Charge",
  statusPending: "Pending",
  statusPaid: "Paid",
  statusExpired: "Expired",
  statusCancelled: "Cancelled",
  createdAt: "Created on {date} at {time}",
  expiresAt: "Expires on {date} at {time}",
  paidAt: "Paid on {date} at {time}",
  confirmTitle: "Confirm Pix payment",
  confirmMessage: "Manually confirm the Pix of {amount} from {client}?",
  confirmButton: "Confirm Pix",
  confirming: "Confirming…",
  confirmed: "Payment confirmed and appointment released.",
  confirmError: "Failed to confirm payment.",
  notFoundError: "Charge not found.",
  conflictError: "Charge is not pending.",
};

const esES: Record<string, string> = {
  title: "Señales Pix",
  subtitle:
    "Sigue los cobros pendientes y confirma pagos recibidos fuera de la pasarela.",
  back: "← Volver",
  restrictedTitle: "Acceso restringido",
  restrictedText: "Acceso restringido a gestores y administradores.",
  loadError: "Error al cargar cobros.",
  filterPending: "Pendientes",
  filterAll: "Todas",
  chargesTitle: "Cobros",
  count: "{count} cobro(s)",
  emptyPending: "Ningún cobro pendiente.",
  emptyAll: "Ningún cobro.",
  originAppointmentDeposit: "Señal de cita",
  originSubscription: "Suscripción",
  originCharge: "Cobro",
  statusPending: "Pendiente",
  statusPaid: "Pagado",
  statusExpired: "Expirado",
  statusCancelled: "Cancelado",
  createdAt: "Creada el {date} a las {time}",
  expiresAt: "Expira el {date} a las {time}",
  paidAt: "Pagado el {date} a las {time}",
  confirmTitle: "Confirmar pago Pix",
  confirmMessage: "¿Confirmar manualmente el Pix de {amount} de {client}?",
  confirmButton: "Confirmar Pix",
  confirming: "Confirmando…",
  confirmed: "Pago confirmado y compromiso liberado.",
  confirmError: "Error al confirmar el pago.",
  notFoundError: "Cobro no encontrado.",
  conflictError: "El cobro no está pendiente.",
};

const DICTIONARIES: Record<Locale, Record<string, string>> = {
  "pt-BR": ptBR,
  "en-US": enUS,
  "es-ES": esES,
};

export function paymentsText(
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
