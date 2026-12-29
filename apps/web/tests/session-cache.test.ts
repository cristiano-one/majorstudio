import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  cached,
  clearSessionCache,
  invalidateCache,
} from "../lib/session-cache";
import { clearTokens, saveTokens } from "../lib/tokens";

const storage = new Map<string, string>();

Object.defineProperty(window, "localStorage", {
  configurable: true,
  value: {
    clear: () => storage.clear(),
    getItem: (key: string) => storage.get(key) ?? null,
    removeItem: (key: string) => {
      storage.delete(key);
    },
    setItem: (key: string, value: string) => {
      storage.set(key, value);
    },
  },
});

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

describe("session cache", () => {
  let now = 1_000_000;

  beforeEach(() => {
    storage.clear();
    clearSessionCache();
    now = 1_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    clearSessionCache();
  });

  it("reutiliza o valor em cache dentro do TTL", async () => {
    const loader = vi.fn().mockResolvedValue("valor");

    await expect(cached("key", 1_000, loader)).resolves.toBe("valor");
    now += 999;
    await expect(cached("key", 1_000, loader)).resolves.toBe("valor");

    expect(loader).toHaveBeenCalledTimes(1);
  });

  it("recarrega o valor depois que o TTL expira", async () => {
    const loader = vi
      .fn()
      .mockResolvedValueOnce("primeiro")
      .mockResolvedValueOnce("segundo");

    await expect(cached("key", 1_000, loader)).resolves.toBe("primeiro");
    now += 1_000;
    await expect(cached("key", 1_000, loader)).resolves.toBe("segundo");

    expect(loader).toHaveBeenCalledTimes(2);
  });

  it("deduplica requisições concorrentes da mesma chave", async () => {
    const pending = deferred<string>();
    const loader = vi.fn(() => pending.promise);

    const first = cached("key", 1_000, loader);
    const second = cached("key", 1_000, loader);

    expect(loader).toHaveBeenCalledTimes(1);

    pending.resolve("valor");
    await expect(first).resolves.toBe("valor");
    await expect(second).resolves.toBe("valor");
  });

  it("não armazena promessas rejeitadas no cache", async () => {
    const loader = vi
      .fn()
      .mockRejectedValueOnce(new Error("falhou"))
      .mockResolvedValueOnce("ok");

    await expect(cached("key", 1_000, loader)).rejects.toThrow("falhou");
    await expect(cached("key", 1_000, loader)).resolves.toBe("ok");

    expect(loader).toHaveBeenCalledTimes(2);
  });

  it("invalida apenas as chaves com o prefixo informado", async () => {
    const usersLoader = vi.fn().mockResolvedValue("users");
    const detailLoader = vi.fn().mockResolvedValue("detail");
    const servicesLoader = vi.fn().mockResolvedValue("services");

    await cached("users", 1_000, usersLoader);
    await cached("users:detail", 1_000, detailLoader);
    await cached("services", 1_000, servicesLoader);

    invalidateCache("users");

    await cached("users", 1_000, usersLoader);
    await cached("users:detail", 1_000, detailLoader);
    await cached("services", 1_000, servicesLoader);

    expect(usersLoader).toHaveBeenCalledTimes(2);
    expect(detailLoader).toHaveBeenCalledTimes(2);
    expect(servicesLoader).toHaveBeenCalledTimes(1);
  });

  it("limpa todo o cache com clearSessionCache", async () => {
    const loader = vi.fn().mockResolvedValue("valor");

    await cached("a", 1_000, loader);
    await cached("b", 1_000, loader);

    clearSessionCache();

    await cached("a", 1_000, loader);
    await cached("b", 1_000, loader);

    expect(loader).toHaveBeenCalledTimes(4);
  });

  it("impede que resposta em voo anterior à invalidação popule o cache", async () => {
    const oldRequest = deferred<string>();
    let calls = 0;
    const loader = vi.fn(() => {
      calls += 1;
      return calls === 1 ? oldRequest.promise : Promise.resolve("fresh");
    });

    const stale = cached("key", 10_000, loader);
    invalidateCache("key");
    const fresh = cached("key", 10_000, loader);

    await expect(fresh).resolves.toBe("fresh");
    expect(loader).toHaveBeenCalledTimes(2);

    oldRequest.resolve("stale");
    await expect(stale).resolves.toBe("stale");

    now += 100;
    await expect(cached("key", 10_000, loader)).resolves.toBe("fresh");
    expect(loader).toHaveBeenCalledTimes(2);
  });

  it("limpa o cache quando outra aba troca ou remove os tokens", async () => {
    const loader = vi.fn().mockResolvedValue("me");

    await cached("me", 60_000, loader);
    window.dispatchEvent(
      new StorageEvent("storage", { key: "major.access_token" }),
    );
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(2);

    window.dispatchEvent(
      new StorageEvent("storage", { key: "major.refresh_token" }),
    );
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(3);
  });

  it("ignora eventos storage de chaves não relacionadas à sessão", async () => {
    const loader = vi.fn().mockResolvedValue("me");

    await cached("me", 60_000, loader);
    window.dispatchEvent(
      new StorageEvent("storage", { key: "major.theme_mode" }),
    );
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(1);
  });

  it("limpa o cache ao salvar ou remover tokens", async () => {
    const loader = vi.fn().mockResolvedValue("me");

    await cached("me", 60_000, loader);
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(1);

    saveTokens({
      access_token: "access",
      refresh_token: "refresh",
      token_type: "bearer",
      expires_in: 900,
    });
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(2);

    clearTokens();
    await cached("me", 60_000, loader);
    expect(loader).toHaveBeenCalledTimes(3);
  });
});
