import { afterEach, describe, expect, it, vi } from "vitest";

import type { Me } from "../src/api";
import { darkColors } from "../src/theme";
import {
  confirmAdminPayment,
  getAdminPayments,
} from "../src/modules/payments/api";
import {
  canAccessPayments,
  paymentConfirmMessage,
  paymentFilterStatus,
  paymentMomentIso,
  paymentOriginLabel,
  paymentStatusLabel,
  paymentStatusTone,
} from "../src/modules/payments/helpers";
import { paymentsText } from "../src/modules/payments/i18n";

const mocks = vi.hoisted(() => ({
  getAccessToken: vi.fn(async () => "access-token"),
}));

vi.mock("expo-file-system", () => ({
  File: class MockFile {
    type = "audio/m4a";
    bytes() {
      return Promise.resolve(new Uint8Array());
    }
  },
}));
vi.mock("react-native", () => ({
  Platform: { OS: "android" },
}));
vi.mock("../src/auth", () => ({
  clearTokens: vi.fn(async () => undefined),
  getAccessToken: mocks.getAccessToken,
  getRefreshToken: vi.fn(async () => null),
  saveTokens: vi.fn(async () => undefined),
}));

function makeMe(overrides: Partial<Me> = {}): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "OWNER",
    business_profile: "SALON",
    can_manage_ai_inbox: true,
    ...overrides,
  };
}

describe("gating e helpers de pagamentos Pix", () => {
  it("restringe o painel a gestores", () => {
    expect(canAccessPayments(makeMe())).toBe(true);
    expect(canAccessPayments(makeMe({ role: "ADMIN" }))).toBe(true);
    expect(canAccessPayments(makeMe({ role: "COLLABORATOR" }))).toBe(false);
    expect(canAccessPayments(null)).toBe(false);
  });

  it("mapeia filtro para status da API", () => {
    expect(paymentFilterStatus("PENDING")).toBe("PENDING");
    expect(paymentFilterStatus("ALL")).toBeUndefined();
  });

  it("traduz status, origem e mensagem de confirmação", () => {
    expect(paymentStatusLabel("PENDING")).toBe("Pendente");
    expect(paymentStatusLabel("PAID", "en-US")).toBe("Paid");
    expect(paymentStatusLabel("EXPIRED", "es-ES")).toBe("Expirado");
    expect(paymentStatusLabel("CANCELLED")).toBe("Cancelado");
    expect(paymentStatusLabel("UNKNOWN")).toBe("UNKNOWN");

    expect(paymentOriginLabel({ appointment_id: "a1", subscription_id: null })).toBe(
      "Sinal de agendamento",
    );
    expect(
      paymentOriginLabel(
        { appointment_id: null, subscription_id: "s1" },
        "en-US",
      ),
    ).toBe("Subscription");
    expect(
      paymentOriginLabel({ appointment_id: null, subscription_id: null }, "es-ES"),
    ).toBe("Cobro");

    expect(
      paymentConfirmMessage({ amount: "50.00", client_name: "Maria" }),
    ).toBe("Confirmar manualmente o Pix de R$ 50,00 de Maria?");
    expect(
      paymentConfirmMessage(
        { amount: "50.00", client_name: "Maria" },
        "en-US",
      ),
    ).toBe("Manually confirm the Pix of R$ 50,00 from Maria?");
    expect(paymentsText("es-ES", "title", "Señales Pix")).toBe("Señales Pix");
  });

  it("escolhe o momento de expiração/pagamento e tons de status", () => {
    expect(
      paymentMomentIso({
        paid_at: "2027-01-11T13:00:00Z",
        expires_at: "2027-01-11T14:00:00Z",
      }),
    ).toBe("2027-01-11T13:00:00Z");
    expect(
      paymentMomentIso({
        paid_at: null,
        expires_at: "2027-01-11T14:00:00Z",
      }),
    ).toBe("2027-01-11T14:00:00Z");

    expect(paymentStatusTone("PAID", darkColors)).toEqual({
      background: darkColors.successSoft,
      color: darkColors.success,
    });
    expect(paymentStatusTone("PENDING", darkColors)).toEqual({
      background: darkColors.warningSoft,
      color: darkColors.warning,
    });
    expect(paymentStatusTone("EXPIRED", darkColors)).toEqual({
      background: darkColors.neutralSoft,
      color: darkColors.muted,
    });
  });
});

describe("client de API de pagamentos Pix", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    mocks.getAccessToken.mockClear();
  });

  it("usa a rota real /api/v1/payments com filtro de status", async () => {
    const data = [
      {
        id: "pay-1",
        client_name: "Maria",
        amount: "50.00",
        status: "PENDING",
      },
    ];
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => data,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getAdminPayments("PENDING")).resolves.toEqual(data);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/payments?status=PENDING");
    expect(url).not.toContain("/payments/admin");
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );

    fetchMock.mockClear();
    await getAdminPayments();
    const [allUrl] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(allUrl).toContain("/api/v1/payments");
    expect(allUrl).not.toContain("?");
  });

  it("confirma pagamento pendente via POST /confirm", async () => {
    const confirmed = {
      id: "pay-1",
      client_name: "Maria",
      amount: "50.00",
      status: "PAID",
      paid_at: "2027-01-11T13:00:00Z",
    };
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => confirmed,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(confirmAdminPayment("pay-1")).resolves.toEqual(confirmed);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain("/api/v1/payments/pay-1/confirm");
    expect(init.method).toBe("POST");
  });

  it("propaga 403 da API para a tela tratar acesso restrito", async () => {
    const fetchMock = vi.fn(async () => ({
      ok: false,
      status: 403,
      json: async () => ({ detail: "Acesso negado" }),
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getAdminPayments()).rejects.toMatchObject({
      status: 403,
      message: "Acesso negado",
    });
  });
});
