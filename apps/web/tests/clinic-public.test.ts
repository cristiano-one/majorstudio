import { describe, expect, it } from "vitest";

import {
  buildMagicPublicPath,
  chatSessionStorageKey,
  clinicBookingConfirmationPath,
  clinicBookingPath,
  clinicChatPath,
  clinicHomePath,
  clinicManifestPath,
  encodeClinicSlug,
  formatPrice,
  isValidClinicSlug,
  normalizeClinicSlug,
  publicStatusKey,
  safeClinicSlug,
} from "../lib/public";

describe("slug e URLs do canal público", () => {
  it("normaliza slugs válidos", () => {
    expect(normalizeClinicSlug("  Minha-Clinica  ")).toBe("minha-clinica");
    expect(normalizeClinicSlug("clinica-123")).toBe("clinica-123");
    expect(isValidClinicSlug("minha-clinica")).toBe(true);
  });

  it("rejeita slugs inválidos", () => {
    expect(normalizeClinicSlug(null)).toBeNull();
    expect(normalizeClinicSlug("")).toBeNull();
    expect(normalizeClinicSlug("ab")).toBeNull();
    expect(normalizeClinicSlug("minha clinica")).toBeNull();
    expect(normalizeClinicSlug("minha_clinica")).toBeNull();
    expect(normalizeClinicSlug("-clinica")).toBeNull();
    expect(normalizeClinicSlug("clinica-")).toBeNull();
    expect(normalizeClinicSlug("clinica--x")).toBeNull();
    expect(normalizeClinicSlug("clínica")).toBeNull();
    expect(normalizeClinicSlug("a".repeat(101))).toBeNull();
    expect(isValidClinicSlug("a".repeat(101))).toBe(false);
  });

  it("usa fallback seguro para manifest", () => {
    expect(safeClinicSlug("minha-clinica")).toBe("minha-clinica");
    expect(safeClinicSlug("../etc/passwd")).toBe("major-studio");
    expect(safeClinicSlug("")).toBe("major-studio");
  });

  it("gera caminhos do canal público com encoding seguro", () => {
    expect(clinicHomePath("minha-clinica")).toBe("/cliente/minha-clinica");
    expect(clinicBookingPath("minha-clinica")).toBe(
      "/cliente/minha-clinica/agendar",
    );
    expect(clinicChatPath("minha-clinica")).toBe("/cliente/minha-clinica/chat");
    expect(clinicManifestPath("minha-clinica")).toBe(
      "/cliente/minha-clinica/manifest",
    );
    expect(clinicBookingConfirmationPath("minha-clinica", "tok/en?")).toBe(
      "/cliente/minha-clinica/agendamento/tok%2Fen%3F",
    );
    expect(clinicHomePath("Minha Clínica")).toBe(
      "/cliente/minha%20cl%C3%ADnica",
    );
    expect(encodeClinicSlug("a/b")).toBe("a%2Fb");
    expect(buildMagicPublicPath("minha-clinica", "abc/123")).toBe(
      "/public/minha-clinica?t=abc%2F123",
    );
  });

  it("gera chave de sessionStorage por slug e status i18n", () => {
    expect(chatSessionStorageKey("Minha-Clinica")).toBe(
      "major.public.chat.session.minha-clinica",
    );
    expect(publicStatusKey("CONFIRMED")).toBe("public.status.CONFIRMED");
    expect(publicStatusKey("DESCONHECIDO")).toBeNull();
  });

  it("mantém helpers existentes intactos", () => {
    expect(formatPrice("10.5")).toBe("R$ 10,50");
  });
});
