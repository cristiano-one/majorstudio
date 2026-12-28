import { afterEach, describe, expect, it, vi } from "vitest";

import type { Me } from "../src/api";
import {
  canAccessWaitingRoom,
  formatWaitingDuration,
  sortWaitingItems,
  waitingMinutes,
} from "../src/modules/waiting/helpers";
import { getWaitingRoom } from "../src/modules/waiting/api";
import { waitingRoomText } from "../src/modules/waiting/i18n";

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
    business_profile: "MEDICAL_CLINIC",
    can_manage_ai_inbox: true,
    ...overrides,
  };
}

afterEach(() => {
  vi.unstubAllGlobals();
  mocks.getAccessToken.mockClear();
});

describe("sala de espera (TV)", () => {
  it("exige capability waiting_room e acesso ao atendimento", () => {
    expect(canAccessWaitingRoom(makeMe())).toBe(true);
    expect(
      canAccessWaitingRoom(
        makeMe({ role: "COLLABORATOR", can_manage_ai_inbox: true }),
      ),
    ).toBe(true);
    expect(
      canAccessWaitingRoom(
        makeMe({ role: "COLLABORATOR", can_manage_ai_inbox: false }),
      ),
    ).toBe(false);
    expect(canAccessWaitingRoom(makeMe({ business_profile: "SALON" }))).toBe(
      false,
    );
    expect(
      canAccessWaitingRoom(
        makeMe({
          business_profile: "SALON",
          capabilities: { waiting_room: true },
        }),
      ),
    ).toBe(true);
    expect(canAccessWaitingRoom(null)).toBe(false);
  });

  it("calcula tempo de espera em minutos", () => {
    const now = new Date("2027-01-11T13:30:00Z").getTime();
    expect(waitingMinutes("2027-01-11T13:00:00Z", now)).toBe(30);
    expect(waitingMinutes("2027-01-11T13:45:00Z", now)).toBe(0);
    expect(waitingMinutes("invalid", now)).toBe(0);
    expect(formatWaitingDuration(30)).toBe("30 min");
    expect(formatWaitingDuration(-5, "en-US")).toBe("0 min");
    expect(waitingRoomText("es-ES", "title", "Sala de espera")).toBe(
      "Sala de espera",
    );
    expect(waitingRoomText("en-US", "refreshNow", "Atualizar agora")).toBe(
      "Refresh now",
    );
  });

  it("ordena check-ins sem mutar a lista original", () => {
    const items = [
      {
        id: "b",
        client_display_name: "Bruno S.",
        starts_at: "2027-01-11T13:30:00Z",
        checked_in_at: "2027-01-11T13:10:00Z",
      },
      {
        id: "a",
        client_display_name: "Ana M.",
        starts_at: "2027-01-11T13:00:00Z",
        checked_in_at: "2027-01-11T12:55:00Z",
      },
    ];
    const sorted = sortWaitingItems(items);
    expect(sorted.map((item) => item.id)).toEqual(["a", "b"]);
    expect(items.map((item) => item.id)).toEqual(["b", "a"]);
  });

  it("busca a sala de espera com a data informada", async () => {
    const data = [
      {
        id: "a",
        client_display_name: "Ana M.",
        starts_at: "2027-01-11T13:00:00Z",
        checked_in_at: "2027-01-11T12:55:00Z",
      },
    ];
    const fetchMock = vi.fn(async () => ({
      ok: true,
      status: 200,
      json: async () => data,
    }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getWaitingRoom("2027-01-11")).resolves.toEqual(data);
    const [url, init] = fetchMock.mock.calls[0] as unknown as [
      string,
      RequestInit,
    ];
    expect(url).toContain(
      "/api/v1/appointments/waiting-room?date=2027-01-11",
    );
    expect((init.headers as Headers).get("Authorization")).toBe(
      "Bearer access-token",
    );
  });
});
