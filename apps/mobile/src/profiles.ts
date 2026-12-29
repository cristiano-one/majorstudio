import type {
  BusinessTerminology,
  Me,
  ProfileCapability,
} from "./api";

export type BusinessProfile =
  | "MEDICAL_CLINIC"
  | "AESTHETICS"
  | "PODOLOGY"
  | "SALON"
  | "BARBERSHOP"
  | "GENERAL";

const MEDICAL_PROFILES: BusinessProfile[] = [
  "MEDICAL_CLINIC",
  "AESTHETICS",
  "PODOLOGY",
];

const PATIENT_PROFILES: BusinessProfile[] = ["MEDICAL_CLINIC", "PODOLOGY"];

export function defaultCapabilitiesForProfile(
  profile: BusinessProfile | undefined,
): Record<ProfileCapability, boolean> {
  const effective = profile ?? "GENERAL";
  const clinical = MEDICAL_PROFILES.includes(effective);
  const isMedicalClinic = effective === "MEDICAL_CLINIC";
  const capabilities = {
    medical_records: clinical,
    packages: !isMedicalClinic,
    subscriptions: !isMedicalClinic,
    waiting_room: clinical,
    inventory: true,
    fiscal: true,
    cash_register: true,
    commissions: true,
    payroll: true,
    major_ai: true,
    automations: true,
    payments: true,
    public_booking: true,
  } satisfies Record<ProfileCapability, boolean>;
  return capabilities;
}

export function defaultTerminologyForProfile(
  profile: BusinessProfile | undefined,
): BusinessTerminology {
  const effective = profile ?? "GENERAL";
  return {
    service_term: MEDICAL_PROFILES.includes(effective)
      ? "PROCEDURE"
      : "SERVICE",
    customer_term: PATIENT_PROFILES.includes(effective)
      ? "PATIENT"
      : "CLIENT",
    business_term: effective,
  };
}

export function hasCapability(
  me: Pick<Me, "business_profile" | "capabilities"> | null | undefined,
  capability: ProfileCapability,
): boolean {
  const provided = me?.capabilities?.[capability];
  if (typeof provided === "boolean") return provided;
  const defaults = defaultCapabilitiesForProfile(me?.business_profile);
  return defaults[capability] ?? false;
}

export function terminologyFor(
  me: Pick<Me, "business_profile" | "terminology"> | null | undefined,
): BusinessTerminology {
  const fallback = defaultTerminologyForProfile(me?.business_profile);
  const provided = me?.terminology;
  if (!provided) return fallback;
  return {
    service_term:
      provided.service_term === "PROCEDURE" ||
      provided.service_term === "SERVICE"
        ? provided.service_term
        : fallback.service_term,
    customer_term:
      provided.customer_term === "PATIENT" ||
      provided.customer_term === "CLIENT"
        ? provided.customer_term
        : fallback.customer_term,
    business_term: provided.business_term?.trim() || fallback.business_term,
  };
}

export function supportsMedicalRecords(
  profile: BusinessProfile | undefined,
): boolean {
  return defaultCapabilitiesForProfile(profile).medical_records;
}
