import type {
  BusinessProfileTerminology,
  ProfileCapability,
} from "./api";

export type BusinessProfile =
  | "MEDICAL_CLINIC"
  | "AESTHETICS"
  | "PODOLOGY"
  | "SALON"
  | "BARBERSHOP"
  | "GENERAL";

export type BusinessProfileOption = {
  value: BusinessProfile;
  label: string;
  description: string;
  medicalRecords: boolean;
};

export const BUSINESS_PROFILES: BusinessProfileOption[] = [
  {
    value: "MEDICAL_CLINIC",
    label: "Clínica médica",
    description:
      "Prontuário, anamnese, evoluções clínicas, LGPD e agenda multi-profissional.",
    medicalRecords: true,
  },
  {
    value: "AESTHETICS",
    label: "Clínica de estética",
    description:
      "Prontuário de anamnese, fotos antes/depois, pacotes e clube de assinatura.",
    medicalRecords: true,
  },
  {
    value: "PODOLOGY",
    label: "Podologia",
    description:
      "Ficha clínica, evolução do tratamento, fotos e recorrência de sessões.",
    medicalRecords: true,
  },
  {
    value: "SALON",
    label: "Salão de beleza",
    description:
      "Agenda, clientes, pacotes, assinaturas, estoque, comissões e financeiro.",
    medicalRecords: false,
  },
  {
    value: "BARBERSHOP",
    label: "Barbearia",
    description:
      "Agenda, clientes, pacotes, assinaturas, estoque, comissões e financeiro.",
    medicalRecords: false,
  },
  {
    value: "GENERAL",
    label: "Multisserviços",
    description:
      "Operação comercial completa sem prontuário clínico. Perfil inicial de novas empresas.",
    medicalRecords: false,
  },
];

export function profileOption(
  profile: BusinessProfile,
): BusinessProfileOption {
  return (
    BUSINESS_PROFILES.find((item) => item.value === profile) ??
    BUSINESS_PROFILES[BUSINESS_PROFILES.length - 1]
  );
}

export function supportsMedicalRecords(profile: BusinessProfile): boolean {
  return profileOption(profile).medicalRecords;
}

const ALL_CAPABILITIES: ProfileCapability[] = [
  "medical_records",
  "packages",
  "subscriptions",
  "waiting_room",
  "inventory",
  "fiscal",
  "cash_register",
  "commissions",
  "payroll",
  "major_ai",
  "automations",
  "payments",
  "public_booking",
];

const CLINICAL_PROFILES: BusinessProfile[] = [
  "MEDICAL_CLINIC",
  "AESTHETICS",
  "PODOLOGY",
];

const PATIENT_PROFILES: BusinessProfile[] = ["MEDICAL_CLINIC", "PODOLOGY"];

const FALLBACK_PROFILE: BusinessProfile = "GENERAL";

export function defaultCapabilitiesForProfile(
  profile: BusinessProfile,
): Record<ProfileCapability, boolean> {
  const capabilities = Object.fromEntries(
    ALL_CAPABILITIES.map((capability) => [capability, true]),
  ) as Record<ProfileCapability, boolean>;
  const clinical = CLINICAL_PROFILES.includes(profile);
  capabilities.medical_records = clinical;
  capabilities.waiting_room = clinical;
  capabilities.packages = profile !== "MEDICAL_CLINIC";
  capabilities.subscriptions = profile !== "MEDICAL_CLINIC";
  return capabilities;
}

export function defaultTerminologyForProfile(
  profile: BusinessProfile,
): BusinessProfileTerminology {
  return {
    service_term: CLINICAL_PROFILES.includes(profile)
      ? "PROCEDURE"
      : "SERVICE",
    customer_term: PATIENT_PROFILES.includes(profile) ? "PATIENT" : "CLIENT",
    business_term: profile,
  };
}

type CapabilityContext = {
  business_profile?: BusinessProfile | null;
  capabilities?: Record<string, boolean> | null;
};

type TerminologyContext = {
  business_profile?: BusinessProfile | null;
  terminology?: Partial<BusinessProfileTerminology> | null;
};

export function hasCapability(
  me: CapabilityContext | null | undefined,
  capability: ProfileCapability,
): boolean {
  const override = me?.capabilities?.[capability];
  if (typeof override === "boolean") return override;
  return defaultCapabilitiesForProfile(
    me?.business_profile ?? FALLBACK_PROFILE,
  )[capability];
}

export function terminologyFor(
  me: TerminologyContext | null | undefined,
): BusinessProfileTerminology {
  const fallback = defaultTerminologyForProfile(
    me?.business_profile ?? FALLBACK_PROFILE,
  );
  const provided = me?.terminology;
  if (!provided) return fallback;
  return {
    service_term: provided.service_term ?? fallback.service_term,
    customer_term: provided.customer_term ?? fallback.customer_term,
    business_term: provided.business_term ?? fallback.business_term,
  };
}
