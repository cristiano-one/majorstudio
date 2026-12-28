import { describe, expect, it } from "vitest";

import type { UserSummary } from "../src/api";
import {
  buildPartnerOptions,
  canManagePartnerPayouts,
  canManagePayroll,
  canManageTithe,
  isPartnerEmploymentType,
  isTitheModuleEnabled,
  isValidIsoDate,
  validatePartnerPayoutForm,
  validatePayrollForm,
  validateQuickPay,
  validateTitheForm,
  type PartnerPayoutFormValues,
  type PayrollFormValues,
} from "../src/modules/finance/specializedHelpers";
import {
  commissionRuleText,
  employmentTypeLabel,
  payrollKindLabel,
  payrollStatusLabel,
  specializedText,
} from "../src/modules/finance/specializedMessages";
import type {
  PartnerSummaryItem,
  PayrollKind,
} from "../src/modules/finance/specializedTypes";

function makeUser(
  overrides: Partial<UserSummary> & Pick<UserSummary, "id" | "full_name">,
): UserSummary {
  return {
    email: `${overrides.id}@example.com`,
    role: "COLLABORATOR",
    is_active: true,
    commission_percentage: null,
    commission_base: "GROSS",
    can_manage_ai_inbox: false,
    ...overrides,
  };
}

function makeSummary(
  overrides: Partial<PartnerSummaryItem> &
    Pick<PartnerSummaryItem, "user_id" | "full_name">,
): PartnerSummaryItem {
  return {
    employment_type: "PARTNER",
    commission_percentage: "50.00",
    commission_base: "GROSS",
    completed_appointments: 0,
    completed_sales: 0,
    gross_revenue: "0.00",
    commission_accrued: "0.00",
    payouts_paid: "0.00",
    payouts_pending: "0.00",
    balance: "0.00",
    ...overrides,
  };
}

const basePayrollForm: PayrollFormValues = {
  editingId: null,
  editingStatus: null,
  userId: "user-1",
  kind: "SALARY",
  description: "  Salário de março  ",
  amountInput: "1.234,56",
  competenceDate: "2026-03-31",
  status: "PENDING",
  cashDate: "2026-03-31",
  accountId: "acc-1",
};

const basePartnerForm: PartnerPayoutFormValues = {
  editingId: null,
  editingStatus: null,
  partnerId: "partner-1",
  description: "  Repasse de março  ",
  amountInput: "890,10",
  competenceDate: "2026-03-31",
  status: "PENDING",
  cashDate: "2026-03-31",
  accountId: "acc-1",
};

describe("rótulos especializados do financeiro", () => {
  it("traduz tipos de folha e repasse nos três idiomas", () => {
    const cases: [PayrollKind, string, string, string][] = [
      ["SALARY", "Salário", "Salary", "Salario"],
      ["ADVANCE", "Adiantamento", "Advance", "Adelanto"],
      ["PRO_LABORE", "Pró-labore", "Pro-labore", "Pró-labore"],
      [
        "COMMISSION_PAYOUT",
        "Repasse de comissão",
        "Commission payout",
        "Pago de comisión",
      ],
      [
        "PARTNER_PAYOUT",
        "Repasse de parceiro",
        "Partner payout",
        "Pago a socio",
      ],
    ];
    for (const [kind, pt, en, es] of cases) {
      expect(payrollKindLabel(kind, "pt-BR")).toBe(pt);
      expect(payrollKindLabel(kind, "en-US")).toBe(en);
      expect(payrollKindLabel(kind, "es-ES")).toBe(es);
    }
  });

  it("traduz status de pagamento nos três idiomas", () => {
    expect(payrollStatusLabel("PAID", "pt-BR")).toBe("Pago");
    expect(payrollStatusLabel("PAID", "en-US")).toBe("Paid");
    expect(payrollStatusLabel("PAID", "es-ES")).toBe("Pagado");
    expect(payrollStatusLabel("PENDING", "pt-BR")).toBe("Pendente");
    expect(payrollStatusLabel("PENDING", "en-US")).toBe("Pending");
    expect(payrollStatusLabel("PENDING", "es-ES")).toBe("Pendiente");
  });

  it("traduz vínculo, regra de comissão e interpolação local", () => {
    expect(employmentTypeLabel("EMPLOYEE", "pt-BR")).toBe("Funcionário");
    expect(employmentTypeLabel("PARTNER", "en-US")).toBe("Partner");
    expect(employmentTypeLabel("MEI", "es-ES")).toBe("MEI");
    expect(
      commissionRuleText(
        { commission_percentage: "50.00", commission_base: "GROSS" },
        "pt-BR",
      ),
    ).toBe("50.00% · bruto");
    expect(
      commissionRuleText(
        { commission_percentage: "40.00", commission_base: "NET" },
        "en-US",
      ),
    ).toBe("40.00% · net");
    expect(
      commissionRuleText(
        { commission_percentage: null, commission_base: "GROSS" },
        "es-ES",
      ),
    ).toBe("—");
    expect(
      specializedText("pt-BR", "payroll.confirmDelete", {
        description: "Março",
      }),
    ).toBe('Excluir "Março" da folha?');
  });
});

describe("gating e opções de parceiros", () => {
  it("restringe folha, repasses e dízimo ao OWNER", () => {
    expect(canManagePayroll({ role: "OWNER" })).toBe(true);
    expect(canManagePayroll({ role: "ADMIN" })).toBe(false);
    expect(canManagePayroll({ role: "COLLABORATOR" })).toBe(false);
    expect(canManagePayroll(null)).toBe(false);
    expect(canManagePartnerPayouts({ role: "OWNER" })).toBe(true);
    expect(canManagePartnerPayouts({ role: "ADMIN" })).toBe(false);
    expect(canManagePartnerPayouts({ role: "COLLABORATOR" })).toBe(false);
  });

  it("exige flag de dízimo/oferta ativa além de OWNER", () => {
    expect(isTitheModuleEnabled({ enable_tithe_and_offering: true })).toBe(
      true,
    );
    expect(isTitheModuleEnabled({ enable_tithe_and_offering: false })).toBe(
      false,
    );
    expect(isTitheModuleEnabled({})).toBe(false);
    expect(isTitheModuleEnabled(null)).toBe(false);
    expect(
      canManageTithe(
        { role: "OWNER" },
        { enable_tithe_and_offering: true },
      ),
    ).toBe(true);
    expect(
      canManageTithe(
        { role: "OWNER" },
        { enable_tithe_and_offering: false },
      ),
    ).toBe(false);
    expect(
      canManageTithe(
        { role: "ADMIN" },
        { enable_tithe_and_offering: true },
      ),
    ).toBe(false);
    expect(canManageTithe({ role: "OWNER" }, null)).toBe(false);
  });

  it("identifica vínculos de parceiro e monta opções sem duplicar", () => {
    expect(isPartnerEmploymentType("PARTNER")).toBe(true);
    expect(isPartnerEmploymentType("MEI")).toBe(true);
    expect(isPartnerEmploymentType("EMPLOYEE")).toBe(false);
    expect(isPartnerEmploymentType(undefined)).toBe(false);

    const options = buildPartnerOptions(
      [
        makeUser({
          id: "p1",
          full_name: "Ana",
          employment_type: "PARTNER",
        }),
        makeUser({
          id: "e1",
          full_name: "Bruno",
          employment_type: "EMPLOYEE",
        }),
        makeUser({
          id: "m1",
          full_name: "Carla",
          employment_type: "MEI",
        }),
        makeUser({
          id: "inactive",
          full_name: "Inativo",
          employment_type: "PARTNER",
          is_active: false,
        }),
      ],
      [
        makeSummary({ user_id: "p1", full_name: "Ana (resumo)" }),
        makeSummary({
          user_id: "p2",
          full_name: "Diego",
          employment_type: "PARTNER",
        }),
      ],
    );
    expect(options).toEqual([
      { id: "p1", full_name: "Ana", employment_type: "PARTNER" },
      { id: "m1", full_name: "Carla", employment_type: "MEI" },
      { id: "p2", full_name: "Diego", employment_type: "PARTNER" },
    ]);
  });
});

describe("validações de folha, repasse, pagamento e dízimo", () => {
  it("valida datas ISO reais", () => {
    expect(isValidIsoDate("2026-03-31")).toBe(true);
    expect(isValidIsoDate("2024-02-29")).toBe(true);
    expect(isValidIsoDate("2026-02-29")).toBe(false);
    expect(isValidIsoDate("2026-04-31")).toBe(false);
    expect(isValidIsoDate("2026-13-01")).toBe(false);
    expect(isValidIsoDate("31/03/2026")).toBe(false);
    expect(isValidIsoDate("")).toBe(false);
  });

  it("normaliza e valida verba de folha", () => {
    expect(validatePayrollForm(basePayrollForm)).toEqual({
      ok: true,
      value: {
        userId: "user-1",
        kind: "SALARY",
        description: "Salário de março",
        amount: "1234.56",
        competenceDate: "2026-03-31",
        status: "PENDING",
        cashDate: null,
        accountId: null,
      },
    });
    expect(
      validatePayrollForm({ ...basePayrollForm, userId: "" }),
    ).toEqual({ ok: false, error: "errors.selectProfessional" });
    expect(
      validatePayrollForm({ ...basePayrollForm, description: " x " }),
    ).toEqual({ ok: false, error: "errors.descriptionRequired" });
    for (const invalid of ["abc", "0", "-5", "12,345"]) {
      expect(
        validatePayrollForm({ ...basePayrollForm, amountInput: invalid }),
      ).toEqual({ ok: false, error: "errors.invalidAmount" });
    }
    expect(
      validatePayrollForm({
        ...basePayrollForm,
        competenceDate: "2026-02-30",
      }),
    ).toEqual({ ok: false, error: "errors.invalidDate" });
    expect(
      validatePayrollForm({
        ...basePayrollForm,
        status: "PAID",
        cashDate: "",
      }),
    ).toEqual({ ok: false, error: "errors.paymentDate" });
    expect(
      validatePayrollForm({
        ...basePayrollForm,
        status: "PAID",
        accountId: "",
      }),
    ).toEqual({ ok: false, error: "errors.accountRequired" });
    expect(
      validatePayrollForm({
        ...basePayrollForm,
        status: "PAID",
      }),
    ).toEqual({
      ok: true,
      value: {
        userId: "user-1",
        kind: "SALARY",
        description: "Salário de março",
        amount: "1234.56",
        competenceDate: "2026-03-31",
        status: "PAID",
        cashDate: "2026-03-31",
        accountId: "acc-1",
      },
    });
  });

  it("permite manter a conta ao editar verba já paga, mas exige ao pagar pendente", () => {
    const paidEdit = validatePayrollForm({
      ...basePayrollForm,
      editingId: "payroll-1",
      editingStatus: "PAID",
      status: "PAID",
      accountId: "",
    });
    expect(paidEdit).toEqual({
      ok: true,
      value: {
        userId: "user-1",
        kind: "SALARY",
        description: "Salário de março",
        amount: "1234.56",
        competenceDate: "2026-03-31",
        status: "PAID",
        cashDate: "2026-03-31",
        accountId: null,
      },
    });
    expect(
      validatePayrollForm({
        ...basePayrollForm,
        editingId: "payroll-1",
        editingStatus: "PENDING",
        status: "PAID",
        accountId: "",
      }),
    ).toEqual({ ok: false, error: "errors.accountRequired" });
  });

  it("valida repasse de parceiro e pagamento rápido", () => {
    expect(validatePartnerPayoutForm(basePartnerForm)).toEqual({
      ok: true,
      value: {
        partnerId: "partner-1",
        description: "Repasse de março",
        amount: "890.10",
        competenceDate: "2026-03-31",
        status: "PENDING",
        cashDate: null,
        accountId: null,
      },
    });
    expect(
      validatePartnerPayoutForm({ ...basePartnerForm, partnerId: "" }),
    ).toEqual({ ok: false, error: "errors.selectPartner" });
    expect(
      validatePartnerPayoutForm({
        ...basePartnerForm,
        status: "PAID",
        accountId: "",
      }),
    ).toEqual({ ok: false, error: "errors.accountRequired" });

    expect(
      validateQuickPay({ cashDate: "2026-04-01", accountId: "acc-1" }),
    ).toEqual({
      ok: true,
      value: { cashDate: "2026-04-01", accountId: "acc-1" },
    });
    expect(
      validateQuickPay({ cashDate: "2026-04-31", accountId: "acc-1" }),
    ).toEqual({ ok: false, error: "errors.paymentDate" });
    expect(
      validateQuickPay({ cashDate: "2026-04-01", accountId: "" }),
    ).toEqual({ ok: false, error: "errors.accountRequired" });
  });

  it("valida e normaliza entrega de dízimo/oferta", () => {
    expect(
      validateTitheForm({
        competenceDate: "2026-03-31",
        titheInput: "1.234,56",
        offeringInput: "50,00",
        note: "  Culto de domingo  ",
      }),
    ).toEqual({
      ok: true,
      value: {
        competenceDate: "2026-03-31",
        titheAmount: "1234.56",
        offeringAmount: "50.00",
        note: "Culto de domingo",
      },
    });
    expect(
      validateTitheForm({
        competenceDate: "2026-03-31",
        titheInput: "0,00",
        offeringInput: "",
        note: "",
      }),
    ).toEqual({ ok: false, error: "errors.titheRequired" });
    expect(
      validateTitheForm({
        competenceDate: "2026-03-31",
        titheInput: "-10,00",
        offeringInput: "0",
        note: "",
      }),
    ).toEqual({ ok: false, error: "errors.invalidTitheAmount" });
    expect(
      validateTitheForm({
        competenceDate: "31-03-2026",
        titheInput: "10,00",
        offeringInput: "0",
        note: "",
      }),
    ).toEqual({ ok: false, error: "errors.invalidDate" });
  });
});
