import type { Me } from "../../api";
import { getActiveLocale, interpolate, type Locale } from "../../i18n";
import { hasCapability } from "../../profiles";
import type { WaitingRoomItem } from "./api";
import { waitingRoomText } from "./i18n";

export const WAITING_ROOM_REFRESH_MS = 30_000;

export type WaitingRoomAccessUser = Pick<
  Me,
  "role" | "business_profile" | "capabilities" | "can_manage_ai_inbox"
>;

export function canAccessWaitingRoom(
  me: WaitingRoomAccessUser | null | undefined,
): boolean {
  if (!me) return false;
  if (!hasCapability(me, "waiting_room")) return false;
  return (
    me.role === "OWNER" ||
    me.role === "ADMIN" ||
    me.can_manage_ai_inbox
  );
}

export function waitingMinutes(checkedInAt: string, now: number): number {
  const timestamp = new Date(checkedInAt).getTime();
  if (!Number.isFinite(timestamp) || !Number.isFinite(now)) return 0;
  return Math.max(0, Math.floor((now - timestamp) / 60_000));
}

export function sortWaitingItems(
  items: WaitingRoomItem[],
): WaitingRoomItem[] {
  return [...items].sort((left, right) => {
    const byCheckin =
      new Date(left.checked_in_at).getTime() -
      new Date(right.checked_in_at).getTime();
    if (byCheckin !== 0) return byCheckin;
    return (
      new Date(left.starts_at).getTime() -
      new Date(right.starts_at).getTime()
    );
  });
}

export function formatWaitingDuration(
  minutes: number,
  locale: Locale = getActiveLocale(),
): string {
  const safe = Number.isFinite(minutes)
    ? Math.max(0, Math.floor(minutes))
    : 0;
  return interpolate(
    waitingRoomText(locale, "waitMinutes", "{minutes} min"),
    { minutes: safe },
  );
}
