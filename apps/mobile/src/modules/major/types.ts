export type MajorConversationStatus = "OPEN" | "HUMAN" | "CLOSED";

export type WhatsAppSimulationInput = {
  phone: string;
  text: string;
};

export type WhatsAppSimulationResult = {
  conversation_id: string;
  reply: string;
  intent: string;
  status: MajorConversationStatus;
};

export type BirthdayCredit = {
  id: string;
  client_id: string;
  client_name: string;
  amount: string;
  used_amount: string;
  reason: string;
  reference: string;
  expires_at: string;
};

export type BirthdayCreditRun = {
  year: string;
  created: number;
  total_amount: string;
  credits: BirthdayCredit[];
};
