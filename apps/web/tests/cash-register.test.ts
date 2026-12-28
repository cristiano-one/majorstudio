import { describe, expect, it } from "vitest";

import {
  differenceKind,
  filterCashAccounts,
  parseNonNegativeMoneyInput,
  signedDifference,
} from "../lib/cash-register";
import { formatPrice } from "../lib/public";

describe("cash register helpers", () => {
  it("seleciona apenas caixas físicos ativos", () => {
    expect(
      filterCashAccounts([
        { id: "1", name: "Caixa", type: "CASH", is_active: true },
        { id: "2", name: "Caixa inativo", type: "CASH", is_active: false },
        { id: "3", name: "Banco", type: "BANK", is_active: true },
      ]).map((account) => account.id),
    ).toEqual(["1"]);
  });

  it("classifica sobra, quebra e ausência de diferença", () => {
    expect(differenceKind(null)).toBe("none");
    expect(differenceKind("0.00")).toBe("zero");
    expect(differenceKind("10.00")).toBe("positive");
    expect(differenceKind("-10.25")).toBe("negative");
  });

  it("valida valores monetários não negativos", () => {
    expect(parseNonNegativeMoneyInput("100,50")).toBe("100.50");
    expect(parseNonNegativeMoneyInput("0")).toBe("0");
    expect(parseNonNegativeMoneyInput("R$ 1.234,56")).toBe("1234.56");
    expect(parseNonNegativeMoneyInput("")).toBeNull();
    expect(parseNonNegativeMoneyInput("-10,00")).toBeNull();
    expect(parseNonNegativeMoneyInput("10,999")).toBeNull();
  });

  it("formata a diferença com sinal e moeda", () => {
    expect(
      signedDifference(
        { difference_amount: "10.00" },
        (value) => formatPrice(value) ?? "",
      ),
    ).toBe("+ R$ 10,00");
    expect(
      signedDifference(
        { difference_amount: "-10.25" },
        (value) => formatPrice(value) ?? "",
      ),
    ).toBe("− R$ 10,25");
    expect(
      signedDifference(
        { difference_amount: "0.00" },
        (value) => formatPrice(value) ?? "",
      ),
    ).toBe("R$ 0,00");
    expect(
      signedDifference(
        { difference_amount: null },
        (value) => formatPrice(value) ?? "",
      ),
    ).toBe("");
  });
});
