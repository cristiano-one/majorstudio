import { describe, expect, it } from "vitest";

import {
  BOOKING_WIZARD_TOTAL_STEPS,
  nextBookingStep,
  previousBookingStep,
  type BookingWizardStep,
} from "../lib/booking-wizard";

describe("wizard de agendamento", () => {
  it("avança uma etapa por vez até o fim", () => {
    expect(nextBookingStep(1)).toBe(2);
    expect(nextBookingStep(2)).toBe(3);
    expect(nextBookingStep(3)).toBe(4);
    expect(nextBookingStep(4)).toBe(4);
    expect(BOOKING_WIZARD_TOTAL_STEPS).toBe(4);
  });

  it("volta uma etapa por vez sem sair da primeira", () => {
    expect(previousBookingStep(4)).toBe(3);
    expect(previousBookingStep(3)).toBe(2);
    expect(previousBookingStep(2)).toBe(1);
    expect(previousBookingStep(1)).toBe(1);
  });

  it("mantém o tipo das etapas válidas", () => {
    const steps: BookingWizardStep[] = [1, 2, 3, 4];
    expect(steps.map(nextBookingStep)).toEqual([2, 3, 4, 4]);
  });
});
