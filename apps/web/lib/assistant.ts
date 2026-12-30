import type { ProfileCapability } from "./api";
import { hasCapability, type BusinessProfile } from "./profiles";

export const ASSISTANT_CONVERSATION_STORAGE_KEY =
  "major-assistant-conversation";

export type AssistantUser = {
  role?: string | null;
  business_profile?: BusinessProfile | null;
  capabilities?: Record<string, boolean> | null;
};

export type AssistantQuickPrompt = {
  id:
    | "agendaToday"
    | "newClient"
    | "findClient"
    | "book"
    | "myCommission"
    | "closeComanda"
    | "expense"
    | "cash";
  textKey: string;
};

type QuickPromptDefinition = AssistantQuickPrompt & {
  managerOnly?: boolean;
  collaboratorOnly?: boolean;
  capability?: ProfileCapability;
};

const QUICK_PROMPTS: QuickPromptDefinition[] = [
  {
    id: "agendaToday",
    textKey: "assistant.suggestion.agendaToday",
  },
  {
    id: "findClient",
    textKey: "assistant.suggestion.findClient",
    collaboratorOnly: true,
  },
  {
    id: "newClient",
    textKey: "assistant.suggestion.newClient",
    managerOnly: true,
  },
  {
    id: "book",
    textKey: "assistant.suggestion.book",
  },
  {
    id: "myCommission",
    textKey: "assistant.suggestion.myCommission",
    collaboratorOnly: true,
  },
  {
    id: "closeComanda",
    textKey: "assistant.suggestion.closeComanda",
    managerOnly: true,
  },
  {
    id: "expense",
    textKey: "assistant.suggestion.expense",
    managerOnly: true,
  },
  {
    id: "cash",
    textKey: "assistant.suggestion.cash",
    managerOnly: true,
    capability: "cash_register",
  },
];

/** OWNER e ADMIN têm acesso à central completa e às operações de gestão. */
export function assistantIsManager(
  me: AssistantUser | null | undefined,
): boolean {
  return me?.role === "OWNER" || me?.role === "ADMIN";
}

/**
 * Sugestões do estado vazio. Operações restritas são ocultadas para
 * COLLABORATOR e módulos desabilitados por capability são respeitados.
 */
export function assistantQuickPrompts(
  me: AssistantUser | null | undefined,
): AssistantQuickPrompt[] {
  return QUICK_PROMPTS.filter((prompt) => {
    if (prompt.managerOnly && !assistantIsManager(me)) return false;
    if (prompt.collaboratorOnly && assistantIsManager(me)) return false;
    if (prompt.capability && !hasCapability(me, prompt.capability)) {
      return false;
    }
    return true;
  }).map(({ id, textKey }) => ({ id, textKey }));
}

type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">;

function defaultStorage(): StorageLike | null {
  if (typeof window === "undefined") return null;
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function loadAssistantConversationId(
  storage: StorageLike | null = defaultStorage(),
): string | null {
  if (!storage) return null;
  try {
    const value = storage.getItem(ASSISTANT_CONVERSATION_STORAGE_KEY);
    const trimmed = value?.trim();
    return trimmed ? trimmed : null;
  } catch {
    return null;
  }
}

export function saveAssistantConversationId(
  conversationId: string | null | undefined,
  storage: StorageLike | null = defaultStorage(),
): void {
  if (!storage) return;
  try {
    const trimmed = conversationId?.trim();
    if (trimmed) {
      storage.setItem(ASSISTANT_CONVERSATION_STORAGE_KEY, trimmed);
    } else {
      storage.removeItem(ASSISTANT_CONVERSATION_STORAGE_KEY);
    }
  } catch {
    // Sem sessionStorage, a conversa continua apenas em memória.
  }
}

export function isAssistantStaleConversationError(
  error: unknown,
  conversationId: string | null | undefined,
): boolean {
  if (!conversationId) return false;
  return (
    typeof error === "object" &&
    error !== null &&
    "status" in error &&
    (error as { status?: unknown }).status === 422
  );
}

export function isAssistantProviderNotConfiguredError(
  error: unknown,
): boolean {
  return (
    typeof error === "object" &&
    error !== null &&
    "status" in error &&
    (error as { status?: unknown }).status === 409
  );
}

export function assistantAgentSettingsHint(
  error: unknown,
  me: AssistantUser | null | undefined,
): boolean {
  return me?.role === "OWNER" && isAssistantProviderNotConfiguredError(error);
}
