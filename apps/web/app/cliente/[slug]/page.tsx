"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { SavedBookingCard } from "@/components/clinic/saved-booking-card";
import {
  ClinicErrorCard,
  ClinicLoadingCard,
  ClinicNotFoundCard,
} from "@/components/clinic/clinic-status-card";
import { useClinicIdentity } from "@/components/clinic/use-clinic-identity";
import { useI18n } from "@/components/i18n-provider";
import { BookingInstallDialog } from "@/components/pwa/booking-install-dialog";
import { InstallPrompt } from "@/components/pwa/install-prompt";
import { ApiError, getPublicInfo, type PublicTenantInfo } from "@/lib/api";
import { isStandaloneDisplayMode } from "@/lib/pwa";
import {
  buildMagicPublicPath,
  clinicBookingPath,
  clinicChatPath,
  normalizeClinicSlug,
  parseMagicToken,
} from "@/lib/public";

export default function ClinicHomePage() {
  const params = useParams<{ slug: string }>();
  const router = useRouter();
  const rawSlug = Array.isArray(params.slug) ? params.slug[0] : params.slug;
  const slug = useMemo(() => normalizeClinicSlug(rawSlug), [rawSlug]);
  const { t } = useI18n();
  const tRef = useRef(t);
  const [info, setInfo] = useState<PublicTenantInfo | null>(null);
  const [loading, setLoading] = useState(true);
  const [notFound, setNotFound] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [magicPath, setMagicPath] = useState<string | null>(null);
  const [installGateOpen, setInstallGateOpen] = useState(false);
  const themeStyle = useClinicIdentity(info);

  const closeInstallGate = useCallback(() => {
    setInstallGateOpen(false);
  }, []);

  const continueToBooking = useCallback(() => {
    setInstallGateOpen(false);
    if (slug) router.push(clinicBookingPath(slug));
  }, [router, slug]);

  const handleBookingClick = useCallback(() => {
    if (!slug) return;
    if (isStandaloneDisplayMode()) {
      router.push(clinicBookingPath(slug));
      return;
    }
    setInstallGateOpen(true);
  }, [router, slug]);

  useEffect(() => {
    tRef.current = t;
  }, [t]);

  useEffect(() => {
    if (!rawSlug) return;
    const magic = parseMagicToken(window.location.search);
    if (!magic) return;
    const target = buildMagicPublicPath(rawSlug, magic);
    setMagicPath(target);
    window.location.replace(target);
  }, [rawSlug]);

  useEffect(() => {
    if (magicPath) return;
    if (typeof window !== "undefined" && parseMagicToken(window.location.search)) {
      return;
    }
    if (!rawSlug || !slug) {
      setNotFound(true);
      setLoading(false);
      return;
    }

    let active = true;
    setLoading(true);
    setError(null);
    setNotFound(false);
    getPublicInfo(slug)
      .then((data) => {
        if (active) setInfo(data);
      })
      .catch((err) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setNotFound(true);
        } else {
          setError(tRef.current("clinic.loadErrorFallback"));
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [magicPath, rawSlug, reloadKey, slug]);

  if (magicPath) {
    return (
      <main className="public-shell clinic-home-shell">
        <div className="public-card public-card-narrow clinic-status-card">
          <div className="brand">
            <div className="brand-mark">M</div>
            <div>
              <div className="brand-name">Major Studio</div>
              <div className="brand-tag">{t("clinic.brandTag")}</div>
            </div>
          </div>
          <h1>{t("clinic.redirectingMagic")}</h1>
          <p className="subtitle">{t("clinic.continueMagic")}</p>
          <a className="button" href={magicPath}>
            {t("clinic.continueMagic")}
          </a>
        </div>
      </main>
    );
  }

  if (loading) {
    return <ClinicLoadingCard message={t("clinic.loading")} />;
  }

  if (notFound) {
    return <ClinicNotFoundCard />;
  }

  if (!info || !slug) {
    return (
      <ClinicErrorCard
        message={error ?? t("clinic.loadErrorFallback")}
        onRetry={() => setReloadKey((value) => value + 1)}
      />
    );
  }

  const bookingEnabled = info.booking_enabled !== false;
  const chatEnabled = info.chat_enabled !== false;

  return (
    <main className="public-shell clinic-home-shell" style={themeStyle}>
      <div className="public-card clinic-home-card">
        <div className="brand clinic-brand">
          <div className="brand-mark">M</div>
          <div>
            <div className="brand-name">{info.tenant_name}</div>
            <div className="brand-tag">{t("clinic.brandTag")}</div>
          </div>
        </div>

        <div className="clinic-hero">
          <h1>{t("clinic.heroTitle")}</h1>
          <p className="subtitle">{t("clinic.heroSubtitle")}</p>
        </div>

        <SavedBookingCard slug={slug} />

        <div className="clinic-choice-grid">
          {bookingEnabled ? (
            <button
              type="button"
              className="clinic-choice clinic-choice-button"
              onClick={handleBookingClick}
            >
              <span className="clinic-choice-icon" aria-hidden="true">
                📅
              </span>
              <span className="clinic-choice-copy">
                <strong>{t("clinic.bookOptionTitle")}</strong>
                <span>{t("clinic.bookOptionDescription")}</span>
              </span>
              <span className="clinic-choice-arrow" aria-hidden="true">
                →
              </span>
            </button>
          ) : (
            <div
              className="clinic-choice clinic-choice-disabled"
              aria-disabled="true"
            >
              <span className="clinic-choice-icon" aria-hidden="true">
                📅
              </span>
              <span className="clinic-choice-copy">
                <strong>{t("clinic.bookOptionTitle")}</strong>
                <span>{t("clinic.bookingDisabled")}</span>
                <span className="clinic-choice-badge">
                  {t("clinic.optionUnavailable")}
                </span>
              </span>
            </div>
          )}

          {chatEnabled ? (
            <Link className="clinic-choice" href={clinicChatPath(slug)}>
              <span className="clinic-choice-icon" aria-hidden="true">
                💬
              </span>
              <span className="clinic-choice-copy">
                <strong>{t("clinic.chatOptionTitle")}</strong>
                <span>{t("clinic.chatOptionDescription")}</span>
              </span>
              <span className="clinic-choice-arrow" aria-hidden="true">
                →
              </span>
            </Link>
          ) : (
            <div
              className="clinic-choice clinic-choice-disabled"
              aria-disabled="true"
            >
              <span className="clinic-choice-icon" aria-hidden="true">
                💬
              </span>
              <span className="clinic-choice-copy">
                <strong>{t("clinic.chatOptionTitle")}</strong>
                <span>{t("clinic.chatDisabled")}</span>
                <span className="clinic-choice-badge">
                  {t("clinic.optionUnavailable")}
                </span>
              </span>
            </div>
          )}
        </div>

        <InstallPrompt slug={slug} />

        <p className="public-note">{t("clinic.footerNote")}</p>
      </div>

      <BookingInstallDialog
        open={installGateOpen}
        onClose={closeInstallGate}
        onContinue={continueToBooking}
      />
    </main>
  );
}
