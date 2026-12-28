"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";

import { useI18n } from "@/components/i18n-provider";
import {
  ApiError,
  getPublicGuestBooking,
  type PublicGuestBooking,
} from "@/lib/api";
import { formatIsoDate, formatTime } from "@/lib/agenda";
import {
  SAVED_BOOKING_EVENT,
  forgetBookingToken,
  readSavedBookingTokens,
  removeSavedBookingToken,
} from "@/lib/public-bookings";
import {
  clinicBookingConfirmationPath,
  publicStatusKey,
} from "@/lib/public";

type SavedBooking = {
  token: string;
  booking: PublicGuestBooking;
};

const UPCOMING_STATUSES = new Set([
  "SCHEDULED",
  "PENDING_DEPOSIT",
  "CONFIRMED",
]);

export function SavedBookingCard({ slug }: { slug: string }) {
  const { t } = useI18n();
  const [saved, setSaved] = useState<SavedBooking | null>(null);
  const mountedRef = useRef(true);

  const loadSavedBooking = useCallback(async () => {
    if (typeof window === "undefined" || !slug) {
      if (mountedRef.current) setSaved(null);
      return;
    }
    let tokens = readSavedBookingTokens(window.localStorage, slug);
    while (tokens.length > 0) {
      const token = tokens[0];
      try {
        const booking = await getPublicGuestBooking(slug, token);
        if (!mountedRef.current) return;
        setSaved({ token, booking });
        return;
      } catch (err) {
        if (!mountedRef.current) return;
        if (err instanceof ApiError && err.status === 404) {
          tokens = removeSavedBookingToken(window.localStorage, slug, token);
          continue;
        }
        break;
      }
    }
    if (mountedRef.current) setSaved(null);
  }, [slug]);

  useEffect(() => {
    mountedRef.current = true;
    void loadSavedBooking();

    const handleRefresh = () => {
      if (document.visibilityState === "visible") {
        void loadSavedBooking();
      }
    };
    window.addEventListener(SAVED_BOOKING_EVENT, handleRefresh);
    window.addEventListener("focus", handleRefresh);
    document.addEventListener("visibilitychange", handleRefresh);
    return () => {
      mountedRef.current = false;
      window.removeEventListener(SAVED_BOOKING_EVENT, handleRefresh);
      window.removeEventListener("focus", handleRefresh);
      document.removeEventListener("visibilitychange", handleRefresh);
    };
  }, [loadSavedBooking]);

  if (!saved) return null;

  const { booking, token } = saved;
  const statusKey = publicStatusKey(booking.status);
  const statusLabel = statusKey ? t(statusKey) : booking.status;
  const isUpcoming = UPCOMING_STATUSES.has(booking.status);
  const title = isUpcoming
    ? t("clinic.nextAppointmentTitle")
    : t("clinic.lastAppointmentTitle");

  return (
    <section className="clinic-saved-booking" aria-label={title}>
      <div className="clinic-saved-booking-head">
        <span className="clinic-saved-booking-icon" aria-hidden="true">
          📅
        </span>
        <div className="clinic-saved-booking-copy">
          <span className="clinic-saved-booking-kicker">{title}</span>
          <strong>{booking.service_name}</strong>
          <span>
            {formatIsoDate(booking.starts_at)} ·{" "}
            {formatTime(booking.starts_at)}–{formatTime(booking.ends_at)}
          </span>
          <span>
            {booking.collaborator_name} · {statusLabel}
          </span>
        </div>
      </div>
      <p className="clinic-saved-booking-hint">
        {t("clinic.savedAppointmentHint")}
      </p>
      <div className="clinic-saved-booking-actions">
        <Link
          className="button button-small"
          href={clinicBookingConfirmationPath(slug, token)}
        >
          {t("clinic.viewAppointment")}
        </Link>
        <button
          className="button button-ghost button-small"
          type="button"
          onClick={() => {
            forgetBookingToken(slug, token);
            setSaved(null);
          }}
        >
          {t("clinic.removeSavedAppointment")}
        </button>
      </div>
    </section>
  );
}
