"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import {
  ClinicErrorCard,
  ClinicLoadingCard,
  ClinicNotFoundCard,
} from "@/components/clinic/clinic-status-card";
import { useClinicIdentity } from "@/components/clinic/use-clinic-identity";
import { useI18n } from "@/components/i18n-provider";
import { InstallPrompt } from "@/components/pwa/install-prompt";
import {
  ApiError,
  confirmMockPublicGuestPayment,
  confirmPublicGuestBooking,
  getPublicGuestBooking,
  getPublicGuestContext,
  type PublicGuestBooking,
  type PublicGuestContext,
} from "@/lib/api";
import { formatIsoDate, formatTime } from "@/lib/agenda";
import {
  clinicBookingPath,
  clinicHomePath,
  formatPrice,
  normalizeClinicSlug,
  publicStatusKey,
} from "@/lib/public";
import { rememberBookingToken } from "@/lib/public-bookings";

export default function ClinicBookingConfirmationPage() {
  const params = useParams<{ slug: string; token: string }>();
  const rawSlug = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const token = Array.isArray(params.token) ? params.token[0] : params.token;
  const slug = useMemo(() => normalizeClinicSlug(rawSlug), [rawSlug]);
  const { t } = useI18n();
  const tRef = useRef(t);

  const [booking, setBooking] = useState<PublicGuestBooking | null>(null);
  const [context, setContext] = useState<PublicGuestContext | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [actionBusy, setActionBusy] = useState<"confirm" | "pay" | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionNotice, setActionNotice] = useState<string | null>(null);
  const [copiedPix, setCopiedPix] = useState(false);

  const themeStyle = useClinicIdentity(context);

  useEffect(() => {
    tRef.current = t;
  }, [t]);

  useEffect(() => {
    if (!rawSlug || !slug || !token) {
      setNotFound(true);
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    setNotFound(false);
    setActionError(null);
    setActionNotice(null);

    getPublicGuestBooking(slug, token)
      .then((data) => {
        if (!active) return;
        rememberBookingToken(slug, token);
        setBooking(data);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
        } else {
          setError(tRef.current("clinic.confirmationLoadError"));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    getPublicGuestContext(slug)
      .then((data) => {
        if (active) setContext(data);
      })
      .catch(() => {
        // Tema/idioma da clínica é opcional nesta tela.
      });

    return () => {
      active = false;
    };
  }, [rawSlug, reloadKey, slug, token]);

  function statusLabel(status: string): string {
    const key = publicStatusKey(status);
    return key ? t(key) : status;
  }

  async function handleConfirm() {
    if (!slug || !token || actionBusy) return;
    setActionBusy("confirm");
    setActionError(null);
    setActionNotice(null);
    try {
      const updated = await confirmPublicGuestBooking(slug, token);
      setBooking(updated);
      setActionNotice(t("clinic.confirmedPresence"));
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 429) {
          setActionError(t("clinic.bookingRateLimited"));
        } else if (err.status === 404) {
          setNotFound(true);
        } else {
          setActionError(t("clinic.confirmPresenceError"));
        }
      } else {
        setActionError(t("clinic.confirmPresenceError"));
      }
    } finally {
      setActionBusy(null);
    }
  }

  const pollPaymentId = booking?.payment?.id;
  const pollPaymentProvider = booking?.payment?.provider;
  const pollPaymentStatus = booking?.payment?.status;

  useEffect(() => {
    if (
      !slug ||
      !token ||
      !pollPaymentId ||
      pollPaymentProvider === "mock" ||
      pollPaymentStatus !== "PENDING"
    ) {
      return;
    }
    let active = true;
    const timer = window.setInterval(() => {
      getPublicGuestBooking(slug, token)
        .then((updated) => {
          if (active) setBooking(updated);
        })
        .catch(() => {
          // Erro transitório; tenta no próximo ciclo.
        });
    }, 4000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [pollPaymentId, pollPaymentProvider, pollPaymentStatus, slug, token]);

  async function handleMockPayment() {
    if (!slug || !token || !booking?.payment || actionBusy) return;
    setActionBusy("pay");
    setActionError(null);
    setActionNotice(null);
    try {
      const updated = await confirmMockPublicGuestPayment(
        slug,
        token,
        booking.payment.id,
      );
      setBooking(updated);
      setActionNotice(t("clinic.paymentPaid"));
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          setActionError(t("public.paymentExpired"));
        } else if (err.status === 429) {
          setActionError(t("clinic.bookingRateLimited"));
        } else {
          setActionError(t("public.pixConfirmError"));
        }
      } else {
        setActionError(t("public.pixConfirmError"));
      }
    } finally {
      setActionBusy(null);
    }
  }

  async function handleCopyPix(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedPix(true);
    } catch {
      setCopiedPix(false);
    }
  }

  if (loading) {
    return <ClinicLoadingCard message={t("clinic.confirmationLoading")} />;
  }

  if (notFound) {
    return (
      <ClinicNotFoundCard
        title={t("clinic.confirmationNotFoundTitle")}
        message={t("clinic.confirmationNotFoundMessage")}
      />
    );
  }

  if (!booking || !slug) {
    return (
      <ClinicErrorCard
        message={error ?? t("clinic.confirmationLoadError")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  const payment = booking.payment;
  const pendingPayment = payment && payment.status === "PENDING";
  const deposit = formatPrice(booking.deposit_amount);

  return (
    <main className="public-shell" style={themeStyle}>
      <div className="public-card">
        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <div className="brand-name">{booking.tenant_name}</div>
            <div className="brand-tag">{t("clinic.confirmationTag")}</div>
          </div>
        </div>

        <h1>{t("clinic.confirmationTitle")}</h1>
        <p className="subtitle">
          {t("clinic.confirmationSubtitle", { name: booking.client_name })}
        </p>

        <dl className="public-summary">
          <div>
            <dt>{t("clinic.client")}</dt>
            <dd>{booking.client_name}</dd>
          </div>
          <div>
            <dt>{t("public.service")}</dt>
            <dd>{booking.service_name}</dd>
          </div>
          <div>
            <dt>{t("public.professional")}</dt>
            <dd>{booking.collaborator_name}</dd>
          </div>
          <div>
            <dt>{t("public.date")}</dt>
            <dd>{formatIsoDate(booking.starts_at)}</dd>
          </div>
          <div>
            <dt>{t("public.time")}</dt>
            <dd>
              {formatTime(booking.starts_at)}–{formatTime(booking.ends_at)}
            </dd>
          </div>
          <div>
            <dt>{t("public.status")}</dt>
            <dd>{statusLabel(booking.status)}</dd>
          </div>
          {deposit ? (
            <div>
              <dt>{t("public.deposit")}</dt>
              <dd>{deposit}</dd>
            </div>
          ) : null}
        </dl>

        {actionNotice ? (
          <p className="public-notice">{actionNotice}</p>
        ) : null}
        {actionError ? (
          <p className="error" role="alert">
            {actionError}
          </p>
        ) : null}

        {booking.can_confirm ? (
          <button
            className="button"
            type="button"
            onClick={() => void handleConfirm()}
            disabled={actionBusy !== null}
          >
            {actionBusy === "confirm"
              ? t("public.confirming")
              : t("clinic.confirmPresence")}
          </button>
        ) : null}

        {pendingPayment && payment ? (
          <section className="public-step clinic-payment-step">
            <h2>{t("clinic.paymentPendingTitle")}</h2>
            <p className="subtitle">{t("clinic.paymentPendingSubtitle")}</p>
            <div className="public-payment-amount">
              {formatPrice(payment.amount)}
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              className="public-qr"
              src={payment.qr_code_data_uri}
              alt={t("public.pixQrAlt")}
            />
            <div className="public-pix-box">
              <code>{payment.pix_copy_paste}</code>
              <button
                className="button button-ghost button-small"
                type="button"
                onClick={() => void handleCopyPix(payment.pix_copy_paste)}
              >
                {copiedPix ? t("public.pixCopied") : t("public.copyPix")}
              </button>
            </div>
            <p className="public-note">
              {t("public.pixExpires", {
                time: formatTime(payment.expires_at),
              })}
            </p>
            {payment.provider === "mock" ? (
              <>
                <button
                  className="button"
                  type="button"
                  onClick={() => void handleMockPayment()}
                  disabled={actionBusy !== null || !booking.can_pay}
                >
                  {actionBusy === "pay"
                    ? t("public.confirming")
                    : t("public.simulatePix")}
                </button>
                <p className="public-note">{t("public.demoNote")}</p>
              </>
            ) : (
              <p className="public-note">{t("public.mpWaiting")}</p>
            )}
          </section>
        ) : payment && payment.status === "PAID" && !actionNotice ? (
          <p className="public-notice">{t("clinic.paymentPaid")}</p>
        ) : null}

        <InstallPrompt slug={slug} variant="booking" />

        <div className="clinic-success-actions">
          <div className="clinic-success-links">
            <Link className="button button-ghost" href={clinicBookingPath(slug)}>
              {t("clinic.bookOptionTitle")}
            </Link>
          </div>
          <Link className="button button-ghost" href={clinicHomePath(slug)}>
            {t("clinic.backToClinic")}
          </Link>
        </div>
      </div>
    </main>
  );
}
