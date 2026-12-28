import { authenticatedRequest } from "../../api";

export type WaitingRoomItem = {
  id: string;
  client_display_name: string;
  starts_at: string;
  checked_in_at: string;
};

export async function getWaitingRoom(
  date: string,
): Promise<WaitingRoomItem[]> {
  const params = new URLSearchParams({ date });
  return authenticatedRequest<WaitingRoomItem[]>(
    `/api/v1/appointments/waiting-room?${params.toString()}`,
  );
}
