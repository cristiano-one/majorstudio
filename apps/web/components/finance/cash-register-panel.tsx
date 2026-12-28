"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  ApiError,
  closeCashRegisterSession,
  getCashRegisterSessions,
  getFinancialAccountOptions,
  getMe,
  getTenantSettings,
  openCashRegisterSession,
  type CashRegisterSession,
  type FinancialAccountOption,
  type Me,
} from "@/lib/api";
import { formatIsoDate, formatTime } from "@/lib/agenda";
import {
  differenceKind,
  filterCashAccounts,
  parseNonNegativeMoneyInput,
  signedDifference,
} from "@/lib/cash-register";
import { formatPrice } from "@/lib/public";

function formatDateTime(iso: string): string {
  return `${formatIsoDate(iso)} ${formatTime(iso)}`;
}

function money(value: string | null): string {
  return formatPrice(value) ?? "—";
}

type OpenSessionCardProps = {
  session: CashRegisterSession;
  closing: boolean;
  onClose: (
    session: CashRegisterSession,
    input: { counted_amount: string; notes?: string | null },
  ) => Promise<boolean>;
};

function OpenSessionCard({
  session,
  closing,
  onClose,
}: OpenSessionCardProps) {
  const { t } = useI18n();
  const [counted, setCounted] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    const amount = parseNonNegativeMoneyInput(counted);
    if (amount === null) {
      setError(t("finance.cashRegister.invalidAmount"));
      return;
    }
    const ok = await onClose(session, {
      counted_amount: amount,
      notes: notes.trim() || null,
    });
    if (ok) {
      setCounted("");
      setNotes("");
    }
  }

  return (
    <article className="panel">
      <div className="panel-title">
        <h2>{session.account_name}</h2>
        <span className="pill pill-active">{t("finance.cashRegister.openedAt")}: {formatDateTime(session.opened_at)}</span>
      </div>
      <div className="stats">
        <div className="stat">
          <div className="stat-label">
            {t("finance.cashRegister.colOpening")}
          </div>
          <div className="stat-value">{money(session.opening_amount)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">
            {t("finance.cashRegister.inflows")}
          </div>
          <div className="stat-value positive">{money(session.inflows)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">
            {t("finance.cashRegister.outflows")}
          </div>
          <div className="stat-value negative">{money(session.outflows)}</div>
        </div>
        <div className="stat">
          <div className="stat-label">
            {t("finance.cashRegister.expected")}
          </div>
          <div className="stat-value">{money(session.expected_amount)}</div>
        </div>
      </div>
      {session.notes ? (
        <p className="muted-small">{session.notes}</p>
      ) : null}
      <form onSubmit={handleSubmit}>
        <div className="form-grid">
          <div className="field">
            <label htmlFor={`counted-${session.id}`}>
              {t("finance.cashRegister.counted")}
            </label>
            <input
              id={`counted-${session.id}`}
              inputMode="decimal"
              value={counted}
              onChange={(event) => setCounted(event.target.value)}
              disabled={closing}
              required
            />
          </div>
          <div className="field">
            <label htmlFor={`close-notes-${session.id}`}>
              {t("finance.cashRegister.closeNotes")}
            </label>
            <input
              id={`close-notes-${session.id}`}
              value={notes}
              onChange={(event) => setNotes(event.target.value)}
              disabled={closing}
              maxLength={2000}
            />
          </div>
        </div>
        {error ? <p className="error">{error}</p> : null}
        <button className="button" type="submit" disabled={closing}>
          {closing
            ? t("finance.cashRegister.closingNow")
            : t("finance.cashRegister.closeButton")}
        </button>
      </form>
    </article>
  );
}

export function CashRegisterPanel() {
  const { t } = useI18n();
  const [me, setMe] = useState<Me | null>(null);
  const [enabled, setEnabled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [closingId, setClosingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [accounts, setAccounts] = useState<FinancialAccountOption[]>([]);
  const [openSessions, setOpenSessions] = useState<CashRegisterSession[]>([]);
  const [closedSessions, setClosedSessions] = useState<CashRegisterSession[]>(
    [],
  );
  const [accountId, setAccountId] = useState("");
  const [openingAmount, setOpeningAmount] = useState("");
  const [openingNotes, setOpeningNotes] = useState("");

  const loadSessions = useCallback(async () => {
    const [options, sessions] = await Promise.all([
      getFinancialAccountOptions(),
      getCashRegisterSessions({ limit: 100 }),
    ]);
    setAccounts(filterCashAccounts(options));
    setOpenSessions(
      sessions.filter((session) => session.status === "OPEN"),
    );
    setClosedSessions(
      sessions.filter((session) => session.status === "CLOSED"),
    );
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    getMe()
      .then(async (user) => {
        if (!active) return;
        setMe(user);
        if (user.role !== "OWNER" && user.role !== "ADMIN") return;
        const settings = await getTenantSettings();
        if (!active) return;
        setEnabled(settings.cash_register_enabled);
        if (settings.cash_register_enabled) {
          const [options, sessions] = await Promise.all([
            getFinancialAccountOptions(),
            getCashRegisterSessions({ limit: 100 }),
          ]);
          if (!active) return;
          const cashAccounts = filterCashAccounts(options);
          setAccounts(cashAccounts);
          setAccountId((current) =>
            current && cashAccounts.some((item) => item.id === current)
              ? current
              : (cashAccounts[0]?.id ?? ""),
          );
          setOpenSessions(
            sessions.filter((session) => session.status === "OPEN"),
          );
          setClosedSessions(
            sessions.filter((session) => session.status === "CLOSED"),
          );
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(
          err instanceof ApiError
            ? err.message
            : t("finance.cashRegister.loadError"),
        );
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [t]);

  async function handleOpen(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setNotice(null);
    if (!accountId) {
      setError(t("finance.cashRegister.selectAccount"));
      return;
    }
    const amount = parseNonNegativeMoneyInput(openingAmount);
    if (amount === null) {
      setError(t("finance.cashRegister.invalidAmount"));
      return;
    }
    setSaving(true);
    try {
      await openCashRegisterSession({
        account_id: accountId,
        opening_amount: amount,
        notes: openingNotes.trim() || null,
      });
      setOpeningAmount("");
      setOpeningNotes("");
      setNotice(t("finance.cashRegister.opened"));
      await loadSessions();
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : t("finance.cashRegister.openError"),
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleClose(
    session: CashRegisterSession,
    input: { counted_amount: string; notes?: string | null },
  ): Promise<boolean> {
    setError(null);
    setNotice(null);
    setClosingId(session.id);
    try {
      await closeCashRegisterSession(session.id, input);
      setNotice(t("finance.cashRegister.closed"));
      await loadSessions();
      return true;
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : t("finance.cashRegister.closeError"),
      );
      return false;
    } finally {
      setClosingId(null);
    }
  }

  if (loading) {
    return (
      <div className="page">
        <p className="table-empty">{t("finance.cashRegister.loading")}</p>
      </div>
    );
  }

  if (!me || (me.role !== "OWNER" && me.role !== "ADMIN")) {
    return (
      <div className="page">
        <p className="error">{t("finance.cashRegister.restricted")}</p>
      </div>
    );
  }

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>{t("finance.cashRegister.title")}</h1>
          <p>{t("finance.cashRegister.subtitle")}</p>
        </div>
      </header>

      {error ? <p className="error">{error}</p> : null}
      {notice ? <p className="public-notice">{notice}</p> : null}

      {!enabled ? (
        <section className="panel">
          <div className="panel-title">
            <h2>{t("finance.cashRegister.disabledTitle")}</h2>
          </div>
          <p className="muted-small">
            {t("finance.cashRegister.disabledText")}
          </p>
        </section>
      ) : (
        <div className="admin-grid finance-grid">
          <section className="panel">
            <div className="panel-title">
              <h2>{t("finance.cashRegister.openTitle")}</h2>
            </div>
            {accounts.length === 0 ? (
              <p className="table-empty">{t("finance.accounts.empty")}</p>
            ) : (
              <form onSubmit={handleOpen}>
                <div className="field">
                  <label htmlFor="cash-register-account">
                    {t("finance.cashRegister.account")}
                  </label>
                  <select
                    id="cash-register-account"
                    value={accountId}
                    onChange={(event) => setAccountId(event.target.value)}
                    disabled={saving}
                    required
                  >
                    <option value="">{t("finance.entries.select")}</option>
                    {accounts.map((account) => (
                      <option key={account.id} value={account.id}>
                        {account.name}
                      </option>
                    ))}
                  </select>
                </div>
                <div className="form-grid">
                  <div className="field">
                    <label htmlFor="cash-register-opening">
                      {t("finance.cashRegister.openingAmount")}
                    </label>
                    <input
                      id="cash-register-opening"
                      inputMode="decimal"
                      value={openingAmount}
                      onChange={(event) =>
                        setOpeningAmount(event.target.value)
                      }
                      disabled={saving}
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="cash-register-notes">
                      {t("finance.cashRegister.notes")}
                    </label>
                    <input
                      id="cash-register-notes"
                      value={openingNotes}
                      onChange={(event) =>
                        setOpeningNotes(event.target.value)
                      }
                      disabled={saving}
                      maxLength={2000}
                    />
                  </div>
                </div>
                <button className="button" type="submit" disabled={saving}>
                  {saving
                    ? t("finance.cashRegister.openingNow")
                    : t("finance.cashRegister.openButton")}
                </button>
              </form>
            )}
          </section>

          <section className="panel">
            <div className="panel-title">
              <h2>{t("finance.cashRegister.openListTitle")}</h2>
              <span className="muted-small">{openSessions.length}</span>
            </div>
            {openSessions.length === 0 ? (
              <p className="table-empty">
                {t("finance.cashRegister.emptyOpen")}
              </p>
            ) : (
              <div className="stack">
                {openSessions.map((session) => (
                  <OpenSessionCard
                    key={session.id}
                    session={session}
                    closing={closingId === session.id}
                    onClose={handleClose}
                  />
                ))}
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-title">
              <h2>{t("finance.cashRegister.historyTitle")}</h2>
            </div>
            {closedSessions.length === 0 ? (
              <p className="table-empty">
                {t("finance.cashRegister.emptyHistory")}
              </p>
            ) : (
              <div className="table-wrap">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>{t("finance.cashRegister.colAccount")}</th>
                      <th>{t("finance.cashRegister.colOpenedAt")}</th>
                      <th>{t("finance.cashRegister.colClosedAt")}</th>
                      <th>{t("finance.cashRegister.colOpening")}</th>
                      <th>{t("finance.cashRegister.colExpected")}</th>
                      <th>{t("finance.cashRegister.colCounted")}</th>
                      <th>{t("finance.cashRegister.colDifference")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {closedSessions.map((session) => {
                      const kind = differenceKind(
                        session.difference_amount,
                      );
                      const differenceLabel =
                        kind === "positive"
                          ? t("finance.cashRegister.sobra")
                          : kind === "negative"
                            ? t("finance.cashRegister.quebra")
                            : t("finance.cashRegister.semDiferenca");
                      return (
                        <tr key={session.id}>
                          <td>
                            <strong>{session.account_name}</strong>
                          </td>
                          <td className="muted-small">
                            {formatDateTime(session.opened_at)}
                          </td>
                          <td className="muted-small">
                            {session.closed_at
                              ? formatDateTime(session.closed_at)
                              : "—"}
                          </td>
                          <td className="price-cell">
                            {money(session.opening_amount)}
                          </td>
                          <td className="price-cell">
                            {money(session.expected_amount)}
                          </td>
                          <td className="price-cell">
                            {money(session.counted_amount)}
                          </td>
                          <td
                            className={`price-cell ${
                              kind === "positive"
                                ? "positive"
                                : kind === "negative"
                                  ? "negative"
                                  : ""
                            }`}
                          >
                            <strong>
                              {signedDifference(session, (value) =>
                                money(value),
                              )}
                            </strong>
                            <div className="muted-small">
                              {differenceLabel}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
