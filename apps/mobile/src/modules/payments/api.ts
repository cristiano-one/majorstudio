import { authenticatedRequest } from "../../api";

export type AdminPaymentStatus =
  | "PENDING"
  | "PAID"
  | "EXPIRED"
  | "CANCELLED";

export type AdminPayment = {
  id: string;
  client_id: string;
  client_name: string;
  appointment_id: string | null;
  subscription_id: string | null;
  amount: string;
  status: AdminPaymentStatus;
  provider: string;
  expires_at: string;
  paid_at: string | null;
  created_at: string;
};

/**
 * Rota real do backend: `GET /api/v1/payments` (router prefix `/payments`,
 * não existe `/payments/admin`).
 */
export async function getAdminPayments(
  status?: AdminPaymentStatus,
): Promise<AdminPayment[]> {
  const params = new URLSearchParams();
  if (status) params.set("status", status);
  const suffix = params.toString();
  return authenticatedRequest<AdminPayment[]>(
    `/api/v1/payments${suffix ? `?${suffix}` : ""}`,
  );
}

export async function confirmAdminPayment(
  paymentId: string,
): Promise<AdminPayment> {
  return authenticatedRequest<AdminPayment>(
    `/api/v1/payments/${encodeURIComponent(paymentId)}/confirm`,
    { method: "POST" },
  );
}
