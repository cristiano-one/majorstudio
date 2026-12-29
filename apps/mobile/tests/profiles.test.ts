import { describe, expect, it } from "vitest";

import type { Me } from "../src/api";
import {
  defaultCapabilitiesForProfile,
  defaultTerminologyForProfile,
  hasCapability,
  supportsMedicalRecords,
  terminologyFor,
  type BusinessProfile,
} from "../src/profiles";

function me(overrides: Partial<Me> = {}): Me {
  return {
    id: "u1",
    tenant_id: "t1",
    email: "u@example.com",
    full_name: "User",
    role: "OWNER",
    business_profile: "SALON",
    can_manage_ai_inbox: true,
    ...overrides,
  };
}

describe("presets de perfil de negócio", () => {
  it("calcula capabilities padrão conforme a matriz de cada perfil", () => {
    for (const profile of [
      "MEDICAL_CLINIC",
      "AESTHETICS",
      "PODOLOGY",
    ] as const) {
      const capabilities = defaultCapabilitiesForProfile(profile);
      expect(capabilities.medical_records).toBe(true);
      expect(capabilities.waiting_room).toBe(true);
      expect(capabilities.packages).toBe(profile !== "MEDICAL_CLINIC");
      expect(capabilities.subscriptions).toBe(profile !== "MEDICAL_CLINIC");
      expect(capabilities.inventory).toBe(true);
      expect(capabilities.fiscal).toBe(true);
      expect(capabilities.cash_register).toBe(true);
      expect(capabilities.commissions).toBe(true);
      expect(capabilities.payroll).toBe(true);
      expect(capabilities.major_ai).toBe(true);
      expect(capabilities.automations).toBe(true);
      expect(capabilities.payments).toBe(true);
      expect(capabilities.public_booking).toBe(true);
    }

    for (const profile of ["SALON", "BARBERSHOP", "GENERAL"] as const) {
      const capabilities = defaultCapabilitiesForProfile(profile);
      expect(capabilities.medical_records).toBe(false);
      expect(capabilities.waiting_room).toBe(false);
      expect(capabilities.packages).toBe(true);
      expect(capabilities.subscriptions).toBe(true);
      expect(capabilities.inventory).toBe(true);
      expect(capabilities.major_ai).toBe(true);
    }
  });

  it("calcula terminologia padrão por perfil", () => {
    const expectations: {
      profile: BusinessProfile;
      service: "SERVICE" | "PROCEDURE";
      customer: "CLIENT" | "PATIENT";
    }[] = [
      { profile: "MEDICAL_CLINIC", service: "PROCEDURE", customer: "PATIENT" },
      { profile: "AESTHETICS", service: "PROCEDURE", customer: "CLIENT" },
      { profile: "PODOLOGY", service: "PROCEDURE", customer: "PATIENT" },
      { profile: "SALON", service: "SERVICE", customer: "CLIENT" },
      { profile: "BARBERSHOP", service: "SERVICE", customer: "CLIENT" },
      { profile: "GENERAL", service: "SERVICE", customer: "CLIENT" },
    ];

    for (const expectation of expectations) {
      expect(defaultTerminologyForProfile(expectation.profile)).toEqual({
        service_term: expectation.service,
        customer_term: expectation.customer,
        business_term: expectation.profile,
      });
    }
  });

  it("usa fallback local sem capabilities/terminology e prefere API quando presente", () => {
    const salon = me({ business_profile: "SALON" });
    expect(hasCapability(salon, "medical_records")).toBe(false);
    expect(hasCapability(salon, "packages")).toBe(true);
    expect(terminologyFor(salon)).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "SALON",
    });

    const clinicWithOverrides = me({
      business_profile: "MEDICAL_CLINIC",
      capabilities: { medical_records: false, packages: false },
      terminology: {
        service_term: "SERVICE",
        customer_term: "CLIENT",
        business_term: "custom",
      },
    });
    expect(hasCapability(clinicWithOverrides, "medical_records")).toBe(false);
    expect(hasCapability(clinicWithOverrides, "waiting_room")).toBe(true);
    expect(terminologyFor(clinicWithOverrides)).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "custom",
    });

    expect(hasCapability(null, "medical_records")).toBe(false);
    expect(hasCapability(null, "packages")).toBe(true);
    expect(terminologyFor(null)).toEqual({
      service_term: "SERVICE",
      customer_term: "CLIENT",
      business_term: "GENERAL",
    });
  });

  it("mantém supportsMedicalRecords coerente com a capability", () => {
    expect(supportsMedicalRecords("MEDICAL_CLINIC")).toBe(true);
    expect(supportsMedicalRecords("AESTHETICS")).toBe(true);
    expect(supportsMedicalRecords("PODOLOGY")).toBe(true);
    expect(supportsMedicalRecords("SALON")).toBe(false);
    expect(supportsMedicalRecords("BARBERSHOP")).toBe(false);
    expect(supportsMedicalRecords("GENERAL")).toBe(false);
    expect(supportsMedicalRecords(undefined)).toBe(false);
  });
});
