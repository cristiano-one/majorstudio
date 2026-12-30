"use client";

import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
} from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  ApiError,
  confirmAdminPayment,
  connectMercadoPagoToken,
  disconnectMercadoPago,
  getAdminPayments,
  getMercadoPagoConnection,
  getMercadoPagoOAuthUrl,
  getMe,
  type AdminPayment,
  type Me,
  type MercadoPagoConnection,
} from "@/lib/api";
import { formatIsoDate, formatTime } from "@/lib/agenda";
import { formatPrice } from "@/lib/public";

export default function PaymentsPage() {
  const { t } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [payments, setPayments] = useState<AdminPayment[]>([]);
  const [filter, setFilter] = useState<"PENDING" | "ALL">("PENDING");
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [mpConnection, setMpConnection] =
    useState<MercadoPagoConnection | null>(null);
  const [mpLoading, setMpLoading] = useState(false);
  const [mpBusy, setMpBusy] = useState(false);
  const [mpError, setMpError] = useState<string | null>(null);
  const [mpNotice, setMpNotice] = useState<string | null>(null);
  const [mpToken, setMpToken] = useState("");
  const [mpWebhookSecret, setMpWebhookSecret] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const status = filter === "PENDING" ? "PENDING" : undefined;
      setPayments(await getAdminPayments(status));
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.loadError"),
      );
    } finally {
      setLoading(false);
    }
  }, [filter, t]);

  useEffect(() => {
    let active = true;
    getMe()
      .then((data) => {
        if (active) setMe(data);
      })
      .catch(() => {
        if (active) setError(t("ops.payments.sessionExpired"));
      });
    return () => {
      active = false;
    };
  }, [t]);

  useEffect(() => {
    if (!me) return;
    if (me.role === "COLLABORATOR") {
      setLoading(false);
      return;
    }
    void load();
  }, [load, me]);

  const isManager = me?.role === "OWNER" || me?.role === "ADMIN";
  const isOwner = me?.role === "OWNER";

  const loadMercadoPago = useCallback(async () => {
    if (!isManager) return;
    setMpLoading(true);
    setMpError(null);
    try {
      setMpConnection(await getMercadoPagoConnection());
    } catch (err) {
      setMpError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.mp.loadError"),
      );
    } finally {
      setMpLoading(false);
    }
  }, [isManager, t]);

  useEffect(() => {
    void loadMercadoPago();
  }, [loadMercadoPago]);

  async function handleMercadoPagoConnect() {
    setMpBusy(true);
    setMpError(null);
    setMpNotice(null);
    try {
      const { authorization_url } = await getMercadoPagoOAuthUrl();
      window.location.href = authorization_url;
    } catch (err) {
      setMpError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.mp.connectError"),
      );
      setMpBusy(false);
    }
  }

  async function handleMercadoPagoToken(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!mpToken.trim()) return;
    setMpBusy(true);
    setMpError(null);
    setMpNotice(null);
    try {
      const connection = await connectMercadoPagoToken(
        mpToken.trim(),
        mpWebhookSecret.trim() || undefined,
      );
      setMpConnection(connection);
      setMpToken("");
      setMpWebhookSecret("");
      setMpNotice(t("ops.payments.mp.connectedOk"));
    } catch (err) {
      setMpError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.mp.connectError"),
      );
    } finally {
      setMpBusy(false);
    }
  }

  async function handleMercadoPagoDisconnect() {
    if (!window.confirm(t("ops.payments.mp.disconnectConfirm"))) return;
    setMpBusy(true);
    setMpError(null);
    setMpNotice(null);
    try {
      const connection = await disconnectMercadoPago();
      setMpConnection(connection);
      setMpNotice(t("ops.payments.mp.disconnectedOk"));
    } catch (err) {
      setMpError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.mp.disconnectError"),
      );
    } finally {
      setMpBusy(false);
    }
  }

  async function handleConfirm(payment: AdminPayment) {
    if (
      !window.confirm(
        t("ops.payments.confirmPix", {
          amount: formatPrice(payment.amount) ?? "",
          client: payment.client_name,
        }),
      )
    ) {
      return;
    }
    setBusyId(payment.id);
    setError(null);
    setNotice(null);
    try {
      await confirmAdminPayment(payment.id);
      await load();
      setNotice(t("ops.payments.confirmed"));
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : t("ops.payments.confirmError"),
      );
    } finally {
      setBusyId(null);
    }
  }

  return (
      <div className="page">
        <header className="page-header">
          <div>
            <h1>{t("ops.payments.title")}</h1>
            <p>{t("ops.payments.subtitle")}</p>
          </div>
          {isManager ? (
            <div className="page-actions">
              <button
                className={`button button-ghost button-small ${
                  filter === "PENDING" ? "button-active" : ""
                }`}
                type="button"
                onClick={() => setFilter("PENDING")}
              >
                {t("ops.payments.filterPending")}
              </button>
              <button
                className={`button button-ghost button-small ${
                  filter === "ALL" ? "button-active" : ""
                }`}
                type="button"
                onClick={() => setFilter("ALL")}
              >
                {t("ops.payments.filterAll")}
              </button>
            </div>
          ) : null}
        </header>

        {error ? <p className="error">{error}</p> : null}
        {notice ? <p className="public-notice">{notice}</p> : null}

        {me && isManager ? (
          <section className="panel payments-mp-panel">
            <div className="panel-title">
              <div>
                <h2>{t("ops.payments.mp.title")}</h2>
                <span className="muted-small">
                  {t("ops.payments.mp.subtitle")}
                </span>
              </div>
              {mpConnection ? (
                <span
                  className={`pill ${
                    mpConnection.connected ? "pill-active" : ""
                  }`}
                >
                  {mpConnection.connected
                    ? t("ops.payments.mp.connected")
                    : t("ops.payments.mp.disconnected")}
                </span>
              ) : null}
            </div>

            {mpLoading ? (
              <p className="muted-small">{t("common.loading")}</p>
            ) : null}
            {mpError ? <p className="error">{mpError}</p> : null}
            {mpNotice ? <p className="public-notice">{mpNotice}</p> : null}

            {!mpLoading && mpConnection ? (
              mpConnection.connected ? (
                <div className="payments-mp-connected">
                  <p className="muted-small">
                    {t("ops.payments.mp.account")}:{" "}
                    <strong>{mpConnection.mp_user_id ?? "—"}</strong>
                    {mpConnection.connected_at
                      ? ` · ${formatIsoDate(mpConnection.connected_at)}`
                      : ""}
                  </p>
                  {isOwner ? (
                    <button
                      className="button button-small button-ghost"
                      type="button"
                      disabled={mpBusy}
                      onClick={() => void handleMercadoPagoDisconnect()}
                    >
                      {t("ops.payments.mp.disconnect")}
                    </button>
                  ) : null}
                </div>
              ) : (
                <div className="payments-mp-connect">
                  {isOwner ? (
                    <>
                      {mpConnection.oauth_available ? (
                        <button
                          className="button button-small"
                          type="button"
                          disabled={mpBusy}
                          onClick={() => void handleMercadoPagoConnect()}
                        >
                          {mpBusy
                            ? t("ops.payments.mp.connecting")
                            : t("ops.payments.mp.connect")}
                        </button>
                      ) : (
                        <p className="muted-small">
                          {t("ops.payments.mp.oauthUnavailable")}
                        </p>
                      )}
                      <details className="payments-mp-manual">
                        <summary>{t("ops.payments.mp.manualTitle")}</summary>
                        <form
                          className="system-action-form"
                          onSubmit={(event) => {
                            void handleMercadoPagoToken(event);
                          }}
                        >
                          <div className="field">
                            <label htmlFor="mp-access-token">
                              {t("ops.payments.mp.tokenLabel")}
                            </label>
                            <input
                              id="mp-access-token"
                              type="password"
                              value={mpToken}
                              onChange={(event) =>
                                setMpToken(event.target.value)
                              }
                              placeholder={t(
                                "ops.payments.mp.tokenPlaceholder",
                              )}
                              autoComplete="off"
                              required
                            />
                          </div>
                          <div className="field">
                            <label htmlFor="mp-webhook-secret">
                              {t("ops.payments.mp.webhookSecretLabel")}
                            </label>
                            <input
                              id="mp-webhook-secret"
                              type="password"
                              value={mpWebhookSecret}
                              onChange={(event) =>
                                setMpWebhookSecret(event.target.value)
                              }
                              autoComplete="off"
                            />
                          </div>
                          <button
                            className="button button-small button-ghost"
                            type="submit"
                            disabled={mpBusy}
                          >
                            {mpBusy
                              ? t("ops.payments.mp.connecting")
                              : t("ops.payments.mp.connectToken")}
                          </button>
                        </form>
                      </details>
                    </>
                  ) : (
                    <p className="muted-small">
                      {t("ops.payments.mp.ownerOnly")}
                    </p>
                  )}
                  {mpConnection.webhook_url ? (
                    <p className="muted-small">
                      {t("ops.payments.mp.webhook")}:{" "}
                      <code>{mpConnection.webhook_url}</code>
                    </p>
                  ) : null}
                </div>
              )
            ) : null}
          </section>
        ) : null}

        {me && !isManager ? (
          <p className="error">{t("ops.payments.restricted")}</p>
        ) : (
          <section className="panel">
            <div className="panel-title">
              <h2>{t("ops.payments.chargesTitle")}</h2>
              <span className="muted-small">{payments.length}</span>
            </div>
            {loading ? (
              <p className="table-empty">{t("common.loading")}</p>
            ) : payments.length === 0 ? (
              <p className="table-empty">
                {filter === "PENDING"
                  ? t("ops.payments.emptyPending")
                  : t("ops.payments.emptyAll")}
              </p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t("ops.payments.colClient")}</th>
                      <th>{t("ops.payments.colOrigin")}</th>
                      <th>{t("ops.payments.colAmount")}</th>
                      <th>{t("ops.payments.colStatus")}</th>
                      <th>{t("ops.payments.colCreated")}</th>
                      <th>{t("ops.payments.colExpiresPaid")}</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {payments.map((payment) => (
                      <tr key={payment.id}>
                        <td>
                          <strong>{payment.client_name}</strong>
                          <div className="muted-small">
                            {payment.provider}
                          </div>
                        </td>
                        <td>
                          {payment.appointment_id
                            ? t("ops.payments.originAppointmentDeposit")
                            : payment.subscription_id
                              ? t("ops.payments.originSubscription")
                              : t("ops.payments.originCharge")}
                        </td>
                        <td className="price-cell">
                          {formatPrice(payment.amount)}
                        </td>
                        <td>
                          <span
                            className={`pill ${
                              payment.status === "PAID"
                                ? "pill-active"
                                : payment.status === "PENDING"
                                  ? "pill-blocked"
                                  : ""
                            }`}
                          >
                            {t(
                              `ops.payments.status.${payment.status}`,
                              undefined,
                              payment.status,
                            )}
                          </span>
                        </td>
                        <td>{formatIsoDate(payment.created_at)}</td>
                        <td>
                          {formatIsoDate(
                            payment.paid_at ?? payment.expires_at,
                          )}{" "}
                          {formatTime(payment.paid_at ?? payment.expires_at)}
                        </td>
                        <td>
                          {payment.status === "PENDING" ? (
                            <button
                              className="button button-small"
                              type="button"
                              disabled={busyId === payment.id}
                              onClick={() => handleConfirm(payment)}
                            >
                              {busyId === payment.id
                                ? t("ops.payments.confirming")
                                : t("ops.payments.confirmButton")}
                            </button>
                          ) : null}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}
      </div>
  );
}
