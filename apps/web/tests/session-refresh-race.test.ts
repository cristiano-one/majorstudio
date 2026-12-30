import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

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

function makeToken(payload: Record<string, unknown>): string {
  const encode = (value: Record<string, unknown>) =>
    window.btoa(JSON.stringify(value));

  return `${encode({ alg: "none" })}.${encode(payload)}.signature`;
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("refresh em voo versus logout", () => {
  beforeEach(() => {
    storage.clear();
    vi.resetModules();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("não re-persiste tokens e revoga o par rotacionado após logout", async () => {
    const tokens = await import("../lib/tokens");
    const api = await import("../lib/api");
    const now = Math.floor(Date.now() / 1000);
    tokens.saveTokens({
      access_token: makeToken({ exp: now - 60 }),
      refresh_token: "refresh-1",
      token_type: "bearer",
      expires_in: 0,
    });

    let resolveRefresh!: (response: Response) => void;
    const refreshResponse = new Promise<Response>((resolve) => {
      resolveRefresh = resolve;
    });
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchMock = vi.fn(
      (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
        const url = String(input);
        calls.push({ url, init });
        if (url === "/api/v1/auth/refresh") return refreshResponse;
        if (url === "/api/v1/auth/logout") {
          return Promise.resolve(new Response(null, { status: 204 }));
        }
        return Promise.resolve(jsonResponse({ detail: "não autorizado" }, 401));
      },
    );
    vi.stubGlobal("fetch", fetchMock);

    const pending = api.getMe().catch((error: unknown) => error);
    await vi.waitFor(() => {
      expect(calls.some((call) => call.url === "/api/v1/auth/refresh")).toBe(
        true,
      );
    });

    await api.logout();
    expect(tokens.getAccessToken()).toBeNull();
    expect(tokens.getRefreshToken()).toBeNull();

    resolveRefresh(
      jsonResponse({
        access_token: makeToken({ exp: now + 3600 }),
        refresh_token: "refresh-2",
        token_type: "bearer",
        expires_in: 900,
      }),
    );

    const error = await pending;
    expect(error).toBeInstanceOf(api.ApiError);
    expect(tokens.getAccessToken()).toBeNull();
    expect(tokens.getRefreshToken()).toBeNull();

    const logoutBodies = calls
      .filter((call) => call.url === "/api/v1/auth/logout")
      .map((call) => String(call.init?.body ?? ""));
    expect(logoutBodies.some((body) => body.includes("refresh-2"))).toBe(true);
  });
});
