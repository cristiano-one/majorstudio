import { describe, expect, it } from "vitest";

import {
  defaultCapabilitiesForProfile,
  defaultTerminologyForProfile,
  hasCapability,
  supportsMedicalRecords,
  terminologyFor,
  type BusinessProfile,
} from "../lib/profiles";

const PROFILES: BusinessProfile[] = [
  "MEDICAL_CLINIC",
  "AESTHETICS",
  "PODOLOGY",
  "SALON",
  "BARBERSHOP",
  "GENERAL",
];

const CLINICAL_PROFILES: BusinessProfile[] = [
  "MEDICAL_CLINIC",
  "AESTHETICS",
  "PODOLOGY",
];

const ALWAYS_ENABLED = [
  "inventory",
  "fiscal",
  "cash_register",
  "commissions",
  "payroll",
  "major_ai",
  "automations",
  "payments",
  "public_booking",
] as const;

describe("perfis de negócio — fallback de capabilities", () => {
  it("aplica a matriz de capabilities por perfil", () => {
    for (const profile of PROFILES) {
      const capabilities = defaultCapabilitiesForProfile(profile);
      const clinical = CLINICAL_PROFILES.includes(profile);
      expect(capabilities.medical_records, profile).toBe(clinical);
      expect(capabilities.waiting_room, profile).toBe(clinical);
      expect(capabilities.packages, profile).toBe(profile !== "MEDICAL_CLINIC");
      expect(capabilities.subscriptions, profile).toBe(
        profile !== "MEDICAL_CLINIC",
      );
      for (const capability of ALWAYS_ENABLED) {
        expect(capabilities[capability], `${profile}.${capability}`).toBe(true);
      }
    }
  });

  it("aplica a terminologia padrão por perfil", () => {
    expect(defaultTerminologyForProfile("MEDICAL_CLINIC")).toEqual({
      service_term: "PROCEDURE",
      customer_term: "PATIENT",
      business_term: "MEDICAL_CLINIC",
    });
    expect(defaultTerminologyForProfile("AESTHETICS")).toEqual({
      service_term: "PROCEDURE",
      customer_term: "CLIENT",
      business_term: "AESTHETICS",
    });
    expect(defaultTerminologyForProfile("PODOLOGY")).toEqual({
      service_term: "PROCEDURE",
      customer_term: "PATIENT",
      business_term: "PODOLOGY",
    });
    expect(defaultTerminologyForProfile("SALON")).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "SALON",
    });
    expect(defaultTerminologyForProfile("BARBERSHOP")).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "BARBERSHOP",
    });
    expect(defaultTerminologyForProfile("GENERAL")).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "GENERAL",
    });
  });

  it("mantém supportsMedicalRecords compatível com os perfis clínicos", () => {
    for (const profile of PROFILES) {
      expect(supportsMedicalRecords(profile), profile).toBe(
        CLINICAL_PROFILES.includes(profile),
      );
    }
  });
});

describe("hasCapability", () => {
  it("usa o fallback local quando me.capabilities não vem da API", () => {
    expect(
      hasCapability({ business_profile: "MEDICAL_CLINIC" }, "packages"),
    ).toBe(false);
    expect(
      hasCapability({ business_profile: "MEDICAL_CLINIC" }, "subscriptions"),
    ).toBe(false);
    expect(
      hasCapability({ business_profile: "MEDICAL_CLINIC" }, "medical_records"),
    ).toBe(true);
    expect(
      hasCapability({ business_profile: "MEDICAL_CLINIC" }, "waiting_room"),
    ).toBe(true);
    expect(hasCapability({ business_profile: "SALON" }, "waiting_room")).toBe(
      false,
    );
    expect(hasCapability({ business_profile: "SALON" }, "packages")).toBe(true);
    expect(
      hasCapability({ business_profile: "BARBERSHOP" }, "subscriptions"),
    ).toBe(true);
  });

  it("prioriza me.capabilities quando presente", () => {
    const me = {
      business_profile: "MEDICAL_CLINIC" as const,
      capabilities: {
        packages: true,
        subscriptions: false,
        medical_records: false,
      },
    };
    expect(hasCapability(me, "packages")).toBe(true);
    expect(hasCapability(me, "subscriptions")).toBe(false);
    expect(hasCapability(me, "medical_records")).toBe(false);
    // Chave ausente no mapa da API cai no fallback local do perfil.
    expect(hasCapability(me, "waiting_room")).toBe(true);
    expect(hasCapability(me, "major_ai")).toBe(true);
  });

  it("permite override vindo da API em perfil comercial", () => {
    const me = {
      business_profile: "SALON" as const,
      capabilities: {
        waiting_room: true,
        subscriptions: false,
      },
    };
    expect(hasCapability(me, "waiting_room")).toBe(true);
    expect(hasCapability(me, "subscriptions")).toBe(false);
    expect(hasCapability(me, "packages")).toBe(true);
  });
});

describe("terminologyFor", () => {
  it("usa o fallback local quando me.terminology não vem da API", () => {
    expect(terminologyFor({ business_profile: "PODOLOGY" })).toEqual({
      service_term: "PROCEDURE",
      customer_term: "PATIENT",
      business_term: "PODOLOGY",
    });
    expect(terminologyFor({ business_profile: "SALON" })).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "SALON",
    });
  });

  it("prioriza me.terminology vindo da API", () => {
    expect(
      terminologyFor({
        business_profile: "SALON",
        terminology: {
          service_term: "PROCEDURE",
          customer_term: "PATIENT",
          business_term: "CLINICA_INTEGRADA",
        },
      }),
    ).toEqual({
      service_term: "PROCEDURE",
      customer_term: "PATIENT",
      business_term: "CLINICA_INTEGRADA",
    });
  });

  it("completa campos ausentes de terminology com o fallback do perfil", () => {
    expect(
      terminologyFor({
        business_profile: "AESTHETICS",
        terminology: { service_term: "SERVICE" },
      }),
    ).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "AESTHETICS",
    });
  });
});
