import { describe, expect, it } from "vitest";

import {
  SYSTEM_BILLING_STATUSES,
  SYSTEM_PAYMENT_METHODS,
  addDaysToIsoDate,
  billingStatusLabelKey,
  billingStatusPillClass,
  centsToDecimalString,
  formatBrl,
  isBillingBlocked,
  isBillingCanceled,
  isBillingStatus,
  isPaymentMethod,
  moneyToCents,
  moneyToDecimalInput,
  parseBillingNumber,
  parseIsoDateInput,
  parseMoneyInput,
  parsePositiveMoneyInput,
  paymentMethodLabelKey,
} from "../lib/system-billing";

describe("system billing helpers", () => {
  it("converte valores monetários em string para centavos", () => {
    expect(moneyToCents("R$ 1.234,56")).toBe(123456);
    expect(moneyToCents("199.9")).toBe(19990);
    expect(moneyToCents("49.00")).toBe(4900);
    expect(moneyToCents("")).toBe(0);
  });

  it("formata centavos em decimal canônico e BRL sem float", () => {
    expect(centsToDecimalString(0)).toBe("0.00");
    expect(centsToDecimalString(5)).toBe("0.05");
    expect(centsToDecimalString(19990)).toBe("199.90");
    expect(centsToDecimalString(-5)).toBe("-0.05");

    expect(formatBrl("120.00")).toBe("R$ 120,00");
    expect(formatBrl("1234.5")).toBe("R$ 1.234,50");
    expect(formatBrl("199.90")).toBe("R$ 199,90");
    expect(formatBrl("0.00")).toBe("R$ 0,00");
  });

  it("normaliza o valor mensal para o input decimal", () => {
    expect(moneyToDecimalInput("199.9")).toBe("199.90");
    expect(moneyToDecimalInput("49.00")).toBe("49.00");
    expect(moneyToDecimalInput("1.234,56")).toBe("1234.56");
  });

  it("faz parse de valores BRL digitados para string decimal canônica", () => {
    expect(parseMoneyInput("R$ 1.234,56")).toBe("1234.56");
    expect(parseMoneyInput("1.234,56")).toBe("1234.56");
    expect(parseMoneyInput("1,234.56")).toBe("1234.56");
    expect(parseMoneyInput("199,9")).toBe("199.90");
    expect(parseMoneyInput("199.90")).toBe("199.90");
    expect(parseMoneyInput("0,00")).toBe("0.00");
  });

  it("rejeita valores inválidos, negativos ou com casas demais", () => {
    expect(parseMoneyInput("")).toBeNull();
    expect(parseMoneyInput("   ")).toBeNull();
    expect(parseMoneyInput("abc")).toBeNull();
    expect(parseMoneyInput("R$")).toBeNull();
    expect(parseMoneyInput("-10,00")).toBeNull();
    expect(parseMoneyInput("12,345")).toBeNull();
    expect(parseMoneyInput("10.999")).toBeNull();
  });

  it("exige valor positivo para pagamentos e mensalidade", () => {
    expect(parsePositiveMoneyInput("0,00")).toBeNull();
    expect(parsePositiveMoneyInput("0")).toBeNull();
    expect(parsePositiveMoneyInput("0,01")).toBe("0.01");
    expect(parsePositiveMoneyInput("R$ 199,90")).toBe("199.90");
    expect(parsePositiveMoneyInput("invalido")).toBeNull();
  });

  it("valida inteiros de vencimento e carência dentro do intervalo", () => {
    expect(parseBillingNumber("1", 1, 31)).toBe(1);
    expect(parseBillingNumber("31", 1, 31)).toBe(31);
    expect(parseBillingNumber(10, 1, 31)).toBe(10);
    expect(parseBillingNumber("0", 1, 31)).toBeNull();
    expect(parseBillingNumber("32", 1, 31)).toBeNull();
    expect(parseBillingNumber("1.5", 1, 31)).toBeNull();
    expect(parseBillingNumber("0", 0, 120)).toBe(0);
    expect(parseBillingNumber("120", 0, 120)).toBe(120);
    expect(parseBillingNumber("121", 0, 120)).toBeNull();
    expect(parseBillingNumber("abc", 0, 120)).toBeNull();
  });

  it("valida datas ISO puras (YYYY-MM-DD)", () => {
    expect(parseIsoDateInput("2026-12-29")).toBe("2026-12-29");
    expect(parseIsoDateInput(" 2026-01-01 ")).toBe("2026-01-01");
    expect(parseIsoDateInput("")).toBeNull();
    expect(parseIsoDateInput("29/12/2026")).toBeNull();
    expect(parseIsoDateInput("2026-02-31")).toBeNull();
    expect(parseIsoDateInput("2026-13-01")).toBeNull();
  });

  it("soma dias a uma data ISO pura", () => {
    expect(addDaysToIsoDate("2026-12-29", 7)).toBe("2027-01-05");
    expect(addDaysToIsoDate("2026-02-28", 1)).toBe("2026-03-01");
    expect(addDaysToIsoDate("2024-02-28", 1)).toBe("2024-02-29");
    expect(addDaysToIsoDate("2026-12-29", 0)).toBe("2026-12-29");
    expect(addDaysToIsoDate("2026-02-31", 1)).toBeNull();
    expect(addDaysToIsoDate("invalida", 1)).toBeNull();
  });

  it("mapeia status de billing para chave i18n e classe de pill", () => {
    expect(SYSTEM_BILLING_STATUSES).toEqual([
      "ACTIVE",
      "PAST_DUE",
      "BLOCKED",
      "CANCELED",
    ]);
    expect(isBillingStatus("ACTIVE")).toBe(true);
    expect(isBillingStatus("active")).toBe(false);
    expect(isBillingStatus("OTHER")).toBe(false);

    expect(billingStatusLabelKey("ACTIVE")).toBe(
      "system.billing.status.ACTIVE",
    );
    expect(billingStatusLabelKey("PAST_DUE")).toBe(
      "system.billing.status.PAST_DUE",
    );
    expect(billingStatusLabelKey("BLOCKED")).toBe(
      "system.billing.status.BLOCKED",
    );
    expect(billingStatusLabelKey("CANCELED")).toBe(
      "system.billing.status.CANCELED",
    );
    expect(billingStatusLabelKey("UNCONFIGURED")).toBe(
      "system.billing.status.UNCONFIGURED",
    );
    expect(billingStatusLabelKey("UNKNOWN")).toBe(
      "system.billing.status.UNKNOWN",
    );

    expect(billingStatusPillClass("ACTIVE")).toBe("pill pill-active");
    expect(billingStatusPillClass("PAST_DUE")).toBe("pill pill-warning");
    expect(billingStatusPillClass("BLOCKED")).toBe("pill pill-blocked");
    expect(billingStatusPillClass("CANCELED")).toBe("pill pill-muted");
    expect(billingStatusPillClass("UNCONFIGURED")).toBe("pill pill-muted");
    expect(billingStatusPillClass("UNKNOWN")).toBe("pill pill-muted");

    expect(isBillingBlocked("BLOCKED")).toBe(true);
    expect(isBillingBlocked("ACTIVE")).toBe(false);
    expect(isBillingCanceled("CANCELED")).toBe(true);
    expect(isBillingCanceled("BLOCKED")).toBe(false);
  });

  it("mapeia métodos de pagamento para chaves i18n", () => {
    expect(SYSTEM_PAYMENT_METHODS).toEqual([
      "PIX",
      "BOLETO",
      "CARD",
      "TRANSFER",
      "CASH",
      "OTHER",
    ]);
    for (const method of SYSTEM_PAYMENT_METHODS) {
      expect(isPaymentMethod(method)).toBe(true);
      expect(paymentMethodLabelKey(method)).toBe(
        `system.billing.method.${method}`,
      );
    }
    expect(isPaymentMethod("CRYPTO")).toBe(false);
    expect(paymentMethodLabelKey("CRYPTO")).toBe(
      "system.billing.method.OTHER",
    );
  });
});
