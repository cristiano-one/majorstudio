"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type FormEvent,
} from "react";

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
  createPublicGuestAppointment,
  getPublicGuestAvailability,
  getPublicGuestBooking,
  getPublicGuestContext,
  type PublicGuestAppointment,
  type PublicGuestBooking,
  type PublicGuestContext,
} from "@/lib/api";
import {
  formatDateLabel,
  formatIsoDate,
  formatTime,
  shiftDate,
  toTenantIso,
  todayInTenant,
} from "@/lib/agenda";
import {
  BOOKING_WIZARD_TOTAL_STEPS,
  previousBookingStep,
  type BookingWizardStep,
} from "@/lib/booking-wizard";
import {
  clinicHomePath,
  formatPrice,
  normalizeClinicSlug,
  publicStatusKey,
} from "@/lib/public";
import { rememberBookingToken } from "@/lib/public-bookings";

// Sentinela de UI para "qualquer profissional"; nunca é enviada como UUID.
const ANY_PROFESSIONAL = "__any__";

export default function ClinicGuestBookingPage() {
  const params = useParams<{ slug: string }>();
  const rawSlug = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const slug = useMemo(() => normalizeClinicSlug(rawSlug), [rawSlug]);
  const { t } = useI18n();
  const tRef = useRef(t);
  const slotsRequestRef = useRef(0);

  const [context, setContext] = useState<PublicGuestContext | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const [step, setStep] = useState<BookingWizardStep>(1);
  const [serviceId, setServiceId] = useState("");
  const [professionalId, setProfessionalId] = useState(ANY_PROFESSIONAL);
  const [date, setDate] = useState(todayInTenant());
  const [slots, setSlots] = useState<string[]>([]);
  const [selectedSlot, setSelectedSlot] = useState("");
  const [loadingSlots, setLoadingSlots] = useState(false);
  const [slotsError, setSlotsError] = useState<string | null>(null);

  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [consent, setConsent] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [appointment, setAppointment] = useState<PublicGuestAppointment | null>(
    null,
  );
  const [booking, setBooking] = useState<PublicGuestBooking | null>(null);
  const [paymentBusy, setPaymentBusy] = useState(false);
  const [copiedPix, setCopiedPix] = useState(false);
  const [copiedLink, setCopiedLink] = useState(false);

  const themeStyle = useClinicIdentity(context);

  useEffect(() => {
    tRef.current = t;
  }, [t]);

  const guestPayment = booking?.payment ?? appointment?.payment;
  const guestPaymentId = guestPayment?.id;
  const guestPaymentProvider = guestPayment?.provider;
  const guestPaymentStatus = guestPayment?.status;
  const guestBookingToken = appointment?.booking_token;

  useEffect(() => {
    if (
      !slug ||
      !guestBookingToken ||
      !guestPaymentId ||
      guestPaymentProvider === "mock" ||
      guestPaymentStatus !== "PENDING"
    ) {
      return;
    }
    let active = true;
    const timer = window.setInterval(() => {
      getPublicGuestBooking(slug, guestBookingToken)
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
  }, [
    guestBookingToken,
    guestPaymentId,
    guestPaymentProvider,
    guestPaymentStatus,
    slug,
  ]);

  useEffect(() => {
    if (!rawSlug || !slug) {
      setNotFound(true);
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setLoadError(null);
    setNotFound(false);
    getPublicGuestContext(slug)
      .then((data) => {
        if (!active) return;
        setContext(data);
        setServiceId(data.services[0]?.id ?? "");
        if (data.professionals.length > 1) {
          setProfessionalId(ANY_PROFESSIONAL);
        } else if (data.professionals.length === 1) {
          setProfessionalId(data.professionals[0].id);
        } else {
          setProfessionalId("");
        }
        setDate(todayInTenant());
        setSelectedSlot("");
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
        } else {
          setLoadError(tRef.current("public.contextLoadError"));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [rawSlug, reloadKey, slug]);

  const refreshSlots = useCallback(async () => {
    if (!slug || !serviceId || !professionalId || !date) {
      setSlots([]);
      setSelectedSlot("");
      return;
    }
    const requestId = ++slotsRequestRef.current;
    setLoadingSlots(true);
    setSlotsError(null);
    try {
      const data = await getPublicGuestAvailability(
        slug,
        serviceId,
        date,
        professionalId === ANY_PROFESSIONAL ? null : professionalId,
      );
      if (requestId !== slotsRequestRef.current) return;
      setSlots(data.available_slots);
      setSelectedSlot((current) =>
        data.available_slots.includes(current) ? current : "",
      );
    } catch (err) {
      if (requestId !== slotsRequestRef.current) return;
      setSlots([]);
      setSelectedSlot("");
      if (err instanceof ApiError && err.status === 404) {
        setNotFound(true);
      } else {
        setSlotsError(tRef.current("public.slotsLoadError"));
      }
    } finally {
      if (requestId === slotsRequestRef.current) {
        setLoadingSlots(false);
      }
    }
  }, [date, professionalId, serviceId, slug]);

  useEffect(() => {
    void refreshSlots();
  }, [refreshSlots]);

  const service = useMemo(
    () => context?.services.find((item) => item.id === serviceId) ?? null,
    [context, serviceId],
  );
  const professional = useMemo(
    () =>
      professionalId === ANY_PROFESSIONAL
        ? null
        : (context?.professionals.find((item) => item.id === professionalId) ??
          null),
    [context, professionalId],
  );
  const hasOptions =
    Boolean(context) &&
    (context?.services.length ?? 0) > 0 &&
    (context?.professionals.length ?? 0) > 0;

  function statusLabel(status: string): string {
    const key = publicStatusKey(status);
    return key ? t(key) : status;
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setFormError(null);
    if (
      !slug ||
      !serviceId ||
      !professionalId ||
      !selectedSlot ||
      fullName.trim().length < 2 ||
      !phone.trim() ||
      !consent
    ) {
      setFormError(t("clinic.bookingFillRequired"));
      return;
    }
    const digits = phone.replace(/\D/g, "");
    if (digits.length < 10) {
      setFormError(t("clinic.phoneInvalid"));
      return;
    }

    setSubmitting(true);
    try {
      const result = await createPublicGuestAppointment(slug, {
        service_id: serviceId,
        collaborator_id:
          professionalId === ANY_PROFESSIONAL ? null : professionalId,
        starts_at: toTenantIso(date, selectedSlot),
        full_name: fullName.trim(),
        phone: phone.trim(),
        consent: true,
      });
      rememberBookingToken(slug, result.booking_token);
      setAppointment(result);
      setBooking(null);
      setCopiedPix(false);
      setCopiedLink(false);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 404) {
          setNotFound(true);
        } else if (err.status === 409) {
          setFormError(t("clinic.bookingConflict"));
          await refreshSlots();
        } else if (err.status === 422) {
          setFormError(t("clinic.bookingInvalid"));
        } else if (err.status === 429) {
          setFormError(t("clinic.bookingRateLimited"));
        } else {
          setFormError(t("clinic.bookingError"));
        }
      } else {
        setFormError(t("clinic.bookingError"));
      }
    } finally {
      setSubmitting(false);
    }
  }

  async function handleMockPayment() {
    if (!slug || !appointment) return;
    const payment = booking?.payment ?? appointment.payment;
    if (!payment) return;
    setPaymentBusy(true);
    setFormError(null);
    try {
      const updated = await confirmMockPublicGuestPayment(
        slug,
        appointment.booking_token,
        payment.id,
      );
      setBooking(updated);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 409) {
          setFormError(t("public.paymentExpired"));
        } else if (err.status === 429) {
          setFormError(t("clinic.bookingRateLimited"));
        } else {
          setFormError(t("public.pixConfirmError"));
        }
      } else {
        setFormError(t("public.pixConfirmError"));
      }
    } finally {
      setPaymentBusy(false);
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

  function fullConfirmationUrl(url: string): string {
    if (typeof window === "undefined") return url;
    try {
      return new URL(url, window.location.origin).toString();
    } catch {
      return url;
    }
  }

  async function handleCopyLink() {
    if (!appointment) return;
    try {
      await navigator.clipboard.writeText(
        fullConfirmationUrl(appointment.confirmation_url),
      );
      setCopiedLink(true);
    } catch {
      setCopiedLink(false);
    }
  }

  function resetBooking() {
    setAppointment(null);
    setBooking(null);
    setSelectedSlot("");
    setFormError(null);
    setCopiedPix(false);
    setCopiedLink(false);
    setStep(1);
    void refreshSlots();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function goBackStep() {
    setFormError(null);
    setStep(previousBookingStep(step));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function advanceStep(next: BookingWizardStep) {
    setFormError(null);
    setStep(next);
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  if (loading) {
    return <ClinicLoadingCard message={t("clinic.loading")} />;
  }

  if (notFound) {
    return <ClinicNotFoundCard />;
  }

  if (!context || !slug) {
    return (
      <ClinicErrorCard
        message={loadError ?? t("clinic.loadErrorFallback")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  if (appointment) {
    const status = booking?.status ?? appointment.status;
    const payment = booking?.payment ?? appointment.payment;
    const pendingPayment = payment && payment.status === "PENDING";
    const confirmationUrl = appointment.confirmation_url
      ? fullConfirmationUrl(appointment.confirmation_url)
      : "";
    const deposit = formatPrice(appointment.deposit_amount);

    return (
      <main className="public-shell" style={themeStyle}>
        <div className="public-card">
          <div className="brand">
            <div className="brand-mark">M</div>
            <div>
              <div className="brand-name">{context.tenant_name}</div>
              <div className="brand-tag">{t("clinic.brandTag")}</div>
            </div>
          </div>

          <div className="public-success-mark" aria-hidden="true">
            ✓
          </div>
          <h1>{t("clinic.bookingSuccessTitle")}</h1>
          <p className="subtitle">
            {pendingPayment || status === "PENDING_DEPOSIT"
              ? t("public.reservedDeposit")
              : t("public.reservedSuccess")}
          </p>

          <dl className="public-summary">
            <div>
              <dt>{t("public.service")}</dt>
              <dd>{appointment.service_name}</dd>
            </div>
            <div>
              <dt>{t("public.professional")}</dt>
              <dd>{appointment.collaborator_name}</dd>
            </div>
            <div>
              <dt>{t("public.date")}</dt>
              <dd>{formatIsoDate(appointment.starts_at)}</dd>
            </div>
            <div>
              <dt>{t("public.time")}</dt>
              <dd>
                {formatTime(appointment.starts_at)}–
                {formatTime(appointment.ends_at)}
              </dd>
            </div>
            <div>
              <dt>{t("public.status")}</dt>
              <dd>{statusLabel(status)}</dd>
            </div>
            {deposit ? (
              <div>
                <dt>{t("public.deposit")}</dt>
                <dd>{deposit}</dd>
              </div>
            ) : null}
          </dl>

          {appointment.used_subscription ? (
            <p className="public-note">{t("public.quotaUsed")}</p>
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
                    disabled={paymentBusy}
                  >
                    {paymentBusy
                      ? t("public.confirming")
                      : t("public.simulatePix")}
                  </button>
                  <p className="public-note">{t("public.demoNote")}</p>
                </>
              ) : (
                <p className="public-note">{t("public.mpWaiting")}</p>
              )}
            </section>
          ) : payment && payment.status === "PAID" ? (
            <p className="public-notice">{t("clinic.paymentPaid")}</p>
          ) : null}

          {formError ? (
            <p className="error" role="alert">
              {formError}
            </p>
          ) : null}

          {confirmationUrl ? (
            <div className="clinic-link-box">
              <span className="clinic-link-label">
                {t("clinic.confirmationLink")}
              </span>
              <code>{confirmationUrl}</code>
              <div className="clinic-link-actions">
                <button
                  className="button button-ghost button-small"
                  type="button"
                  onClick={() => void handleCopyLink()}
                >
                  {copiedLink ? t("clinic.linkCopied") : t("clinic.copyLink")}
                </button>
                <a
                  className="button button-small"
                  href={appointment.confirmation_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {t("clinic.openLink")}
                </a>
              </div>
            </div>
          ) : null}

          <InstallPrompt slug={slug} variant="booking" />

          <div className="clinic-success-actions">
            <div className="clinic-success-links">
              <Link
                className="button button-ghost"
                href={clinicHomePath(slug)}
              >
                {t("clinic.backToClinic")}
              </Link>
            </div>
            <button
              className="button"
              type="button"
              onClick={resetBooking}
            >
              {t("public.newBooking")}
            </button>
          </div>
        </div>
      </main>
    );
  }

  return (
    <main className="public-shell" style={themeStyle}>
      <div className="public-card">
        <Link className="clinic-back-link" href={clinicHomePath(slug)}>
          ← {t("clinic.backToClinic")}
        </Link>

        <div className="brand">
          <div className="brand-mark">M</div>
          <div>
            <div className="brand-name">{context.tenant_name}</div>
            <div className="brand-tag">{t("clinic.brandTag")}</div>
          </div>
        </div>

        <h1>{t("clinic.bookingTitle")}</h1>
        <p className="subtitle">{t("clinic.bookingSubtitle")}</p>

        {!hasOptions ? (
          <p className="public-empty">{t("clinic.bookingNoServices")}</p>
        ) : (
          <form onSubmit={handleSubmit}>
            <div className="clinic-wizard-head">
              <span className="clinic-wizard-progress">
                {t("clinic.bookingStepOf", {
                  current: step,
                  total: BOOKING_WIZARD_TOTAL_STEPS,
                })}
              </span>
              {step > 1 ? (
                <div className="clinic-wizard-summary">
                  {service ? <strong>{service.name}</strong> : null}
                  {step >= 3 ? (
                    <span>
                      {professional
                        ? professional.full_name
                        : t("public.anyProfessional")}
                      {step >= 4
                        ? ` · ${formatDateLabel(date)}${
                            selectedSlot ? ` · ${selectedSlot}` : ""
                          }`
                        : ""}
                    </span>
                  ) : null}
                </div>
              ) : null}
            </div>

            {step === 1 ? (
              <section className="public-step">
                <h2>{t("public.stepService")}</h2>
                <div className="public-options">
                  {context.services.map((item) => {
                    const price = formatPrice(item.price);
                    return (
                      <button
                        key={item.id}
                        className={`public-option ${
                          serviceId === item.id ? "active" : ""
                        }`}
                        type="button"
                        onClick={() => {
                          setServiceId(item.id);
                          setSelectedSlot("");
                          advanceStep(2);
                        }}
                      >
                        <strong>{item.name}</strong>
                        <span>
                          {item.duration_minutes} min
                          {price ? ` · ${price}` : ""}
                          {context.services.length === 1 ? (
                            <em className="public-option-badge">
                              {t("public.onlyAvailable")}
                            </em>
                          ) : null}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>
            ) : null}

            {step === 2 ? (
              <section className="public-step">
                <h2>{t("public.stepProfessional")}</h2>
                {context.professionals.length > 1 ? (
                  <>
                    <div className="public-options public-options-row">
                      <button
                        className={`public-option ${
                          professionalId === ANY_PROFESSIONAL ? "active" : ""
                        }`}
                        type="button"
                        onClick={() => {
                          setProfessionalId(ANY_PROFESSIONAL);
                          setSelectedSlot("");
                          advanceStep(3);
                        }}
                      >
                        <strong>{t("public.anyProfessional")}</strong>
                        <span>{t("public.anyProfessionalHint")}</span>
                      </button>
                      {context.professionals.map((item) => (
                        <button
                          key={item.id}
                          className={`public-option ${
                            professionalId === item.id ? "active" : ""
                          }`}
                          type="button"
                          onClick={() => {
                            setProfessionalId(item.id);
                            setSelectedSlot("");
                            advanceStep(3);
                          }}
                        >
                          <strong>{item.full_name}</strong>
                        </button>
                      ))}
                    </div>
                    {professionalId === ANY_PROFESSIONAL ? (
                      <p className="public-note">
                        {t("public.anyProfessionalNote")}
                      </p>
                    ) : null}
                  </>
                ) : context.professionals.length === 1 ? (
                  <button
                    className={`public-option ${
                      professionalId === context.professionals[0].id
                        ? "active"
                        : ""
                    }`}
                    type="button"
                    onClick={() => {
                      setProfessionalId(context.professionals[0].id);
                      setSelectedSlot("");
                      advanceStep(3);
                    }}
                  >
                    <strong>{context.professionals[0].full_name}</strong>
                    <span>{t("public.onlyAvailable")}</span>
                  </button>
                ) : null}
              </section>
            ) : null}

            {step === 3 ? (
              <section className="public-step">
                <h2>{t("public.stepDateTime")}</h2>
                <div className="public-datebar">
                  <button
                    className="button button-ghost button-small"
                    type="button"
                    onClick={() => setDate(shiftDate(date, -1))}
                    disabled={!date || date <= todayInTenant()}
                    aria-label={t("public.date")}
                  >
                    ←
                  </button>
                  <input
                    aria-label={t("public.date")}
                    type="date"
                    value={date}
                    min={todayInTenant()}
                    onChange={(event) => {
                      if (!event.target.value) return;
                      setDate(event.target.value);
                      setSelectedSlot("");
                    }}
                  />
                  <button
                    className="button button-ghost button-small"
                    type="button"
                    onClick={() => setDate(shiftDate(date, 1))}
                    disabled={!date}
                    aria-label={t("public.date")}
                  >
                    →
                  </button>
                </div>
                <p className="public-date-label">
                  {date ? formatDateLabel(date) : t("public.chooseDate")}
                </p>

                {slotsError ? (
                  <p className="error" role="alert">
                    {slotsError}
                  </p>
                ) : loadingSlots ? (
                  <p className="public-empty">{t("public.loadingSlots")}</p>
                ) : slots.length === 0 ? (
                  <p className="public-empty">{t("public.noSlots")}</p>
                ) : (
                  <div className="slot-grid">
                    {slots.map((slot) => (
                      <button
                        key={slot}
                        className={`slot ${
                          selectedSlot === slot ? "active" : ""
                        }`}
                        type="button"
                        onClick={() => {
                          setSelectedSlot(slot);
                          advanceStep(4);
                        }}
                      >
                        {slot}
                      </button>
                    ))}
                  </div>
                )}
              </section>
            ) : null}

            {step === 4 ? (
              <>
                <section className="public-step">
                  <h2>{t("public.stepDetails")}</h2>
                  <div className="field">
                    <label htmlFor="guest-full-name">
                      {t("public.fullName")}
                    </label>
                    <input
                      id="guest-full-name"
                      value={fullName}
                      onChange={(event) => setFullName(event.target.value)}
                      placeholder={t("public.fullNamePlaceholder")}
                      maxLength={255}
                      autoComplete="name"
                      required
                    />
                  </div>
                  <div className="field">
                    <label htmlFor="guest-phone">{t("clinic.phone")}</label>
                    <input
                      id="guest-phone"
                      type="tel"
                      inputMode="tel"
                      autoComplete="tel"
                      value={phone}
                      onChange={(event) => setPhone(event.target.value)}
                      placeholder={t("clinic.phonePlaceholder")}
                      maxLength={20}
                      required
                    />
                  </div>
                  <label className="clinic-consent">
                    <input
                      type="checkbox"
                      checked={consent}
                      onChange={(event) => setConsent(event.target.checked)}
                      required
                    />
                    <span>{t("clinic.consentLabel")}</span>
                  </label>
                  <p className="clinic-lgpd-note">{t("clinic.lgpdNote")}</p>
                </section>

                {service ? (
                  <div className="public-resume">
                    <strong>{service.name}</strong>
                    <span>
                      {professional
                        ? professional.full_name
                        : t("public.anyProfessional")}{" "}
                      · {formatDateLabel(date)}
                      {selectedSlot ? ` · ${selectedSlot}` : ""}
                    </span>
                  </div>
                ) : null}

                {formError ? (
                  <p className="error" role="alert">
                    {formError}
                  </p>
                ) : null}
              </>
            ) : null}

            {step > 1 ? (
              <div className="clinic-wizard-actions">
                <button
                  className="button button-ghost"
                  type="button"
                  onClick={goBackStep}
                >
                  ← {t("common.back")}
                </button>
                {step === 4 ? (
                  <button
                    className="button"
                    type="submit"
                    disabled={submitting}
                  >
                    {submitting
                      ? t("public.reserving")
                      : t("public.confirmBooking")}
                  </button>
                ) : null}
              </div>
            ) : null}
          </form>
        )}

      </div>
    </main>
  );
}
