import { describe, expect, it } from "vitest";

import {
  BILLING_PERIOD_PRESETS,
  DEFAULT_BILLING_PERIOD_PRESET,
  SYSTEM_BILLING_STATUS_FILTERS,
  addMonthsIso,
  amountPercentOfTotal,
  barPercent,
  billingExportFallbackFilename,
  billingStatusFilterLabelKey,
  chartMaxCents,
  detectPeriodPreset,
  formatMonthKey,
  parseBillingExportFilename,
  percentOfTotal,
  periodForPreset,
  sumMoneyCents,
  buildSystemBillingQuery,
} from "../lib/system-dashboard";

describe("system dashboard helpers", () => {
  it("soma meses em datas ISO com ajuste de fim de mês", () => {
    expect(addMonthsIso("2026-12-29", -12)).toBe("2025-12-29");
    expect(addMonthsIso("2026-03-31", -1)).toBe("2026-02-28");
    expect(addMonthsIso("2024-03-31", -1)).toBe("2024-02-29");
    expect(addMonthsIso("2026-01-15", 1)).toBe("2026-02-15");
    expect(addMonthsIso("2026-02-31", 1)).toBeNull();
    expect(addMonthsIso("invalida", 1)).toBeNull();
  });

  it("calcula os presets de período a partir de uma data de referência", () => {
    const today = "2026-12-29";
    expect(periodForPreset("current_month", today)).toEqual({
      from: "2026-12-01",
      to: "2026-12-29",
    });
    expect(periodForPreset("last_30_days", today)).toEqual({
      from: "2026-11-30",
      to: "2026-12-29",
    });
    expect(periodForPreset("last_3_months", today)).toEqual({
      from: "2026-10-01",
      to: "2026-12-29",
    });
    expect(periodForPreset("this_year", today)).toEqual({
      from: "2026-01-01",
      to: "2026-12-29",
    });
    expect(periodForPreset("last_12_months", today)).toEqual({
      from: "2026-01-01",
      to: "2026-12-29",
    });
  });

  it("expõe os presets e o preset padrão de últimos 12 meses", () => {
    expect(BILLING_PERIOD_PRESETS).toEqual([
      "current_month",
      "last_30_days",
      "last_3_months",
      "this_year",
      "last_12_months",
    ]);
    expect(DEFAULT_BILLING_PERIOD_PRESET).toBe("last_12_months");
  });

  it("detecta o preset correspondente ao período informado", () => {
    const today = "2026-12-29";
    expect(detectPeriodPreset("2026-12-01", "2026-12-29", today)).toBe(
      "current_month",
    );
    expect(detectPeriodPreset("2026-01-01", "2026-12-29", today)).toBe(
      "this_year",
    );
    expect(
      detectPeriodPreset("2025-07-01", "2026-06-15", "2026-06-15"),
    ).toBe("last_12_months");
    expect(detectPeriodPreset("2026-02-01", "2026-02-20", today)).toBeNull();
    expect(detectPeriodPreset("", "2026-12-29", today)).toBeNull();
  });

  it("formata meses YYYY-MM para os três idiomas", () => {
    expect(formatMonthKey("2025-12", "pt-BR")).toBe("dez/25");
    expect(formatMonthKey("2026-01", "en-US")).toBe("jan/26");
    expect(formatMonthKey("2026-08", "es-ES")).toBe("ago/26");
    expect(formatMonthKey("2026-13", "pt-BR")).toBe("2026-13");
    expect(formatMonthKey("invalido", "pt-BR")).toBe("invalido");
  });

  it("monta query string omitindo filtros vazios", () => {
    const query = buildSystemBillingQuery(
      {
        from: "2026-01-01",
        to: "2026-12-31",
        status: "PAST_DUE",
        q: "  clinica teste  ",
        contract_ends_before: "2027-01-31",
      },
      "xlsx",
    );
    expect(query).toBe(
      "from=2026-01-01&to=2026-12-31&status=PAST_DUE&q=clinica+teste&contract_ends_before=2027-01-31&format=xlsx",
    );
    expect(buildSystemBillingQuery({})).toBe("");
    expect(
      buildSystemBillingQuery({ from: "", status: undefined, q: "   " }),
    ).toBe("");
    expect(buildSystemBillingQuery({ status: "ALL" }, "csv")).toBe(
      "status=ALL&format=csv",
    );
  });

  it("gera nome alternativo e extrai nome do Content-Disposition", () => {
    expect(
      billingExportFallbackFilename("xlsx", {
        from: "2026-01-01",
        to: "2026-12-31",
      }),
    ).toBe("major-clinicas-2026-01-01-2026-12-31.xlsx");
    expect(billingExportFallbackFilename("csv", {})).toBe(
      "major-clinicas-inicio-hoje.csv",
    );

    expect(
      parseBillingExportFilename(
        'attachment; filename="major-clinicas-2026-01-01-2026-12-31.xlsx"',
        "fallback.xlsx",
      ),
    ).toBe("major-clinicas-2026-01-01-2026-12-31.xlsx");
    expect(
      parseBillingExportFilename(
        "attachment; filename*=UTF-8''major-clinicas-2026-01-01-2026-12-31.csv",
        "fallback.csv",
      ),
    ).toBe("major-clinicas-2026-01-01-2026-12-31.csv");
    expect(
      parseBillingExportFilename(
        'attachment; filename="../perigoso.xlsx"',
        "fallback.xlsx",
      ),
    ).toBe(".._perigoso.xlsx");
    expect(parseBillingExportFilename(null, "fallback.csv")).toBe(
      "fallback.csv",
    );
  });

  it("calcula escala e percentuais de gráfico a partir de centavos inteiros", () => {
    expect(chartMaxCents(["10.00", "199.90", "0.00"])).toBe(19990);
    expect(chartMaxCents([])).toBe(0);
    expect(barPercent("99.95", 19990)).toBe(50);
    expect(barPercent("0.00", 19990)).toBe(0);
    expect(barPercent("500.00", 19990)).toBe(100);
    expect(barPercent("10.00", 0)).toBe(0);
    expect(percentOfTotal(1, 3)).toBe(33.33);
    expect(percentOfTotal(3, 3)).toBe(100);
    expect(percentOfTotal(0, 3)).toBe(0);
    expect(percentOfTotal(1, 0)).toBe(0);
    expect(amountPercentOfTotal("50.00", 20000)).toBe(25);
    expect(sumMoneyCents(["10.00", "5.50", "0.01"])).toBe(1551);
  });

  it("mapeia filtros de status para chaves i18n", () => {
    expect(SYSTEM_BILLING_STATUS_FILTERS).toEqual([
      "ALL",
      "ACTIVE",
      "PAST_DUE",
      "BLOCKED",
      "CANCELED",
      "UNCONFIGURED",
    ]);
    for (const filter of SYSTEM_BILLING_STATUS_FILTERS) {
      expect(billingStatusFilterLabelKey(filter)).toBe(
        `system.dashboard.filter.status.${filter}`,
      );
    }
  });
});
