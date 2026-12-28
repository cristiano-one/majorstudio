import { describe, expect, it } from "vitest";

import type {
  AccountBalance,
  FinancialAccount,
  FinancialEntry,
} from "../src/api";
import type { Dre } from "../src/modules/finance/coreApi";
import {
  DEFAULT_ENTRY_FILTERS,
  accountOptionsFromAccounts,
  buildDreRows,
  canAccessFinanceSection,
  commissionEntries,
  entryTotals,
  filterEntries,
  mergeAccountBalances,
  validateAccountDraft,
  validateAccountName,
  validateEntryDraft,
  visibleFinanceSections,
  type EntryDraft,
} from "../src/modules/finance/coreHelpers";
import { financeTranslate } from "../src/modules/finance/coreI18n";

function entry(overrides: Partial<FinancialEntry> = {}): FinancialEntry {
  return {
    id: "entry-1",
    account_id: "acc-1",
    type: "INCOME",
    category: "SERVICE",
    description: "Corte feminino",
    amount: "100.00",
    competence_date: "2026-03-10",
    cash_date: "2026-03-10",
    status: "PAID",
    appointment_id: null,
    ...overrides,
  };
}

const baseEntryDraft: EntryDraft = {
  accountId: "acc-1",
  type: "INCOME",
  category: "SERVICE",
  description: "  Corte feminino  ",
  amount: "100,50",
  competenceDate: "2026-03-10",
  status: "PAID",
  cashDate: "2026-03-11",
};

const baseDre: Dre = {
  from_date: "2026-03-01",
  to_date: "2026-03-31",
  gross_revenue: "1000.00",
  deductions: "50.00",
  costs: "100.00",
  operating_expenses: "200.00",
  net_profit: "650.00",
  commissions_accrued: "80.00",
  tithe_enabled: false,
  tithe_percentage: "10.00",
  tithe_amount: "0.00",
  offering_amount: "0.00",
  after_tithe_and_offering: "650.00",
};

describe("finance core helpers — RBAC das seções", () => {
  it("libera todas as seções para OWNER e bloqueia contas/DRE para ADMIN", () => {
    expect(visibleFinanceSections("OWNER")).toEqual([
      "summary",
      "entries",
      "accounts",
      "dre",
      "sales",
      "commissions",
    ]);
    expect(visibleFinanceSections("ADMIN")).toEqual([
      "summary",
      "entries",
      "sales",
      "commissions",
    ]);
    expect(visibleFinanceSections("COLLABORATOR")).toEqual([]);
  });

  it("valida acesso seção a seção", () => {
    expect(canAccessFinanceSection("OWNER", "accounts")).toBe(true);
    expect(canAccessFinanceSection("OWNER", "dre")).toBe(true);
    expect(canAccessFinanceSection("ADMIN", "accounts")).toBe(false);
    expect(canAccessFinanceSection("ADMIN", "dre")).toBe(false);
    expect(canAccessFinanceSection("ADMIN", "entries")).toBe(true);
    expect(canAccessFinanceSection("ADMIN", "sales")).toBe(true);
    expect(canAccessFinanceSection("ADMIN", "commissions")).toBe(true);
    expect(canAccessFinanceSection("COLLABORATOR", "entries")).toBe(false);
  });
});

describe("finance core helpers — filtros e totais", () => {
  const entries: FinancialEntry[] = [
    entry({
      id: "1",
      account_id: "acc-1",
      status: "PAID",
      type: "INCOME",
      description: "Corte feminino",
      category: "SERVICE",
      amount: "100.00",
    }),
    entry({
      id: "2",
      account_id: "acc-2",
      status: "PENDING",
      type: "EXPENSE",
      description: "Compra de insumos",
      category: "SUPPLIES",
      amount: "30.50",
    }),
    entry({
      id: "3",
      account_id: "acc-1",
      status: "PAID",
      type: "EXPENSE",
      description: "Comissão Ana",
      category: "COMMISSION",
      amount: "20.00",
    }),
  ];

  it("filtra por status, tipo, conta e busca textual", () => {
    expect(filterEntries(entries, DEFAULT_ENTRY_FILTERS).map((e) => e.id)).toEqual(
      ["1", "2", "3"],
    );
    expect(
      filterEntries(entries, {
        ...DEFAULT_ENTRY_FILTERS,
        status: "PENDING",
      }).map((e) => e.id),
    ).toEqual(["2"]);
    expect(
      filterEntries(entries, {
        ...DEFAULT_ENTRY_FILTERS,
        type: "EXPENSE",
      }).map((e) => e.id),
    ).toEqual(["2", "3"]);
    expect(
      filterEntries(entries, {
        ...DEFAULT_ENTRY_FILTERS,
        accountId: "acc-1",
      }).map((e) => e.id),
    ).toEqual(["1", "3"]);
    expect(
      filterEntries(entries, {
        ...DEFAULT_ENTRY_FILTERS,
        query: "  insumos ",
      }).map((e) => e.id),
    ).toEqual(["2"]);
    expect(
      filterEntries(entries, {
        ...DEFAULT_ENTRY_FILTERS,
        query: "commission",
      }).map((e) => e.id),
    ).toEqual(["3"]);
  });

  it("calcula totais em string com centavos exatos", () => {
    expect(
      entryTotals([
        entry({ amount: "100.00" }),
        entry({
          type: "EXPENSE",
          category: "RENT",
          amount: "30.50",
        }),
      ]),
    ).toEqual({ income: "100.00", expense: "30.50", net: "69.50" });
    expect(
      entryTotals([
        entry({ amount: "100.00" }),
        entry({
          type: "EXPENSE",
          category: "RENT",
          amount: "120.50",
        }),
      ]),
    ).toEqual({ income: "100.00", expense: "120.50", net: "-20.50" });
    expect(entryTotals([])).toEqual({
      income: "0.00",
      expense: "0.00",
      net: "0.00",
    });
  });

  it("seleciona apenas lançamentos de comissão", () => {
    expect(commissionEntries(entries).map((e) => e.id)).toEqual(["3"]);
  });
});

describe("finance core helpers — validação de lançamentos", () => {
  it("normaliza valor e descrição e produz payload do backend", () => {
    expect(validateEntryDraft(baseEntryDraft)).toEqual({
      ok: true,
      payload: {
        account_id: "acc-1",
        category: "SERVICE",
        description: "Corte feminino",
        amount: "100.50",
        competence_date: "2026-03-10",
        cash_date: "2026-03-11",
        status: "PAID",
      },
    });
  });

  it("rejeita conta ausente, valor inválido, descrição curta e categoria incompatível", () => {
    expect(validateEntryDraft({ ...baseEntryDraft, accountId: null })).toEqual(
      { ok: false, code: "account" },
    );
    expect(validateEntryDraft({ ...baseEntryDraft, amount: "0" })).toEqual({
      ok: false,
      code: "amount",
    });
    expect(validateEntryDraft({ ...baseEntryDraft, amount: "-10" })).toEqual({
      ok: false,
      code: "amount",
    });
    expect(
      validateEntryDraft({ ...baseEntryDraft, description: " x " }),
    ).toEqual({ ok: false, code: "description" });
    expect(
      validateEntryDraft({ ...baseEntryDraft, category: "RENT" }),
    ).toEqual({ ok: false, code: "category" });
  });

  it("valida competência e data de pagamento em ISO", () => {
    expect(
      validateEntryDraft({
        ...baseEntryDraft,
        competenceDate: "2026-02-30",
      }),
    ).toEqual({ ok: false, code: "competenceDate" });
    expect(
      validateEntryDraft({
        ...baseEntryDraft,
        competenceDate: "2024-02-29",
      }).ok,
    ).toBe(true);
    expect(
      validateEntryDraft({
        ...baseEntryDraft,
        status: "PAID",
        cashDate: "2026-13-01",
      }),
    ).toEqual({ ok: false, code: "cashDate" });
    const pending = validateEntryDraft({
      ...baseEntryDraft,
      status: "PENDING",
      cashDate: "inválida",
    });
    expect(pending).toEqual({
      ok: true,
      payload: {
        account_id: "acc-1",
        category: "SERVICE",
        description: "Corte feminino",
        amount: "100.50",
        competence_date: "2026-03-10",
        cash_date: null,
        status: "PENDING",
      },
    });
  });
});

describe("finance core helpers — contas e DRE", () => {
  it("valida nome e saldo inicial de conta/caixa", () => {
    expect(validateAccountName("  Caixa principal  ")).toBe("Caixa principal");
    expect(validateAccountName("x")).toBeNull();
    expect(validateAccountName("a".repeat(256))).toBeNull();
    expect(
      validateAccountDraft({
        name: "Caixa",
        type: "CASH",
        initialBalance: "10,50",
      }),
    ).toEqual({
      ok: true,
      payload: { name: "Caixa", type: "CASH", initial_balance: "10.50" },
    });
    expect(
      validateAccountDraft({
        name: "Banco",
        type: "BANK",
        initialBalance: "0",
      }),
    ).toEqual({
      ok: true,
      payload: { name: "Banco", type: "BANK", initial_balance: "0.00" },
    });
    expect(
      validateAccountDraft({
        name: "x",
        type: "CASH",
        initialBalance: "0",
      }),
    ).toEqual({ ok: false, code: "name" });
    expect(
      validateAccountDraft({
        name: "Caixa",
        type: "CASH",
        initialBalance: "-1",
      }),
    ).toEqual({ ok: false, code: "initialBalance" });
  });

  it("mescla contas com saldos e gera opções sem saldo", () => {
    const accounts: FinancialAccount[] = [
      {
        id: "a1",
        name: "Caixa",
        type: "CASH",
        initial_balance: "100.00",
        is_active: true,
      },
      {
        id: "a2",
        name: "Banco",
        type: "BANK",
        initial_balance: "0.00",
        is_active: false,
      },
    ];
    const balances: AccountBalance[] = [
      {
        account_id: "a1",
        name: "Caixa",
        type: "CASH",
        initial_balance: "100.00",
        balance: "150.00",
      },
    ];
    expect(mergeAccountBalances(accounts, balances)).toEqual([
      { ...accounts[0], balance: "150.00" },
      { ...accounts[1], balance: "0.00" },
    ]);
    expect(accountOptionsFromAccounts(accounts)).toEqual([
      { id: "a1", name: "Caixa", type: "CASH", is_active: true },
      { id: "a2", name: "Banco", type: "BANK", is_active: false },
    ]);
  });

  it("monta linhas do DRE e inclui dízimo/oferta só quando habilitado", () => {
    const baseRows = buildDreRows(baseDre);
    expect(baseRows.map((row) => row.key)).toEqual([
      "grossRevenue",
      "deductions",
      "costs",
      "operatingExpenses",
      "netProfit",
      "commissionsAccrued",
    ]);
    expect(baseRows.find((row) => row.key === "deductions")).toMatchObject({
      value: "50.00",
      negative: true,
      highlight: false,
    });
    expect(baseRows.find((row) => row.key === "netProfit")).toMatchObject({
      value: "650.00",
      negative: false,
      highlight: true,
    });

    const withTithe = buildDreRows({
      ...baseDre,
      tithe_enabled: true,
      tithe_amount: "65.00",
      offering_amount: "20.00",
      after_tithe_and_offering: "565.00",
    });
    expect(withTithe.map((row) => row.key)).toEqual([
      "grossRevenue",
      "deductions",
      "costs",
      "operatingExpenses",
      "netProfit",
      "commissionsAccrued",
      "tithe",
      "offering",
      "afterTithe",
    ]);
    expect(withTithe.find((row) => row.key === "afterTithe")).toMatchObject({
      value: "565.00",
      negative: false,
    });
  });

  it("traduz textos locais e mantém fallback do i18n global", () => {
    expect(financeTranslate("pt-BR", "finance.section.entries")).toBe(
      "Lançamentos",
    );
    expect(financeTranslate("en-US", "finance.section.entries")).toBe(
      "Entries",
    );
    expect(financeTranslate("es-ES", "finance.section.entries")).toBe(
      "Registros",
    );
    expect(financeTranslate("en-US", "finance.title")).toBe(
      "Finance and cash",
    );
  });
});
