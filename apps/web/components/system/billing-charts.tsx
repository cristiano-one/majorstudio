"use client";

import { useI18n } from "@/components/i18n-provider";
import {
  amountPercentOfTotal,
  barPercent,
  chartMaxCents,
  formatMonthKey,
  percentOfTotal,
  sumMoneyCents,
} from "@/lib/system-dashboard";
import {
  billingStatusLabelKey,
  formatBrl,
  moneyToCents,
  paymentMethodLabelKey,
} from "@/lib/system-billing";
import type {
  SystemBillingEffectiveStatus,
  SystemBillingMonthlyPoint,
  SystemBillingPaymentMethodTotal,
  SystemBillingStatusDistributionItem,
  SystemBillingStatusFilter,
  SystemBillingTopClinic,
} from "@/lib/system-api";

const STATUS_TONE_CLASS: Record<SystemBillingEffectiveStatus, string> = {
  ACTIVE: "system-chart-tone-success",
  PAST_DUE: "system-chart-tone-warning",
  BLOCKED: "system-chart-tone-danger",
  CANCELED: "system-chart-tone-muted",
  UNCONFIGURED: "system-chart-tone-neutral",
};

function paymentCountLabel(
  t: (key: string, vars?: Record<string, string | number>) => string,
  count: number,
): string {
  return count === 1
    ? t("system.dashboard.paymentCountSingle")
    : t("system.dashboard.paymentCountPlural", { count });
}

export function MonthlyRevenueChart({
  data,
}: {
  data: SystemBillingMonthlyPoint[];
}) {
  const { t, locale } = useI18n();
  const maxCents = chartMaxCents(data.map((item) => item.paid_amount));
  const hasValues = maxCents > 0;

  return (
    <section
      className="panel system-chart-card system-chart-wide"
      aria-labelledby="chart-monthly-title"
    >
      <div className="system-chart-head">
        <h2 id="chart-monthly-title">
          {t("system.dashboard.chart.monthlyTitle")}
        </h2>
        <p className="muted-small">
          {t("system.dashboard.chart.monthlySubtitle")}
        </p>
      </div>
      {!hasValues ? (
        <p className="system-chart-empty">{t("system.dashboard.chart.empty")}</p>
      ) : (
        <div className="system-bar-chart-scroll">
          <ul
            className="system-bar-chart"
            aria-label={t("system.dashboard.chart.monthlyTitle")}
          >
            {data.map((item) => {
              const monthLabel = formatMonthKey(item.month, locale);
              const height = barPercent(item.paid_amount, maxCents);
              return (
                <li
                  key={item.month}
                  className="system-bar-item"
                  aria-label={t("system.dashboard.chart.monthItem", {
                    month: monthLabel,
                    amount: formatBrl(item.paid_amount),
                  })}
                >
                  <span className="system-bar-value">
                    {formatBrl(item.paid_amount)}
                  </span>
                  <div className="system-bar-track" aria-hidden="true">
                    <div
                      className="system-bar-fill"
                      style={{ height: `${height}%` }}
                      title={`${monthLabel}: ${formatBrl(
                        item.paid_amount,
                      )} · ${paymentCountLabel(t, item.payments_count)}`}
                    />
                  </div>
                  <span className="system-bar-month">{monthLabel}</span>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}

export function StatusDistributionChart({
  data,
  activeStatus,
  onSelectStatus,
}: {
  data: SystemBillingStatusDistributionItem[];
  activeStatus: SystemBillingStatusFilter;
  onSelectStatus: (status: SystemBillingStatusFilter) => void;
}) {
  const { t } = useI18n();
  const total = data.reduce((sum, item) => sum + item.count, 0);
  const radius = 42;
  const circumference = 2 * Math.PI * radius;
  let cumulativeFraction = 0;

  return (
    <section
      className="panel system-chart-card"
      aria-labelledby="chart-status-title"
    >
      <div className="system-chart-head">
        <h2 id="chart-status-title">
          {t("system.dashboard.chart.statusTitle")}
        </h2>
        <p className="muted-small">
          {t("system.dashboard.chart.statusSubtitle")}
        </p>
      </div>
      {total === 0 ? (
        <p className="system-chart-empty">{t("system.dashboard.chart.empty")}</p>
      ) : (
        <div className="system-donut-layout">
          <div className="system-donut-wrap">
            <svg
              viewBox="0 0 120 120"
              className="system-donut"
              role="img"
              aria-label={t("system.dashboard.chart.statusAria", { total })}
            >
              <circle
                cx="60"
                cy="60"
                r={radius}
                fill="none"
                strokeWidth="14"
                className="system-donut-track"
              />
              {data
                .filter((item) => item.count > 0)
                .map((item) => {
                  const fraction =
                    total > 0 ? item.count / total : 0;
                  const dashLength = fraction * circumference;
                  const offset = cumulativeFraction * circumference;
                  cumulativeFraction += fraction;
                  return (
                    <circle
                      key={item.status}
                      cx="60"
                      cy="60"
                      r={radius}
                      fill="none"
                      strokeWidth="14"
                      className={`system-donut-segment ${
                        STATUS_TONE_CLASS[item.status]
                      }`}
                      strokeDasharray={`${dashLength} ${
                        circumference - dashLength
                      }`}
                      strokeDashoffset={-offset}
                      transform="rotate(-90 60 60)"
                    >
                      <title>
                        {`${t(
                          billingStatusLabelKey(item.status),
                          undefined,
                          item.status,
                        )}: ${item.count}`}
                      </title>
                    </circle>
                  );
                })}
            </svg>
            <div className="system-donut-center" aria-hidden="true">
              <strong>{total}</strong>
              <span>{t("system.dashboard.chart.clinicsLabel")}</span>
            </div>
          </div>
          <ul className="system-donut-legend">
            {data.map((item) => {
              const isActive = activeStatus === item.status;
              const pct = percentOfTotal(item.count, total);
              return (
                <li key={item.status}>
                  <button
                    type="button"
                    className={`system-legend-item${
                      isActive ? " active" : ""
                    }`}
                    aria-pressed={isActive}
                    onClick={() =>
                      onSelectStatus(isActive ? "ALL" : item.status)
                    }
                  >
                    <span
                      className={`system-legend-dot ${
                        STATUS_TONE_CLASS[item.status]
                      }`}
                      aria-hidden="true"
                    />
                    <span className="system-legend-label">
                      {t(
                        billingStatusLabelKey(item.status),
                        undefined,
                        item.status,
                      )}
                    </span>
                    <strong>{item.count}</strong>
                    <span className="system-legend-pct muted-small">
                      {pct}%
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </section>
  );
}

export function TopClinicsChart({ data }: { data: SystemBillingTopClinic[] }) {
  const { t } = useI18n();
  const top = [...data]
    .sort(
      (left, right) =>
        moneyToCents(right.paid_amount) - moneyToCents(left.paid_amount),
    )
    .slice(0, 5);
  const maxCents = chartMaxCents(top.map((item) => item.paid_amount));
  const hasData = top.length > 0 && maxCents > 0;

  return (
    <section
      className="panel system-chart-card"
      aria-labelledby="chart-top-title"
    >
      <div className="system-chart-head">
        <h2 id="chart-top-title">{t("system.dashboard.chart.topTitle")}</h2>
        <p className="muted-small">
          {t("system.dashboard.chart.topSubtitle")}
        </p>
      </div>
      {!hasData ? (
        <p className="system-chart-empty">{t("system.dashboard.chart.empty")}</p>
      ) : (
        <ol className="system-hbar-list">
          {top.map((item) => {
            const width = barPercent(item.paid_amount, maxCents);
            return (
              <li key={item.tenant_id} className="system-hbar-item">
                <div className="system-hbar-head">
                  <span className="system-hbar-name" title={item.name}>
                    {item.name}
                  </span>
                  <span className="system-hbar-amount">
                    {formatBrl(item.paid_amount)}
                  </span>
                </div>
                <div className="system-hbar-track" aria-hidden="true">
                  <div
                    className="system-hbar-fill"
                    style={{ width: `${width}%` }}
                  />
                </div>
                <span className="system-hbar-meta muted-small">
                  {item.slug} · {paymentCountLabel(t, item.payments_count)}
                </span>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

export function PaymentMethodsChart({
  data,
}: {
  data: SystemBillingPaymentMethodTotal[];
}) {
  const { t } = useI18n();
  const sorted = [...data].sort(
    (left, right) => moneyToCents(right.amount) - moneyToCents(left.amount),
  );
  const maxCents = chartMaxCents(sorted.map((item) => item.amount));
  const totalCents = sumMoneyCents(sorted.map((item) => item.amount));
  const hasData = sorted.length > 0 && totalCents > 0;

  return (
    <section
      className="panel system-chart-card system-chart-wide"
      aria-labelledby="chart-methods-title"
    >
      <div className="system-chart-head">
        <h2 id="chart-methods-title">
          {t("system.dashboard.chart.methodsTitle")}
        </h2>
        <p className="muted-small">
          {t("system.dashboard.chart.methodsSubtitle")}
        </p>
      </div>
      {!hasData ? (
        <p className="system-chart-empty">{t("system.dashboard.chart.empty")}</p>
      ) : (
        <ul className="system-hbar-list">
          {sorted.map((item) => {
            const width = barPercent(item.amount, maxCents);
            const share = amountPercentOfTotal(item.amount, totalCents);
            return (
              <li key={item.method} className="system-hbar-item">
                <div className="system-hbar-head">
                  <span className="system-hbar-name">
                    {t(
                      paymentMethodLabelKey(item.method),
                      undefined,
                      item.method,
                    )}
                  </span>
                  <span className="system-hbar-amount">
                    {formatBrl(item.amount)}
                  </span>
                </div>
                <div className="system-hbar-track" aria-hidden="true">
                  <div
                    className="system-hbar-fill system-hbar-fill-alt"
                    style={{ width: `${width}%` }}
                  />
                </div>
                <span className="system-hbar-meta muted-small">
                  {share}% · {paymentCountLabel(t, item.count)}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
