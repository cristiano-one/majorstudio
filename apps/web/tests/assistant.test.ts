import { beforeEach, describe, expect, it } from "vitest";

import {
  ASSISTANT_CONVERSATION_STORAGE_KEY,
  assistantAgentSettingsHint,
  assistantIsManager,
  assistantQuickPrompts,
  isAssistantProviderNotConfiguredError,
  isAssistantStaleConversationError,
  loadAssistantConversationId,
  saveAssistantConversationId,
  type AssistantUser,
} from "../lib/assistant";
import { translate } from "../lib/i18n";

function memoryStorage() {
  const data = new Map<string, string>();
  return {
    data,
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => {
      data.set(key, value);
    },
    removeItem: (key: string) => {
      data.delete(key);
    },
  };
}

function promptIds(me: AssistantUser | null | undefined): string[] {
  return assistantQuickPrompts(me).map((prompt) => prompt.id);
}

describe("assistente MAJOR IA — sugestões por papel e capabilities", () => {
  it("identifica gestores (OWNER/ADMIN) e trata ausência de usuário", () => {
    expect(assistantIsManager({ role: "OWNER" })).toBe(true);
    expect(assistantIsManager({ role: "ADMIN" })).toBe(true);
    expect(assistantIsManager({ role: "COLLABORATOR" })).toBe(false);
    expect(assistantIsManager(null)).toBe(false);
    expect(assistantIsManager(undefined)).toBe(false);
  });

  it("mostra todas as sugestões para OWNER/ADMIN com caixa habilitado", () => {
    expect(
      promptIds({ role: "OWNER", business_profile: "GENERAL" }),
    ).toEqual([
      "agendaToday",
      "newClient",
      "book",
      "closeComanda",
      "expense",
      "cash",
    ]);
    expect(
      promptIds({ role: "ADMIN", business_profile: "GENERAL" }),
    ).toEqual([
      "agendaToday",
      "newClient",
      "book",
      "closeComanda",
      "expense",
      "cash",
    ]);
  });

  it("mostra sugestões somente de operações permitidas a COLLABORATOR", () => {
    expect(
      promptIds({ role: "COLLABORATOR", business_profile: "GENERAL" }),
    ).toEqual(["agendaToday", "findClient", "book", "myCommission"]);

    // Mesmo com a capability ligada, continua sem ações de gestão.
    expect(
      promptIds({
        role: "COLLABORATOR",
        business_profile: "GENERAL",
        capabilities: { cash_register: true },
      }),
    ).toEqual(["agendaToday", "findClient", "book", "myCommission"]);
    const texts = assistantQuickPrompts({
      role: "COLLABORATOR",
      business_profile: "GENERAL",
    }).map((prompt) => translate("pt-BR", prompt.textKey));
    expect(texts).not.toContain("Como cadastrar um cliente?");
    expect(texts).not.toContain("Como fechar uma comanda?");
  });

  it("oculta o caixa quando a capability cash_register está desabilitada", () => {
    const manager: AssistantUser = {
      role: "OWNER",
      business_profile: "GENERAL",
      capabilities: { cash_register: false },
    };
    expect(promptIds(manager)).toEqual([
      "agendaToday",
      "newClient",
      "book",
      "closeComanda",
      "expense",
    ]);
  });

  it("traduz todas as sugestões nos três idiomas", () => {
    const prompts = assistantQuickPrompts({
      role: "OWNER",
      business_profile: "GENERAL",
    });
    const locales = ["pt-BR", "en-US", "es-ES"] as const;
    for (const prompt of prompts) {
      for (const locale of locales) {
        const text = translate(locale, prompt.textKey);
        expect(text, `${locale}:${prompt.textKey}`).not.toBe(prompt.textKey);
        expect(text.trim().length, `${locale}:${prompt.textKey}`).toBeGreaterThan(
          0,
        );
      }
    }
    expect(translate("pt-BR", "assistant.suggestion.agendaToday")).toBe(
      "Qual a agenda de hoje?",
    );
    expect(translate("pt-BR", "assistant.suggestion.cash")).toBe(
      "Como funciona o caixa?",
    );
  });
});

describe("assistente MAJOR IA — conversa na sessão", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("persiste o conversation_id em chave própria e remove ao limpar", () => {
    window.sessionStorage.setItem("major-command-conversation", "central-id");
    saveAssistantConversationId("widget-id");

    expect(
      window.sessionStorage.getItem(ASSISTANT_CONVERSATION_STORAGE_KEY),
    ).toBe("widget-id");
    expect(loadAssistantConversationId()).toBe("widget-id");
    expect(
      window.sessionStorage.getItem("major-command-conversation"),
    ).toBe("central-id");

    saveAssistantConversationId(null);
    expect(
      window.sessionStorage.getItem(ASSISTANT_CONVERSATION_STORAGE_KEY),
    ).toBeNull();
    expect(loadAssistantConversationId()).toBeNull();
    expect(
      window.sessionStorage.getItem("major-command-conversation"),
    ).toBe("central-id");
  });

  it("ignora valores vazios e sobrevive a falhas de armazenamento", () => {
    const storage = memoryStorage();
    saveAssistantConversationId("  ", storage);
    expect(loadAssistantConversationId(storage)).toBeNull();
    storage.data.set(ASSISTANT_CONVERSATION_STORAGE_KEY, "   ");
    expect(loadAssistantConversationId(storage)).toBeNull();
    storage.data.set(ASSISTANT_CONVERSATION_STORAGE_KEY, "  abc  ");
    expect(loadAssistantConversationId(storage)).toBe("abc");

    const broken = {
      getItem: () => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
      removeItem: () => {
        throw new Error("blocked");
      },
    };
    expect(loadAssistantConversationId(broken)).toBeNull();
    expect(() => saveAssistantConversationId("abc", broken)).not.toThrow();
    expect(() => saveAssistantConversationId(null, null)).not.toThrow();
  });
});

describe("assistente MAJOR IA — tratamento de erros da API", () => {
  it("repete o comando sem conversation_id apenas em 422 com id salvo", () => {
    expect(isAssistantStaleConversationError({ status: 422 }, "old-id")).toBe(
      true,
    );
    expect(isAssistantStaleConversationError({ status: 422 }, null)).toBe(
      false,
    );
    expect(isAssistantStaleConversationError({ status: 422 }, "")).toBe(false);
    expect(isAssistantStaleConversationError({ status: 409 }, "old-id")).toBe(
      false,
    );
    expect(isAssistantStaleConversationError(null, "old-id")).toBe(false);
  });

  it("orienta configuração do agente em 409 somente para OWNER/ADMIN", () => {
    expect(isAssistantProviderNotConfiguredError({ status: 409 })).toBe(true);
    expect(isAssistantProviderNotConfiguredError({ status: 422 })).toBe(false);
    expect(isAssistantProviderNotConfiguredError(null)).toBe(false);

    const providerError = { status: 409 };
    expect(assistantAgentSettingsHint(providerError, { role: "OWNER" })).toBe(
      true,
    );
    expect(assistantAgentSettingsHint(providerError, { role: "ADMIN" })).toBe(
      false,
    );
    expect(
      assistantAgentSettingsHint(providerError, { role: "COLLABORATOR" }),
    ).toBe(false);
    expect(assistantAgentSettingsHint({ status: 500 }, { role: "OWNER" })).toBe(
      false,
    );
    expect(assistantAgentSettingsHint(providerError, null)).toBe(false);
  });
});
