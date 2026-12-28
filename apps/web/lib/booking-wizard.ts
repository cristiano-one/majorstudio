export const BOOKING_WIZARD_TOTAL_STEPS = 4;

export type BookingWizardStep = 1 | 2 | 3 | 4;

export function nextBookingStep(step: BookingWizardStep): BookingWizardStep {
  return step < BOOKING_WIZARD_TOTAL_STEPS
    ? ((step + 1) as BookingWizardStep)
    : step;
}

export function previousBookingStep(step: BookingWizardStep): BookingWizardStep {
  return step > 1 ? ((step - 1) as BookingWizardStep) : step;
}
