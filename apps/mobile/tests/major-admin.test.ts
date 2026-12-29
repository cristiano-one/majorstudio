import { describe, expect, it } from "vitest";

import type { Me } from "../src/api";
import {
  birthdayCreditsYear,
  canAccessMajorAdmin,
  formatDateOnly,
  isMajorAdminForbidden,
  mergeBirthdayCredits,
  majorAdminErrorMessage,
  majorIntentLabel,
  majorStatusLabel,
  validateWhatsAppSimulation,
} from "../src/modules/major/helpers";
import {
  MAJOR_ADMIN_MESSAGES,
  translateMajorAdmin,
  type MajorAdminMessageKey,
} from "../src/modules/major/i18n";
import type { BirthdayCredit } from "../src/modules/major/types";

function user(overrides: Partial<Me>): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "COLLABORATOR",
    business_profile: "AESTHETICS",
    can_manage_ai_inbox: false,
    ...overrides,
  };
}

function credit(id: string, clientName = "Ana"): BirthdayCredit {
  return {
    id,
    client_id: `client-${id}`,
    client_name: clientName,
    amount: "25.00",
    used_amount: "0.00",
    reason: "BIRTHDAY",
    reference: "2026",
    expires_at: "2027-01-26",
  };
}

describe("acesso administrativo da MAJOR IA", () => {
  it("libera apenas OWNER e ADMIN", () => {
    expect(canAccessMajorAdmin(user({ role: "OWNER" }))).toBe(true);
    expect(canAccessMajorAdmin(user({ role: "ADMIN" }))).toBe(true);
    expect(canAccessMajorAdmin(user({ role: "COLLABORATOR" }))).toBe(false);
    expect(canAccessMajorAdmin(null)).toBe(false);
    expect(canAccessMajorAdmin(undefined)).toBe(false);
  });
});

describe("traduções locais do painel MAJOR IA", () => {
  it("mantém todas as chaves pt-BR em inglês e espanhol", () => {
    const baseKeys = Object.keys(
      MAJOR_ADMIN_MESSAGES["pt-BR"],
    ) as MajorAdminMessageKey[];
    for (const locale of ["en-US", "es-ES"] as const) {
      expect(
        baseKeys.filter(
          (key) => !MAJOR_ADMIN_MESSAGES[locale][key]?.trim(),
        ),
      ).toEqual([]);
      expect(Object.keys(MAJOR_ADMIN_MESSAGES[locale]).sort()).toEqual(
        [...baseKeys].sort(),
      );
    }
  });

  it("traduz rótulos, mensagens e interpolações nos três idiomas", () => {
    expect(translateMajorAdmin("pt-BR", "majorAdmin.title")).toBe(
      "Gestão da MAJOR IA",
    );
    expect(translateMajorAdmin("en-US", "majorAdmin.title")).toBe(
      "MAJOR AI Management",
    );
    expect(translateMajorAdmin("es-ES", "majorAdmin.title")).toBe(
      "Gestión de MAJOR IA",
    );
    expect(
      translateMajorAdmin("pt-BR", "majorAdmin.credits.created", {
        count: 2,
        amount: "R$ 50,00",
      }),
    ).toBe("2 crédito(s) gerado(s) · R$ 50,00");
    expect(
      translateMajorAdmin("en-US", "majorAdmin.summary.messagesNote", {
        count: 3,
      }),
    ).toBe("3 appointment(s) today");
    expect(
      translateMajorAdmin("es-ES", "majorAdmin.credits.validUntil", {
        date: "27/12/2026",
        used: "R$ 0,00",
      }),
    ).toBe("Válido hasta 27/12/2026 · usado R$ 0,00");
    expect(
      translateMajorAdmin("en-US", "majorAdmin.credits.validUntil", {
        date: "12/27/2026",
        unknown: "ignorado",
      }),
    ).toBe("Valid until 12/27/2026 · used {used}");
  });

  it("traduz intenções e status da simulação", () => {
    expect(majorIntentLabel("booking", "pt-BR")).toBe("Agendamento");
    expect(majorIntentLabel("booking", "en-US")).toBe("Booking");
    expect(majorIntentLabel("my_appointments", "es-ES")).toBe("Mis citas");
    expect(majorIntentLabel("custom_intent", "pt-BR")).toBe("custom_intent");
    expect(majorIntentLabel("  ", "en-US")).toBe("Question");
    expect(majorIntentLabel("", "es-ES")).toBe("Duda");

    expect(majorStatusLabel("OPEN", "pt-BR")).toBe("MAJOR IA");
    expect(majorStatusLabel("HUMAN", "en-US")).toBe("Human service");
    expect(majorStatusLabel("CLOSED", "es-ES")).toBe("Cerrada");
  });
});

describe("validação do simulador de WhatsApp", () => {
  it("normaliza telefone e mensagem válidos", () => {
    expect(
      validateWhatsAppSimulation({
        phone: "  11999999999  ",
        text: "  Olá, quero agendar  ",
      }),
    ).toEqual({
      valid: true,
      phone: "11999999999",
      text: "Olá, quero agendar",
    });
    expect(
      validateWhatsAppSimulation({
        phone: "(11) 99999-9999",
        text: "Oi",
      }),
    ).toEqual({
      valid: true,
      phone: "(11) 99999-9999",
      text: "Oi",
    });
    expect(
      validateWhatsAppSimulation({
        phone: "1234567890",
        text: "Oi",
      }).valid,
    ).toBe(true);
    expect(
      validateWhatsAppSimulation({
        phone: "1".repeat(20),
        text: "Oi",
      }).valid,
    ).toBe(true);
  });

  it("rejeita telefone ausente ou fora do contrato da API", () => {
    expect(
      validateWhatsAppSimulation({ phone: "   ", text: "Oi" }),
    ).toEqual({
      valid: false,
      field: "phone",
      messageKey: "majorAdmin.validation.phoneRequired",
    });
    expect(
      validateWhatsAppSimulation({ phone: "123456789", text: "Oi" }),
    ).toEqual({
      valid: false,
      field: "phone",
      messageKey: "majorAdmin.validation.phoneLength",
    });
    expect(
      validateWhatsAppSimulation({
        phone: "1".repeat(21),
        text: "Oi",
      }),
    ).toEqual({
      valid: false,
      field: "phone",
      messageKey: "majorAdmin.validation.phoneLength",
    });
  });

  it("rejeita mensagem ausente ou acima de 2000 caracteres", () => {
    expect(
      validateWhatsAppSimulation({
        phone: "11999999999",
        text: "   ",
      }),
    ).toEqual({
      valid: false,
      field: "message",
      messageKey: "majorAdmin.validation.messageRequired",
    });
    expect(
      validateWhatsAppSimulation({
        phone: "11999999999",
        text: "a".repeat(2001),
      }),
    ).toEqual({
      valid: false,
      field: "message",
      messageKey: "majorAdmin.validation.messageTooLong",
    });
    expect(
      validateWhatsAppSimulation({
        phone: "11999999999",
        text: "a".repeat(2000),
      }).valid,
    ).toBe(true);
  });
});

describe("helpers de créditos de aniversário", () => {
  it("extrai o ano da data da clínica", () => {
    expect(birthdayCreditsYear("2026-12-27")).toBe("2026");
    expect(birthdayCreditsYear(" 2030-01-02 ")).toBe("2030");
  });

  it("formata data sem deslocamento de fuso", () => {
    expect(formatDateOnly("2027-01-01", "pt-BR")).toBe("01/01/2027");
    expect(formatDateOnly("2027-01-11", "pt-BR")).toBe("11/01/2027");
    expect(formatDateOnly("2027-01-11", "en-US")).toBe("01/11/2027");
    expect(formatDateOnly("2027-01-11", "es-ES")).toBe("11/01/2027");
    expect(formatDateOnly("data-invalida", "pt-BR")).toBe("data-invalida");
  });

  it("mescla créditos gerados sem duplicar ids", () => {
    const existing = [credit("1", "Ana"), credit("2", "Bia")];
    const incoming = [credit("3", "Caio"), credit("1", "Ana atualizada")];
    expect(mergeBirthdayCredits(incoming, existing)).toEqual([
      incoming[0],
      incoming[1],
      existing[1],
    ]);
  });
});

describe("mensagens de erro amigáveis", () => {
  it("trata 403 com mensagem de acesso restrito", () => {
    const forbidden = { status: 403, message: "Forbidden" };
    expect(isMajorAdminForbidden(forbidden)).toBe(true);
    expect(
      majorAdminErrorMessage(forbidden, "pt-BR", "majorAdmin.loadError"),
    ).toBe(
      "Somente dono/gestor ou administrador pode gerenciar a MAJOR IA.",
    );
    expect(
      majorAdminErrorMessage(forbidden, "en-US", "majorAdmin.loadError"),
    ).toBe(
      "Only the owner/manager or an administrator can manage MAJOR AI.",
    );
  });

  it("preserva mensagem da API e usa fallback traduzido", () => {
    const failure = { status: 500, message: "Falha interna" };
    expect(isMajorAdminForbidden(failure)).toBe(false);
    expect(
      majorAdminErrorMessage(failure, "pt-BR", "majorAdmin.simulator.error"),
    ).toBe("Falha interna");
    expect(
      majorAdminErrorMessage(null, "es-ES", "majorAdmin.simulator.error"),
    ).toBe("No se pudo simular el mensaje.");
    expect(
      majorAdminErrorMessage(
        { status: 400 },
        "en-US",
        "majorAdmin.credits.error",
      ),
    ).toBe("Could not generate birthday credits.");
  });
});
