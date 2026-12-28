import type { Me } from "../../api";
import { formatPrice } from "../../format";
import { getActiveLocale, interpolate, type Locale } from "../../i18n";
import { lightColors, type ThemeColors } from "../../theme";
import type { AdminPayment, AdminPaymentStatus } from "./api";
import { paymentsText } from "./i18n";

export type PaymentFilter = "PENDING" | "ALL";

export function canAccessPayments(
  me: Pick<Me, "role"> | null | undefined,
): boolean {
  return me?.role === "OWNER" || me?.role === "ADMIN";
}

export function paymentFilterStatus(
  filter: PaymentFilter,
): AdminPaymentStatus | undefined {
  return filter === "PENDING" ? "PENDING" : undefined;
}

export function paymentStatusLabel(
  status: string,
  locale: Locale = getActiveLocale(),
): string {
  switch (status) {
    case "PENDING":
      return paymentsText(locale, "statusPending", "Pendente");
    case "PAID":
      return paymentsText(locale, "statusPaid", "Pago");
    case "EXPIRED":
      return paymentsText(locale, "statusExpired", "Expirado");
    case "CANCELLED":
      return paymentsText(locale, "statusCancelled", "Cancelado");
    default:
      return status;
  }
}

export function paymentStatusTone(
  status: string,
  palette: ThemeColors = lightColors,
): { background: string; color: string } {
  if (status === "PAID") {
    return { background: palette.successSoft, color: palette.success };
  }
  if (status === "PENDING") {
    return { background: palette.warningSoft, color: palette.warning };
  }
  if (status === "EXPIRED" || status === "CANCELLED") {
    return { background: palette.neutralSoft, color: palette.muted };
  }
  return { background: palette.primarySoft, color: palette.primaryText };
}

export function paymentOriginLabel(
  payment: Pick<AdminPayment, "appointment_id" | "subscription_id">,
  locale: Locale = getActiveLocale(),
): string {
  if (payment.appointment_id) {
    return paymentsText(
      locale,
      "originAppointmentDeposit",
      "Sinal de agendamento",
    );
  }
  if (payment.subscription_id) {
    return paymentsText(locale, "originSubscription", "Assinatura");
  }
  return paymentsText(locale, "originCharge", "Cobrança");
}

export function paymentMomentIso(
  payment: Pick<AdminPayment, "paid_at" | "expires_at">,
): string {
  return payment.paid_at ?? payment.expires_at;
}

export function paymentConfirmMessage(
  payment: Pick<AdminPayment, "amount" | "client_name">,
  locale: Locale = getActiveLocale(),
): string {
  return interpolate(
    paymentsText(
      locale,
      "confirmMessage",
      "Confirmar manualmente o Pix de {amount} de {client}?",
    ),
    {
      amount: formatPrice(payment.amount),
      client: payment.client_name,
    },
  );
}
