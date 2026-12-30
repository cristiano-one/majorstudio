"use client";

import Link from "next/link";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  MonthlyRevenueChart,
  PaymentMethodsChart,
  StatusDistributionChart,
  TopClinicsChart,
} from "@/components/system/billing-charts";
import { DashboardDialog } from "@/components/system/dashboard-dialog";
import { SystemLoginCard } from "@/components/system/system-login-card";
import { SystemStepUpDialog } from "@/components/system/step-up-dialog";
import { SystemTenantCard } from "@/components/system/system-tenant-card";
import { formatDateOnly, formatIsoDate, todayInTenant } from "@/lib/agenda";
import {
  SYSTEM_STEP_UP_ACTIONS,
  SYSTEM_UNAUTHORIZED_EVENT,
  SystemApiError,
  blockSystemTenant,
  downloadSystemBillingExport,
  getSystemBillingDashboard,
  getSystemTenants,
  getSystemToken,
  reactivateSystemTenant,
  setSystemToken,
  systemLogin,
  systemLogout,
  unblockSystemTenant,
  type SystemBillingClinicRow,
  type SystemBillingDashboard,
  type SystemBillingExportFormat,
  type SystemBillingStatusFilter,
  type SystemStepUpAction,
  type SystemTenant,
} from "@/lib/system-api";
import {
  addDaysToIsoDate,
  billingStatusLabelKey,
  billingStatusPillClass,
  formatBrl,
  parseIsoDateInput,
} from "@/lib/system-billing";
import {
  BILLING_PERIOD_PRESETS,
  DEFAULT_BILLING_PERIOD_PRESET,
  SYSTEM_BILLING_STATUS_FILTERS,
  billingStatusFilterLabelKey,
  detectPeriodPreset,
  periodForPreset,
  type BillingPeriodPreset,
} from "@/lib/system-dashboard";

type AuthState = "checking" | "anonymous" | "authenticated";

type DashboardFiltersState = {
  from: string;
  to: string;
  status: SystemBillingStatusFilter;
  q: string;
  contract_ends_before: string;
};

type ModalState =
  | { kind: "block"; clinic: SystemBillingClinicRow }
  | { kind: "activate"; clinic: SystemBillingClinicRow }
  | null;

type StepUpIntent = {
  action: SystemStepUpAction;
  tenantId: string;
  tenantName: string;
  run: (stepUpToken: string) => Promise<void>;
};

const INITIAL_FILTERS: DashboardFiltersState = {
  from: "",
  to: "",
  status: "ALL",
  q: "",
  contract_ends_before: "",
};

function formatDashboardDate(value: string): string {
  try {
    return /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? formatDateOnly(value)
      : formatIsoDate(value);
  } catch {
    return value;
  }
}

function KpiCard({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: "default" | "primary" | "success" | "warning" | "danger";
}) {
  return (
    <article className={`system-kpi-card system-kpi-${tone}`}>
      <span className="system-kpi-label">{label}</span>
      <strong className="system-kpi-value">{value}</strong>
      {hint ? <span className="system-kpi-hint">{hint}</span> : null}
    </article>
  );
}

export default function ManagementDashboardPage() {
  const { t } = useI18n();
  const [authState, setAuthState] = useState<AuthState>("checking");
  const [filters, setFilters] =
    useState<DashboardFiltersState>(INITIAL_FILTERS);
  const [filtersReady, setFiltersReady] = useState(false);
  const [activePreset, setActivePreset] = useState<BillingPeriodPreset | null>(
    DEFAULT_BILLING_PERIOD_PRESET,
  );
  const [dashboard, setDashboard] = useState<SystemBillingDashboard | null>(
    null,
  );
  const [fetching, setFetching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);
  const [exporting, setExporting] =
    useState<SystemBillingExportFormat | null>(null);

  const [tenants, setTenants] = useState<Record<string, SystemTenant>>({});
  const [tenantsLoading, setTenantsLoading] = useState(false);
  const [tenantsError, setTenantsError] = useState<string | null>(null);
  const [detailsId, setDetailsId] = useState<string | null>(null);

  const [modal, setModal] = useState<ModalState>(null);
  const [blockReason, setBlockReason] = useState("");
  const [activateUntil, setActivateUntil] = useState("");
  const [modalError, setModalError] = useState<string | null>(null);
  const [modalBusy, setModalBusy] = useState(false);
  const [stepUpIntent, setStepUpIntent] = useState<StepUpIntent | null>(null);

  const requestSeq = useRef(0);

  useEffect(() => {
    setAuthState(getSystemToken() ? "authenticated" : "anonymous");
    const period = periodForPreset(
      DEFAULT_BILLING_PERIOD_PRESET,
      todayInTenant(),
    );
    setFilters((current) => ({
      ...current,
      from: period.from,
      to: period.to,
    }));
    setFiltersReady(true);
  }, []);

  const handleAuthFailure = useCallback((err: unknown): boolean => {
    if (err instanceof SystemApiError && err.status === 401) {
      setSystemToken(null);
      setAuthState("anonymous");
      setDashboard(null);
      setTenants({});
      setTenantsError(null);
      setDetailsId(null);
      setModal(null);
      setStepUpIntent(null);
      setError(null);
      setNotice(null);
      return true;
    }
    return false;
  }, []);

  useEffect(() => {
    function handleUnauthorized() {
      setSystemToken(null);
      setAuthState("anonymous");
      setDashboard(null);
      setTenants({});
      setTenantsError(null);
      setDetailsId(null);
      setModal(null);
      setStepUpIntent(null);
      setError(null);
      setNotice(null);
    }
    window.addEventListener(SYSTEM_UNAUTHORIZED_EVENT, handleUnauthorized);
    return () => {
      window.removeEventListener(
        SYSTEM_UNAUTHORIZED_EVENT,
        handleUnauthorized,
      );
    };
  }, []);

  useEffect(() => {
    if (authState !== "authenticated" || !filtersReady) return;
    const controller = new AbortController();
    const sequence = ++requestSeq.current;
    setFetching(true);
    setError(null);
    const timer = window.setTimeout(() => {
      getSystemBillingDashboard(filters, { signal: controller.signal })
        .then((data) => {
          if (sequence !== requestSeq.current || controller.signal.aborted) {
            return;
          }
          setDashboard(data);
          setFetching(false);
        })
        .catch((err: unknown) => {
          if (sequence !== requestSeq.current || controller.signal.aborted) {
            return;
          }
          setFetching(false);
          if (handleAuthFailure(err)) return;
          setError(
            err instanceof Error
              ? err.message
              : t("system.dashboard.loadError"),
          );
        });
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [authState, filtersReady, filters, reloadTick, handleAuthFailure, t]);

  const loadTenants = useCallback(async () => {
    setTenantsLoading(true);
    setTenantsError(null);
    try {
      const data = await getSystemTenants();
      const map: Record<string, SystemTenant> = {};
      for (const tenant of data) {
        map[tenant.id] = tenant;
      }
      setTenants(map);
      return map;
    } catch (err) {
      setTenantsError(
        err instanceof Error
          ? err.message
          : t("system.dashboard.details.loadError"),
      );
      throw err;
    } finally {
      setTenantsLoading(false);
    }
  }, [t]);

  useEffect(() => {
    if (authState !== "authenticated") {
      setTenantsLoading(false);
    }
  }, [authState]);

  async function handleLogin(password: string) {
    await systemLogin(password);
    setError(null);
    setNotice(null);
    setAuthState("authenticated");
  }

  async function handleLogout() {
    try {
      await systemLogout();
    } catch {
      // A sessão local já foi limpa por systemLogout.
    }
    setAuthState("anonymous");
    setDashboard(null);
    setTenants({});
    setTenantsError(null);
    setDetailsId(null);
    setModal(null);
    setStepUpIntent(null);
    setError(null);
    setNotice(null);
  }

  function referenceToday(): string {
    return dashboard?.today ?? todayInTenant();
  }

  function applyPreset(preset: BillingPeriodPreset) {
    const period = periodForPreset(preset, referenceToday());
    setActivePreset(preset);
    setFilters((current) => ({
      ...current,
      from: period.from,
      to: period.to,
    }));
  }

  function handleDateChange(key: "from" | "to", value: string) {
    const nextFrom = key === "from" ? value : filters.from;
    const nextTo = key === "to" ? value : filters.to;
    setFilters((current) => ({ ...current, [key]: value }));
    setActivePreset(detectPeriodPreset(nextFrom, nextTo, referenceToday()));
  }

  function handleStatusChange(value: SystemBillingStatusFilter) {
    setFilters((current) => ({ ...current, status: value }));
  }

  function handleClearFilters() {
    const period = periodForPreset(
      DEFAULT_BILLING_PERIOD_PRESET,
      referenceToday(),
    );
    setActivePreset(DEFAULT_BILLING_PERIOD_PRESET);
    setFilters({
      from: period.from,
      to: period.to,
      status: "ALL",
      q: "",
      contract_ends_before: "",
    });
  }

  function handleRetry() {
    setError(null);
    setReloadTick((value) => value + 1);
  }

  function paymentCountText(count: number): string {
    return count === 1
      ? t("system.dashboard.paymentCountSingle")
      : t("system.dashboard.paymentCountPlural", { count });
  }

  async function handleExport(format: SystemBillingExportFormat) {
    if (exporting) return;
    setExporting(format);
    setError(null);
    setNotice(null);
    try {
      const result = await downloadSystemBillingExport(filters, format);
      setNotice(
        t("system.dashboard.export.success", { filename: result.filename }),
      );
    } catch (err) {
      if (handleAuthFailure(err)) return;
      setError(
        err instanceof Error
          ? err.message
          : t("system.dashboard.export.error"),
      );
    } finally {
      setExporting(null);
    }
  }

  async function loadTenantsSafely(): Promise<void> {
    try {
      await loadTenants();
    } catch (err) {
      handleAuthFailure(err);
    }
  }

  async function refreshAfterAction() {
    setReloadTick((value) => value + 1);
    try {
      await loadTenants();
    } catch (err) {
      if (handleAuthFailure(err)) return;
      setError(
        err instanceof Error
          ? err.message
          : t("system.dashboard.details.loadError"),
      );
    }
  }

  function handleOpenDetails(clinic: SystemBillingClinicRow) {
    setDetailsId(clinic.tenant_id);
    setTenantsError(null);
    void loadTenantsSafely();
  }

  const handleTenantUpdated = useCallback(
    (updated: SystemTenant) => {
      setTenants((current) => ({ ...current, [updated.id]: updated }));
      setReloadTick((value) => value + 1);
      void loadTenants().catch((err: unknown) => {
        handleAuthFailure(err);
      });
    },
    [handleAuthFailure, loadTenants],
  );

  const handleReloadTenants = useCallback(async () => {
    setReloadTick((value) => value + 1);
    try {
      await loadTenants();
    } catch (err) {
      if (handleAuthFailure(err)) return;
      throw err;
    }
  }, [handleAuthFailure, loadTenants]);

  function openBlockModal(clinic: SystemBillingClinicRow) {
    if (modalBusy || stepUpIntent) return;
    setModal({ kind: "block", clinic });
    setBlockReason("");
    setModalError(null);
  }

  function openActivateModal(clinic: SystemBillingClinicRow) {
    if (modalBusy || stepUpIntent) return;
    setModal({ kind: "activate", clinic });
    setActivateUntil(addDaysToIsoDate(referenceToday(), 7) ?? "");
    setModalError(null);
  }

  function closeModal() {
    if (modalBusy) return;
    setModal(null);
    setModalError(null);
  }

  function handleStepUpCancel() {
    setStepUpIntent(null);
  }

  function handleStepUpConfirm(stepUpToken: string) {
    const intent = stepUpIntent;
    if (!intent) return;
    setStepUpIntent(null);
    void intent.run(stepUpToken);
  }

  function handleBlockSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!modal || modal.kind !== "block" || modalBusy || stepUpIntent) return;
    const reason = blockReason.trim();
    if (!reason) {
      setModalError(t("system.billing.blockReasonRequired"));
      return;
    }
    const clinic = modal.clinic;
    setModalError(null);
    setModal(null);
    setStepUpIntent({
      action: SYSTEM_STEP_UP_ACTIONS.blockTenant,
      tenantId: clinic.tenant_id,
      tenantName: clinic.name,
      run: async (stepUpToken) => {
        setModalBusy(true);
        setError(null);
        setNotice(null);
        try {
          const updated = await blockSystemTenant(
            clinic.tenant_id,
            reason,
            stepUpToken,
          );
          setTenants((current) => ({ ...current, [updated.id]: updated }));
          setBlockReason("");
          setNotice(
            t("system.billing.blockedNotice", { name: clinic.name }),
          );
          await refreshAfterAction();
        } catch (err) {
          if (handleAuthFailure(err)) return;
          setModal({ kind: "block", clinic });
          setModalError(
            err instanceof Error
              ? err.message
              : t("system.billing.actionError"),
          );
        } finally {
          setModalBusy(false);
        }
      },
    });
  }

  function handleActivateSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!modal || modal.kind !== "activate" || modalBusy || stepUpIntent) {
      return;
    }
    let overrideUntil: string | null = null;
    if (activateUntil.trim()) {
      overrideUntil = parseIsoDateInput(activateUntil);
      if (!overrideUntil) {
        setModalError(t("system.billing.invalidDate"));
        return;
      }
    }
    const clinic = modal.clinic;
    const blocked = clinic.status === "BLOCKED";
    setModalError(null);
    setModal(null);
    setStepUpIntent({
      action: blocked
        ? SYSTEM_STEP_UP_ACTIONS.unblockTenant
        : SYSTEM_STEP_UP_ACTIONS.reactivateTenant,
      tenantId: clinic.tenant_id,
      tenantName: clinic.name,
      run: async (stepUpToken) => {
        setModalBusy(true);
        setError(null);
        setNotice(null);
        try {
          const updated = blocked
            ? await unblockSystemTenant(
                clinic.tenant_id,
                overrideUntil,
                stepUpToken,
              )
            : await reactivateSystemTenant(
                clinic.tenant_id,
                overrideUntil,
                stepUpToken,
              );
          setTenants((current) => ({ ...current, [updated.id]: updated }));
          setNotice(
            blocked
              ? t("system.billing.unblockedNotice", { name: clinic.name })
              : t("system.billing.reactivatedNotice", { name: clinic.name }),
          );
          await refreshAfterAction();
        } catch (err) {
          if (handleAuthFailure(err)) return;
          setModal({ kind: "activate", clinic });
          setModalError(
            err instanceof Error
              ? err.message
              : t("system.billing.actionError"),
          );
        } finally {
          setModalBusy(false);
        }
      },
    });
  }

  if (authState === "checking") {
    return (
      <main className="shell">
        <section className="card">
          <p className="subtitle">{t("system.dashboard.loading")}</p>
        </section>
      </main>
    );
  }

  if (authState === "anonymous") {
    return (
      <SystemLoginCard
        title={t("system.dashboard.title")}
        subtitle={t("system.dashboard.loginSubtitle")}
        onSubmit={handleLogin}
      />
    );
  }

  const detailsClinic =
    dashboard?.clinics.find((item) => item.tenant_id === detailsId) ?? null;
  const detailsTenant = detailsId ? tenants[detailsId] ?? null : null;
  const detailsName =
    detailsTenant?.name ?? detailsClinic?.name ?? detailsId ?? "";

  return (
    <main className="system-shell system-dashboard-shell">
      <header className="system-header system-dashboard-header">
        <div>
          <span className="badge">Major Studio</span>
          <h1>{t("system.dashboard.title")}</h1>
          <p className="muted-small">{t("system.dashboard.subtitle")}</p>
        </div>
        <div className="system-header-actions">
          <Link href="/sistema" className="button button-small button-ghost">
            {t("system.dashboard.settingsLink")}
          </Link>
          <button
            className="button button-small button-ghost"
            type="button"
            onClick={() => void handleLogout()}
          >
            {t("system.logout")}
          </button>
        </div>
      </header>

      {notice || error ? (
        <div className="system-feedback" aria-live="polite">
          {error ? (
            <div className="system-feedback-row">
              <p className="error" role="alert">
                {error}
              </p>
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={handleRetry}
              >
                {t("system.dashboard.retry")}
              </button>
            </div>
          ) : null}
          {notice ? <p className="public-notice">{notice}</p> : null}
        </div>
      ) : null}

      <section
        className="panel system-filters"
        aria-labelledby="dashboard-filters-title"
      >
        <div className="system-filters-head">
          <div>
            <h2 id="dashboard-filters-title">
              {t("system.dashboard.filtersTitle")}
            </h2>
            {dashboard ? (
              <p className="muted-small">
                {t("system.dashboard.periodRange", {
                  from: formatDashboardDate(dashboard.period_from),
                  to: formatDashboardDate(dashboard.period_to),
                })}
              </p>
            ) : null}
          </div>
          <div className="system-filters-actions">
            <button
              type="button"
              className="button button-small button-ghost"
              disabled={exporting !== null}
              aria-busy={exporting === "xlsx"}
              onClick={() => void handleExport("xlsx")}
            >
              {exporting === "xlsx"
                ? t("system.dashboard.export.exporting")
                : t("system.dashboard.export.xlsx")}
            </button>
            <button
              type="button"
              className="button button-small button-ghost"
              disabled={exporting !== null}
              aria-busy={exporting === "csv"}
              onClick={() => void handleExport("csv")}
            >
              {exporting === "csv"
                ? t("system.dashboard.export.exporting")
                : t("system.dashboard.export.csv")}
            </button>
          </div>
        </div>

        <div
          className="system-preset-row"
          role="group"
          aria-label={t("system.dashboard.presetsAria")}
        >
          {BILLING_PERIOD_PRESETS.map((preset) => (
            <button
              key={preset}
              type="button"
              className={`system-preset${
                activePreset === preset ? " active" : ""
              }`}
              aria-pressed={activePreset === preset}
              onClick={() => applyPreset(preset)}
            >
              {t(`system.dashboard.preset.${preset}`)}
            </button>
          ))}
        </div>

        <div className="system-filters-grid">
          <div className="field">
            <label htmlFor="dashboard-from">
              {t("system.dashboard.filter.from")}
            </label>
            <input
              id="dashboard-from"
              type="date"
              value={filters.from}
              onChange={(event) => handleDateChange("from", event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="dashboard-to">
              {t("system.dashboard.filter.to")}
            </label>
            <input
              id="dashboard-to"
              type="date"
              value={filters.to}
              onChange={(event) => handleDateChange("to", event.target.value)}
            />
          </div>
          <div className="field">
            <label htmlFor="dashboard-status">
              {t("system.dashboard.filter.status")}
            </label>
            <select
              id="dashboard-status"
              value={filters.status}
              onChange={(event) =>
                handleStatusChange(
                  event.target.value as SystemBillingStatusFilter,
                )
              }
            >
              {SYSTEM_BILLING_STATUS_FILTERS.map((status) => (
                <option key={status} value={status}>
                  {t(billingStatusFilterLabelKey(status))}
                </option>
              ))}
            </select>
          </div>
          <div className="field">
            <label htmlFor="dashboard-q">
              {t("system.dashboard.filter.search")}
            </label>
            <input
              id="dashboard-q"
              type="search"
              value={filters.q}
              placeholder={t("system.dashboard.filter.searchPlaceholder")}
              onChange={(event) =>
                setFilters((current) => ({
                  ...current,
                  q: event.target.value,
                }))
              }
            />
          </div>
          <div className="field">
            <label htmlFor="dashboard-contract-ends">
              {t("system.dashboard.filter.contractEndsBefore")}
            </label>
            <input
              id="dashboard-contract-ends"
              type="date"
              value={filters.contract_ends_before}
              onChange={(event) =>
                setFilters((current) => ({
                  ...current,
                  contract_ends_before: event.target.value,
                }))
              }
            />
          </div>
          <div className="system-filter-clear">
            <button
              type="button"
              className="button button-small button-ghost"
              onClick={handleClearFilters}
            >
              {t("system.dashboard.filter.clear")}
            </button>
          </div>
        </div>
        {fetching && dashboard ? (
          <p className="muted-small system-refreshing" role="status">
            {t("system.dashboard.refreshing")}
          </p>
        ) : null}
      </section>

      {dashboard === null ? (
        error ? null : (
          <section
            className="panel system-dashboard-loading"
            aria-busy="true"
            aria-live="polite"
          >
            <p className="subtitle">{t("system.dashboard.loading")}</p>
            <div className="system-kpi-grid" aria-hidden="true">
              {Array.from({ length: 4 }).map((_, index) => (
                <div key={index} className="system-kpi-card system-skeleton" />
              ))}
            </div>
          </section>
        )
      ) : (
        <>
          <section
            className="system-kpi-grid"
            aria-label={t("system.dashboard.kpiAria")}
          >
            <KpiCard
              label={t("system.dashboard.kpi.totalTenants")}
              value={String(dashboard.summary.total_tenants)}
              hint={t("system.dashboard.kpi.totalDetail", {
                configured: dashboard.summary.configured_tenants,
                unconfigured: dashboard.summary.unconfigured_tenants,
              })}
            />
            <KpiCard
              label={t("system.dashboard.kpi.active")}
              value={String(dashboard.summary.active_tenants)}
              tone="success"
            />
            <KpiCard
              label={t("system.dashboard.kpi.pastDue")}
              value={String(dashboard.summary.past_due_tenants)}
              tone="warning"
            />
            <KpiCard
              label={t("system.dashboard.kpi.blocked")}
              value={String(dashboard.summary.blocked_tenants)}
              tone="danger"
              hint={
                dashboard.summary.canceled_tenants > 0
                  ? t("system.dashboard.kpi.canceledDetail", {
                      count: dashboard.summary.canceled_tenants,
                    })
                  : undefined
              }
            />
            <KpiCard
              label={t("system.dashboard.kpi.received")}
              value={formatBrl(dashboard.summary.total_paid_in_period)}
              hint={paymentCountText(
                dashboard.summary.payments_count_in_period,
              )}
              tone="primary"
            />
            <KpiCard
              label={t("system.dashboard.kpi.payingTenants")}
              value={String(dashboard.summary.paying_tenants_in_period)}
              hint={`${t("system.dashboard.kpi.payingDetail", {
                paying: dashboard.summary.paying_tenants_in_period,
                configured: dashboard.summary.configured_tenants,
              })} · ${t("system.dashboard.kpi.averageTicket", {
                amount: formatBrl(dashboard.summary.average_ticket_in_period),
              })}`}
            />
            <KpiCard
              label={t("system.dashboard.kpi.mrr")}
              value={formatBrl(dashboard.summary.mrr)}
              tone="primary"
            />
            <KpiCard
              label={t("system.dashboard.kpi.overdueAmount")}
              value={formatBrl(dashboard.summary.overdue_amount)}
              tone="warning"
            />
            <KpiCard
              label={t("system.dashboard.kpi.contractsEndingSoon")}
              value={String(dashboard.summary.contracts_ending_soon)}
              tone="warning"
            />
          </section>

          <section
            className="system-charts-grid"
            aria-label={t("system.dashboard.chartsAria")}
          >
            <MonthlyRevenueChart data={dashboard.monthly_series} />
            <StatusDistributionChart
              data={dashboard.status_distribution}
              activeStatus={filters.status}
              onSelectStatus={handleStatusChange}
            />
            <TopClinicsChart data={dashboard.top_clinics} />
            <PaymentMethodsChart data={dashboard.payment_methods} />
          </section>

          <section
            className="panel system-table-card"
            aria-labelledby="dashboard-clinics-title"
          >
            <div className="system-table-head">
              <div>
                <h2 id="dashboard-clinics-title">
                  {t("system.dashboard.tableTitle")}
                </h2>
                <p className="muted-small">
                  {t("system.dashboard.tableSubtitle")}
                </p>
              </div>
              <span className="badge">{dashboard.clinics.length}</span>
            </div>
            <div className="system-table-scroll">
              <table className="system-table">
                <thead>
                  <tr>
                    <th scope="col">
                      {t("system.dashboard.table.clinic")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.status")}
                    </th>
                    <th scope="col">{t("system.dashboard.table.plan")}</th>
                    <th scope="col">
                      {t("system.dashboard.table.dueClosing")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.paidUntil")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.contract")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.lastPayment")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.paidInPeriod")}
                    </th>
                    <th scope="col">
                      {t("system.dashboard.table.actions")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {dashboard.clinics.length === 0 ? (
                    <tr>
                      <td className="system-table-empty" colSpan={9}>
                        {t("system.dashboard.table.empty")}
                      </td>
                    </tr>
                  ) : (
                    dashboard.clinics.map((clinic) => (
                      <tr key={clinic.tenant_id}>
                        <td>
                          <div className="system-clinic-cell">
                            <strong>{clinic.name}</strong>
                            <span className="muted-small">{clinic.slug}</span>
                            {clinic.contract_ends_soon ? (
                              <span className="pill pill-warning">
                                {t("system.dashboard.contractEndingBadge")}
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <div className="system-status-cell">
                            <span
                              className={billingStatusPillClass(clinic.status)}
                            >
                              {t(
                                billingStatusLabelKey(clinic.status),
                                undefined,
                                clinic.status,
                              )}
                            </span>
                            {!clinic.is_active &&
                            clinic.status !== "BLOCKED" &&
                            clinic.status !== "CANCELED" ? (
                              <span className="pill pill-blocked">
                                {t("system.billing.inactive")}
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <div className="system-cell-stack">
                            <span>
                              {clinic.plan_name.trim()
                                ? clinic.plan_name
                                : t("system.billing.notConfigured")}
                            </span>
                            <span className="muted-small">
                              {formatBrl(clinic.monthly_price)}
                            </span>
                          </div>
                        </td>
                        <td>
                          <div className="system-cell-stack">
                            <span>
                              {t("system.dashboard.table.dueDayShort", {
                                day: clinic.due_day,
                              })}
                            </span>
                            <span className="muted-small">
                              {clinic.closing_day !== null
                                ? t(
                                    "system.dashboard.table.closingDayShort",
                                    { day: clinic.closing_day },
                                  )
                                : "—"}
                            </span>
                          </div>
                        </td>
                        <td>
                          <div className="system-cell-stack">
                            <span>
                              {clinic.paid_until
                                ? formatDashboardDate(clinic.paid_until)
                                : t("system.billing.paidUntilNone")}
                            </span>
                            {clinic.overdue_days > 0 ? (
                              <span className="pill pill-warning">
                                {clinic.overdue_days === 1
                                  ? t("system.dashboard.table.overdueOne")
                                  : t("system.dashboard.table.overdueMany", {
                                      days: clinic.overdue_days,
                                    })}
                              </span>
                            ) : null}
                            {clinic.access_override_until ? (
                              <span className="muted-small">
                                {t(
                                  "system.dashboard.table.accessOverrideShort",
                                  {
                                    date: formatDashboardDate(
                                      clinic.access_override_until,
                                    ),
                                  },
                                )}
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          <div className="system-cell-stack">
                            {clinic.contract_started_on ||
                            clinic.contract_ends_on ? (
                              <span>
                                {clinic.contract_started_on
                                  ? formatDashboardDate(
                                      clinic.contract_started_on,
                                    )
                                  : "—"}{" "}
                                →{" "}
                                {clinic.contract_ends_on
                                  ? formatDashboardDate(clinic.contract_ends_on)
                                  : "—"}
                              </span>
                            ) : (
                              <span className="muted-small">
                                {t(
                                  "system.dashboard.table.contractNotInformed",
                                )}
                              </span>
                            )}
                            {clinic.contract_ends_soon ? (
                              <span className="pill pill-warning">
                                {t("system.dashboard.contractEndingBadge")}
                              </span>
                            ) : null}
                          </div>
                        </td>
                        <td>
                          {clinic.last_payment_at ? (
                            <div className="system-cell-stack">
                              <span>
                                {formatDashboardDate(clinic.last_payment_at)}
                              </span>
                              {clinic.last_payment_amount !== null ? (
                                <span className="muted-small">
                                  {formatBrl(clinic.last_payment_amount)}
                                </span>
                              ) : null}
                            </div>
                          ) : (
                            <span className="muted-small">—</span>
                          )}
                        </td>
                        <td>
                          {clinic.paid_in_period ||
                          clinic.payments_count_in_period > 0 ? (
                            <div className="system-cell-stack">
                              <strong>
                                {formatBrl(clinic.paid_amount_in_period)}
                              </strong>
                              <span className="muted-small">
                                {paymentCountText(
                                  clinic.payments_count_in_period,
                                )}
                              </span>
                            </div>
                          ) : (
                            <span className="muted-small">—</span>
                          )}
                        </td>
                        <td>
                          <div className="system-row-actions">
                            {clinic.status !== "BLOCKED" &&
                            clinic.status !== "CANCELED" ? (
                              <button
                                type="button"
                                className="button button-small button-danger"
                                onClick={() => openBlockModal(clinic)}
                                aria-label={`${t(
                                  "system.dashboard.actions.block",
                                )} ${clinic.name}`}
                              >
                                {t("system.dashboard.actions.block")}
                              </button>
                            ) : null}
                            {clinic.status === "BLOCKED" ||
                            clinic.status === "CANCELED" ||
                            !clinic.is_active ? (
                              <button
                                type="button"
                                className="button button-small"
                                onClick={() => openActivateModal(clinic)}
                                aria-label={`${t(
                                  "system.dashboard.actions.activate",
                                )} ${clinic.name}`}
                              >
                                {t("system.dashboard.actions.activate")}
                              </button>
                            ) : null}
                            <button
                              type="button"
                              className="button button-small button-ghost"
                              onClick={() => handleOpenDetails(clinic)}
                              aria-label={`${t(
                                "system.dashboard.actions.details",
                              )} ${clinic.name}`}
                            >
                              {t("system.dashboard.actions.details")}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      <DashboardDialog
        open={modal?.kind === "block"}
        titleId="block-modal-title"
        onClose={closeModal}
        busy={modalBusy}
      >
        {modal?.kind === "block" ? (
          <form className="system-modal-form" onSubmit={handleBlockSubmit}>
            <div className="system-modal-head">
              <div>
                <h2 id="block-modal-title">
                  {t("system.dashboard.blockModalTitle")}
                </h2>
                <p className="muted-small">
                  {t("system.dashboard.blockModalDescription", {
                    name: modal.clinic.name,
                  })}
                </p>
              </div>
              <button
                type="button"
                className="system-icon-button"
                onClick={closeModal}
                disabled={modalBusy}
                aria-label={t("system.dashboard.actions.close")}
              >
                ×
              </button>
            </div>
            {modalError ? (
              <p className="error" role="alert">
                {modalError}
              </p>
            ) : null}
            <div className="field">
              <label htmlFor="block-modal-reason">
                {t("system.billing.blockedReason")}
              </label>
              <textarea
                id="block-modal-reason"
                rows={3}
                value={blockReason}
                onChange={(event) => setBlockReason(event.target.value)}
                required
                disabled={modalBusy}
                data-autofocus
              />
            </div>
            <div className="system-modal-actions">
              <button
                type="button"
                className="button button-ghost"
                onClick={closeModal}
                disabled={modalBusy}
              >
                {t("system.dashboard.actions.cancel")}
              </button>
              <button
                type="submit"
                className="button button-danger"
                disabled={modalBusy}
              >
                {modalBusy
                  ? t("system.billing.blocking")
                  : t("system.billing.blockAction")}
              </button>
            </div>
          </form>
        ) : null}
      </DashboardDialog>

      <DashboardDialog
        open={modal?.kind === "activate"}
        titleId="activate-modal-title"
        onClose={closeModal}
        busy={modalBusy}
      >
        {modal?.kind === "activate" ? (
          <form className="system-modal-form" onSubmit={handleActivateSubmit}>
            <div className="system-modal-head">
              <div>
                <h2 id="activate-modal-title">
                  {t("system.dashboard.activateModalTitle")}
                </h2>
                <p className="muted-small">
                  {t("system.dashboard.activateModalDescription", {
                    name: modal.clinic.name,
                  })}
                </p>
              </div>
              <button
                type="button"
                className="system-icon-button"
                onClick={closeModal}
                disabled={modalBusy}
                aria-label={t("system.dashboard.actions.close")}
              >
                ×
              </button>
            </div>
            {modalError ? (
              <p className="error" role="alert">
                {modalError}
              </p>
            ) : null}
            <div className="field">
              <label htmlFor="activate-modal-until">
                {t("system.billing.accessOverrideUntil")}
              </label>
              <input
                id="activate-modal-until"
                type="date"
                value={activateUntil}
                onChange={(event) => setActivateUntil(event.target.value)}
                disabled={modalBusy}
                data-autofocus
              />
              <span className="muted-small">
                {t("system.dashboard.overrideHint")}
              </span>
            </div>
            <div className="system-modal-actions">
              <button
                type="button"
                className="button button-ghost"
                onClick={closeModal}
                disabled={modalBusy}
              >
                {t("system.dashboard.actions.cancel")}
              </button>
              <button
                type="submit"
                className="button"
                disabled={modalBusy}
              >
                {modalBusy
                  ? t("system.dashboard.actions.activating")
                  : t("system.dashboard.actions.activate")}
              </button>
            </div>
          </form>
        ) : null}
      </DashboardDialog>

      <SystemStepUpDialog
        open={stepUpIntent !== null}
        action={stepUpIntent?.action ?? null}
        tenantId={stepUpIntent?.tenantId ?? ""}
        tenantName={stepUpIntent?.tenantName}
        onCancel={handleStepUpCancel}
        onConfirm={handleStepUpConfirm}
      />

      <DashboardDialog
        open={detailsId !== null}
        titleId="details-drawer-title"
        onClose={() => setDetailsId(null)}
        variant="drawer"
      >
        <div className="system-drawer-head">
          <div>
            <h2 id="details-drawer-title">
              {t("system.dashboard.details.title")}
            </h2>
            {detailsName ? (
              <p className="muted-small">{detailsName}</p>
            ) : null}
          </div>
          <button
            type="button"
            className="system-icon-button"
            onClick={() => setDetailsId(null)}
            aria-label={t("system.dashboard.actions.close")}
          >
            ×
          </button>
        </div>
        <div className="system-drawer-body">
          {error || notice ? (
            <div className="system-feedback system-feedback-drawer" aria-live="polite">
              {error ? (
                <p className="error" role="alert">
                  {error}
                </p>
              ) : null}
              {notice ? <p className="public-notice">{notice}</p> : null}
            </div>
          ) : null}
          {tenantsError ? (
            <div className="system-inline-error">
              <p className="error" role="alert">
                {tenantsError}
              </p>
              <button
                type="button"
                className="button button-small button-ghost"
                onClick={() => void loadTenantsSafely()}
              >
                {t("system.dashboard.retry")}
              </button>
            </div>
          ) : null}
          {tenantsLoading && !detailsTenant ? (
            <p className="muted-small">
              {t("system.dashboard.details.loading")}
            </p>
          ) : detailsTenant ? (
            <SystemTenantCard
              key={detailsTenant.id}
              tenant={detailsTenant}
              effectiveStatus={detailsClinic?.status}
              onTenantUpdated={handleTenantUpdated}
              onReloadTenants={handleReloadTenants}
              onNotice={setNotice}
              onError={setError}
            />
          ) : !tenantsError ? (
            <p className="muted-small">
              {t("system.dashboard.details.notFound")}
            </p>
          ) : null}
        </div>
      </DashboardDialog>
    </main>
  );
}
