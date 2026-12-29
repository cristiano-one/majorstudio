import { describe, expect, it } from "vitest";

import {
  SAVED_BOOKINGS_LIMIT,
  clearSavedBookingTokens,
  readSavedBookingTokens,
  removeSavedBookingToken,
  saveBookingToken,
  savedBookingsStorageKey,
  type StorageLike,
} from "../lib/public-bookings";

function memoryStorage(): StorageLike & { values: Map<string, string> } {
  const values = new Map<string, string>();
  return {
    values,
    getItem: (key) => values.get(key) ?? null,
    setItem: (key, value) => {
      values.set(key, value);
    },
    removeItem: (key) => {
      values.delete(key);
    },
  };
}

describe("agendamentos lembrados no aparelho", () => {
  it("gera chave por slug normalizado", () => {
    expect(savedBookingsStorageKey(" Minha-Clinica ")).toBe(
      "major.public.bookings.minha-clinica",
    );
  });

  it("salva, deduplica e mantém o token mais recente primeiro", () => {
    const storage = memoryStorage();
    const tokens = ["token-aaaaaaaa", "token-bbbbbbbb", "token-cccccccc"];
    saveBookingToken(storage, "demo", tokens[0]);
    saveBookingToken(storage, "demo", tokens[1]);
    const afterDuplicate = saveBookingToken(storage, "demo", tokens[0]);
    expect(afterDuplicate).toEqual([tokens[0], tokens[1]]);
    expect(readSavedBookingTokens(storage, "demo")).toEqual([
      tokens[0],
      tokens[1],
    ]);
  });

  it("limita a quantidade de tokens e separa por clínica", () => {
    const storage = memoryStorage();
    for (let index = 0; index < SAVED_BOOKINGS_LIMIT + 3; index += 1) {
      saveBookingToken(storage, "demo", `token-${index}-abcdefgh`);
    }
    const demo = readSavedBookingTokens(storage, "demo");
    expect(demo).toHaveLength(SAVED_BOOKINGS_LIMIT);
    expect(demo[0]).toBe(
      `token-${SAVED_BOOKINGS_LIMIT + 2}-abcdefgh`,
    );
    saveBookingToken(storage, "outra", "token-outra-12345");
    expect(readSavedBookingTokens(storage, "outra")).toEqual([
      "token-outra-12345",
    ]);
  });

  it("ignora tokens inválidos e dados corrompidos", () => {
    const storage = memoryStorage();
    storage.setItem(savedBookingsStorageKey("demo"), "não-é-json");
    expect(readSavedBookingTokens(storage, "demo")).toEqual([]);

    storage.setItem(
      savedBookingsStorageKey("demo"),
      JSON.stringify(["ok-token-123", "curto", 42, "com espaço 123", null]),
    );
    expect(readSavedBookingTokens(storage, "demo")).toEqual([
      "ok-token-123",
    ]);
    expect(saveBookingToken(storage, "demo", "x")).toEqual([
      "ok-token-123",
    ]);
  });

  it("remove e limpa tokens sem quebrar quando storage falha", () => {
    const storage = memoryStorage();
    saveBookingToken(storage, "demo", "token-aaaaaaaa");
    saveBookingToken(storage, "demo", "token-bbbbbbbb");
    expect(removeSavedBookingToken(storage, "demo", "token-aaaaaaaa")).toEqual([
      "token-bbbbbbbb",
    ]);
    clearSavedBookingTokens(storage, "demo");
    expect(readSavedBookingTokens(storage, "demo")).toEqual([]);

    const broken: StorageLike = {
      getItem: () => {
        throw new Error("sem storage");
      },
      setItem: () => {
        throw new Error("sem storage");
      },
      removeItem: () => {
        throw new Error("sem storage");
      },
    };
    expect(readSavedBookingTokens(broken, "demo")).toEqual([]);
    expect(saveBookingToken(broken, "demo", "token-aaaaaaaa")).toEqual([]);
    expect(removeSavedBookingToken(broken, "demo", "token-aaaaaaaa")).toEqual([]);
  });
});
