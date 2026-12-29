import { authenticatedRequest } from "../../api";

import type {
  BirthdayCredit,
  BirthdayCreditRun,
  WhatsAppSimulationInput,
  WhatsAppSimulationResult,
} from "./types";

const BIRTHDAY_CREDITS_PATH = "/api/v1/ai/birthday-credits";

export async function getBirthdayCredits(
  year?: string,
): Promise<BirthdayCredit[]> {
  const query = year ? `?year=${encodeURIComponent(year)}` : "";
  return authenticatedRequest<BirthdayCredit[]>(
    `${BIRTHDAY_CREDITS_PATH}${query}`,
  );
}

export async function runBirthdayCredits(): Promise<BirthdayCreditRun> {
  return authenticatedRequest<BirthdayCreditRun>(
    `${BIRTHDAY_CREDITS_PATH}/run`,
    {
      method: "POST",
      timeoutMs: 60000,
    },
  );
}

export async function simulateWhatsApp(
  input: WhatsAppSimulationInput,
): Promise<WhatsAppSimulationResult> {
  return authenticatedRequest<WhatsAppSimulationResult>(
    "/api/v1/ai/whatsapp/simulate",
    {
      method: "POST",
      body: JSON.stringify({ phone: input.phone, text: input.text }),
      timeoutMs: 60000,
    },
  );
}
