"use client";

import {
  useCallback,
  useEffect,
  useMemo,
  useState,
  type FormEvent,
  type SyntheticEvent,
} from "react";

import { useI18n } from "@/components/i18n-provider";
import { SystemStepUpDialog } from "@/components/system/step-up-dialog";
import {
  formatDateOnly,
  formatIsoDate,
  todayInTenant,
} from "@/lib/agenda";
import {
  BUSINESS_PROFILES,
  profileOption,
  type BusinessProfile,
} from "@/lib/profiles";
import {
  SYSTEM_STEP_UP_ACTIONS,
  blockSystemTenant,
  cancelSystemTenant,
  createSystemMercadoPagoPix,
  createSystemMercadoPagoPreapproval,
  getSystemMercadoPagoCharge,
  getSystemMercadoPagoStatus,
  getSystemPayments,
  reactivateSystemTenant,
  recordSystemPayment,
  unblockSystemTenant,
  updateSystemBilling,
  updateSystemProfile,
  type SystemBillingEffectiveStatus,
  type SystemBillingUpdateInput,
  type SystemMercadoPagoCharge,
  type SystemMercadoPagoPreapproval,
  type SystemMercadoPagoStatus,
  type SystemPayment,
  type SystemPaymentInput,
  type SystemPaymentMethod,
  type SystemStepUpAction,
  type SystemTenant,
} from "@/lib/system-api";
import {
  SYSTEM_PAYMENT_METHODS,
  addDaysToIsoDate,
  billingStatusLabelKey,
  billingStatusPillClass,
  formatBrl,
  isBillingBlocked,
  isBillingCanceled,
  moneyToDecimalInput,
  parseBillingNumber,
  parseIsoDateInput,
  parseMoneyInput,
  parsePositiveMoneyInput,
  paymentMethodLabelKey,
} from "@/lib/system-billing";

type SystemTenantCardProps = {
  tenant: SystemTenant;
  effectiveStatus?: SystemBillingEffectiveStatus;
  onTenantUpdated: (tenant: SystemTenant) => void;
  onReloadTenants: () => Promise<void>;
  onNotice: (message: string | null) => void;
  onError: (message: string | null) => void;
};

type PendingAction =
  | "profile"
  | "billing"
  | "payment"
  | "mp_pix"
  | "mp_preapproval"
  | "block"
  | "unblock"
  | "cancel"
  | "reactivate"
  | null;

type StepUpIntent = {
  action: SystemStepUpAction;
  run: (stepUpToken: string) => Promise<void>;
};

function formatDateValue(value: string): string {
  try {
    return /^\d{4}-\d{2}-\d{2}$/.test(value)
      ? formatDateOnly(value)
      : formatIsoDate(value);
  } catch {
    return value;
  }
}

export function SystemTenantCard({
  tenant,
  effectiveStatus,
  onTenantUpdated,
  onReloadTenants,
  onNotice,
  onError,
}: SystemTenantCardProps) {
  const { t } = useI18n();
  const { billing } = tenant;
  const status = effectiveStatus ?? billing.status;

  const [pending, setPending] = useState<PendingAction>(null);
  const [stepUpIntent, setStepUpIntent] = useState<StepUpIntent | null>(null);
  const [profileDraft, setProfileDraft] = useState<BusinessProfile>(
    tenant.business_profile,
  );

  const [planName, setPlanName] = useState(billing.plan_name);
  const [monthlyPrice, setMonthlyPrice] = useState(() =>
    moneyToDecimalInput(billing.monthly_price),
  );
  const [dueDay, setDueDay] = useState(String(billing.due_day));
  const [closingDay, setClosingDay] = useState(
    billing.closing_day ? String(billing.closing_day) : "",
  );
  const [graceDays, setGraceDays] = useState(String(billing.grace_days));
  const [paidUntil, setPaidUntil] = useState(billing.paid_until ?? "");
  const [contractStartedOn, setContractStartedOn] = useState(
    billing.contract_started_on ?? "",
  );
  const [contractEndsOn, setContractEndsOn] = useState(
    billing.contract_ends_on ?? "",
  );

  const [paymentAmount, setPaymentAmount] = useState("");
  const [paymentDate, setPaymentDate] = useState("");
  const [paymentPaidUntil, setPaymentPaidUntil] = useState("");
  const [paymentMethod, setPaymentMethod] =
    useState<SystemPaymentMethod>("PIX");
  const [paymentReference, setPaymentReference] = useState("");
  const [paymentNotes, setPaymentNotes] = useState("");

  const [blockReason, setBlockReason] = useState("");
  const [cancelReason, setCancelReason] = useState("");
  const [unblockUntil, setUnblockUntil] = useState(
    () => addDaysToIsoDate(todayInTenant(), 7) ?? "",
  );

  const [payments, setPayments] = useState<SystemPayment[] | null>(null);
  const [paymentsLoading, setPaymentsLoading] = useState(false);
  const [paymentsError, setPaymentsError] = useState<string | null>(null);

  const [mpStatus, setMpStatus] = useState<SystemMercadoPagoStatus | null>(
    null,
  );
  const [mpStatusLoading, setMpStatusLoading] = useState(false);
  const [mpError, setMpError] = useState<string | null>(null);
  const [mpPix, setMpPix] = useState<SystemMercadoPagoCharge | null>(null);
  const [mpPreapproval, setMpPreapproval] =
    useState<SystemMercadoPagoPreapproval | null>(null);
  const [mpPayerEmail, setMpPayerEmail] = useState("");

  useEffect(() => {
    setProfileDraft(tenant.business_profile);
  }, [tenant.business_profile]);

  const {
    plan_name: serverPlanName,
    monthly_price: serverMonthlyPrice,
    due_day: serverDueDay,
    closing_day: serverClosingDay,
    grace_days: serverGraceDays,
    paid_until: serverPaidUntil,
    contract_started_on: serverContractStartedOn,
    contract_ends_on: serverContractEndsOn,
  } = billing;

  useEffect(() => {
    setPlanName(serverPlanName);
    setMonthlyPrice(moneyToDecimalInput(serverMonthlyPrice));
    setDueDay(String(serverDueDay));
    setClosingDay(serverClosingDay ? String(serverClosingDay) : "");
    setGraceDays(String(serverGraceDays));
    setPaidUntil(serverPaidUntil ?? "");
    setContractStartedOn(serverContractStartedOn ?? "");
    setContractEndsOn(serverContractEndsOn ?? "");
  }, [
    serverPlanName,
    serverMonthlyPrice,
    serverDueDay,
    serverClosingDay,
    serverGraceDays,
    serverPaidUntil,
    serverContractStartedOn,
    serverContractEndsOn,
  ]);

  useEffect(() => {
    setPaymentDate((current) => current || todayInTenant());
  }, []);

  const selectedProfile = useMemo(
    () => profileOption(profileDraft),
    [profileDraft],
  );

  const busy = pending !== null;
  const blocked = isBillingBlocked(status);
  const canceled = isBillingCanceled(status);
  const inactive = !tenant.is_active && !blocked && !canceled;
  const canUnblock = blocked;
  const canReactivate = canceled || inactive;

  const loadPayments = useCallback(
    async (force = false) => {
      if (!force && payments !== null) return;
      setPaymentsLoading(true);
      setPaymentsError(null);
      try {
        const data = await getSystemPayments(tenant.id);
        setPayments(data);
      } catch (err) {
        setPaymentsError(
          err instanceof Error
            ? err.message
            : t("system.billing.paymentsLoadError"),
        );
      } finally {
        setPaymentsLoading(false);
      }
    },
    [payments, t, tenant.id],
  );

  function handlePaymentsToggle(
    event: SyntheticEvent<HTMLDetailsElement>,
  ) {
    if (event.currentTarget.open && payments === null && !paymentsLoading) {
      void loadPayments();
    }
  }

  const loadMercadoPagoStatus = useCallback(
    async (force = false) => {
      if (!force && mpStatus !== null) return;
      setMpStatusLoading(true);
      setMpError(null);
      try {
        setMpStatus(await getSystemMercadoPagoStatus());
      } catch (err) {
        setMpError(
          err instanceof Error ? err.message : t("system.mp.loadError"),
        );
      } finally {
        setMpStatusLoading(false);
      }
    },
    [mpStatus, t],
  );

  function handleMercadoPagoToggle(
    event: SyntheticEvent<HTMLDetailsElement>,
  ) {
    if (
      event.currentTarget.open &&
      mpStatus === null &&
      !mpStatusLoading
    ) {
      void loadMercadoPagoStatus();
    }
  }

  const mpPixId = mpPix?.id;
  const mpPixStatus = mpPix?.status;

  useEffect(() => {
    if (!mpPixId || mpPixStatus !== "PENDING") return;
    let active = true;
    const timer = window.setInterval(() => {
      getSystemMercadoPagoCharge(tenant.id, mpPixId)
        .then((updated) => {
          if (!active) return;
          setMpPix(updated);
          if (updated.status === "PAID") {
            onNotice(t("system.mp.pixPaid", { name: tenant.name }));
            void onReloadTenants();
          }
        })
        .catch(() => {
          // Erro transitório de polling; tenta novamente no próximo ciclo.
        });
    }, 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [
    mpPixId,
    mpPixStatus,
    onNotice,
    onReloadTenants,
    t,
    tenant.id,
    tenant.name,
  ]);

  function handleMercadoPagoPix(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.recordPayment, async (token) => {
      setPending("mp_pix");
      setMpError(null);
      try {
        const charge = await createSystemMercadoPagoPix(tenant.id, token);
        setMpPix(charge);
        onNotice(t("system.mp.pixCreated", { name: tenant.name }));
      } catch (err) {
        const message =
          err instanceof Error ? err.message : t("system.mp.pixError");
        setMpError(message);
        onError(message);
      } finally {
        setPending(null);
      }
    });
  }

  function handleMercadoPagoPreapproval(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const email = mpPayerEmail.trim();
    if (!email) {
      onError(t("system.mp.emailRequired"));
      return;
    }
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.recordPayment, async (token) => {
      setPending("mp_preapproval");
      setMpError(null);
      try {
        const record = await createSystemMercadoPagoPreapproval(
          tenant.id,
          email,
          token,
        );
        setMpPreapproval(record);
        onNotice(t("system.mp.preapprovalCreated", { name: tenant.name }));
      } catch (err) {
        const message =
          err instanceof Error
            ? err.message
            : t("system.mp.preapprovalError");
        setMpError(message);
        onError(message);
      } finally {
        setPending(null);
      }
    });
  }

  function requestStepUp(
    action: SystemStepUpAction,
    run: (stepUpToken: string) => Promise<void>,
  ) {
    if (busy) return;
    setStepUpIntent((current) => current ?? { action, run });
  }

  function handleStepUpCancel() {
    setStepUpIntent(null);
  }

  function handleStepUpConfirm(stepUpToken: string) {
    const intent = stepUpIntent;
    if (!intent) return;
    setStepUpIntent(null);
    void intent.run(stepUpToken);
  }

  function handleSaveProfile() {
    if (busy || profileDraft === tenant.business_profile) return;
    const nextProfile = profileDraft;
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.updateProfile, async (stepUpToken) => {
      setPending("profile");
      onError(null);
      onNotice(null);
      try {
        const updated = await updateSystemProfile(
          tenant.id,
          nextProfile,
          stepUpToken,
        );
        onTenantUpdated(updated);
        const option = profileOption(nextProfile);
        onNotice(
          t("system.profileUpdated", {
            name: tenant.name,
            profile: t(
              `signup.profile.${option.value}.label`,
              undefined,
              option.label,
            ),
          }),
        );
      } catch (err) {
        onError(
          err instanceof Error ? err.message : t("system.saveError"),
        );
      } finally {
        setPending(null);
      }
    });
  }

  function handleBillingSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    let billingInput: SystemBillingUpdateInput;
    try {
      const trimmedPlanName = planName.trim();
      const normalizedPrice = parseMoneyInput(monthlyPrice);
      if (normalizedPrice === null) {
        throw new Error(t("system.billing.invalidPrice"));
      }
      const parsedDueDay = parseBillingNumber(dueDay, 1, 31);
      if (parsedDueDay === null) {
        throw new Error(t("system.billing.invalidDueDay"));
      }
      const parsedGraceDays = parseBillingNumber(graceDays, 0, 120);
      if (parsedGraceDays === null) {
        throw new Error(t("system.billing.invalidGraceDays"));
      }
      let normalizedPaidUntil: string | null = null;
      if (paidUntil.trim()) {
        normalizedPaidUntil = parseIsoDateInput(paidUntil);
        if (normalizedPaidUntil === null) {
          throw new Error(t("system.billing.invalidDate"));
        }
      }
      let normalizedClosingDay: number | null = null;
      if (closingDay.trim()) {
        normalizedClosingDay = parseBillingNumber(closingDay, 1, 31);
        if (normalizedClosingDay === null) {
          throw new Error(t("system.billing.invalidClosingDay"));
        }
      }
      let normalizedContractStartedOn: string | null = null;
      if (contractStartedOn.trim()) {
        normalizedContractStartedOn = parseIsoDateInput(contractStartedOn);
        if (normalizedContractStartedOn === null) {
          throw new Error(t("system.billing.invalidDate"));
        }
      }
      let normalizedContractEndsOn: string | null = null;
      if (contractEndsOn.trim()) {
        normalizedContractEndsOn = parseIsoDateInput(contractEndsOn);
        if (normalizedContractEndsOn === null) {
          throw new Error(t("system.billing.invalidDate"));
        }
      }
      if (
        normalizedContractStartedOn &&
        normalizedContractEndsOn &&
        normalizedContractEndsOn < normalizedContractStartedOn
      ) {
        throw new Error(t("system.billing.invalidContractRange"));
      }

      billingInput = {
        plan_name: trimmedPlanName,
        monthly_price: normalizedPrice,
        due_day: parsedDueDay,
        grace_days: parsedGraceDays,
        paid_until: normalizedPaidUntil,
        closing_day: normalizedClosingDay,
        contract_started_on: normalizedContractStartedOn,
        contract_ends_on: normalizedContractEndsOn,
      };
    } catch (err) {
      onNotice(null);
      onError(
        err instanceof Error
          ? err.message
          : t("system.billing.billingSaveError"),
      );
      return;
    }

    requestStepUp(SYSTEM_STEP_UP_ACTIONS.updateBilling, async (stepUpToken) => {
      setPending("billing");
      onError(null);
      onNotice(null);
      try {
        const updated = await updateSystemBilling(
          tenant.id,
          billingInput,
          stepUpToken,
        );
        onTenantUpdated(updated);
        setPlanName(updated.billing.plan_name);
        setMonthlyPrice(moneyToDecimalInput(updated.billing.monthly_price));
        setDueDay(String(updated.billing.due_day));
        setClosingDay(
          updated.billing.closing_day
            ? String(updated.billing.closing_day)
            : "",
        );
        setGraceDays(String(updated.billing.grace_days));
        setPaidUntil(updated.billing.paid_until ?? "");
        setContractStartedOn(updated.billing.contract_started_on ?? "");
        setContractEndsOn(updated.billing.contract_ends_on ?? "");
        onNotice(
          t("system.billing.billingUpdated", { name: tenant.name }),
        );
      } catch (err) {
        onError(
          err instanceof Error
            ? err.message
            : t("system.billing.billingSaveError"),
        );
      } finally {
        setPending(null);
      }
    });
  }

  function handlePaymentSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    let paymentInput: SystemPaymentInput;
    try {
      const normalizedAmount = parsePositiveMoneyInput(paymentAmount);
      if (normalizedAmount === null) {
        throw new Error(t("system.billing.invalidAmount"));
      }
      const normalizedPaidAt = parseIsoDateInput(paymentDate);
      const normalizedPaidUntil = parseIsoDateInput(paymentPaidUntil);
      if (!normalizedPaidAt || !normalizedPaidUntil) {
        throw new Error(t("system.billing.requiredDates"));
      }
      paymentInput = {
        amount: normalizedAmount,
        paid_at: normalizedPaidAt,
        paid_until: normalizedPaidUntil,
        method: paymentMethod,
        reference: paymentReference.trim() || null,
        notes: paymentNotes.trim() || null,
      };
    } catch (err) {
      onNotice(null);
      onError(
        err instanceof Error ? err.message : t("system.billing.paymentError"),
      );
      return;
    }

    requestStepUp(
      SYSTEM_STEP_UP_ACTIONS.recordPayment,
      async (stepUpToken) => {
        setPending("payment");
        onError(null);
        onNotice(null);

        let payment: SystemPayment;
        try {
          payment = await recordSystemPayment(
            tenant.id,
            paymentInput,
            stepUpToken,
          );
        } catch (err) {
          onError(
            err instanceof Error
              ? err.message
              : t("system.billing.paymentError"),
          );
          setPending(null);
          return;
        }

        onNotice(
          t("system.billing.paymentSuccess", {
            name: tenant.name,
            amount: formatBrl(payment.amount),
          }),
        );
        setPaymentAmount("");
        setPaymentReference("");
        setPaymentNotes("");
        setPaymentPaidUntil("");
        setPaymentDate(todayInTenant());

        try {
          try {
            await onReloadTenants();
          } catch (err) {
            onError(
              err instanceof Error
                ? err.message
                : t("system.billing.reloadError"),
            );
          }
          await loadPayments(true);
        } finally {
          setPending(null);
        }
      },
    );
  }

  function handleBlock(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const reason = blockReason.trim();
    if (!reason) {
      onNotice(null);
      onError(t("system.billing.blockReasonRequired"));
      return;
    }
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.blockTenant, async (stepUpToken) => {
      setPending("block");
      onError(null);
      onNotice(null);
      try {
        const updated = await blockSystemTenant(
          tenant.id,
          reason,
          stepUpToken,
        );
        onTenantUpdated(updated);
        setBlockReason("");
        onNotice(t("system.billing.blockedNotice", { name: tenant.name }));
      } catch (err) {
        onError(
          err instanceof Error ? err.message : t("system.billing.actionError"),
        );
      } finally {
        setPending(null);
      }
    });
  }

  function parseOverrideUntil(): string | null {
    const raw = unblockUntil.trim();
    if (!raw) return null;
    const parsed = parseIsoDateInput(raw);
    if (!parsed) {
      throw new Error(t("system.billing.invalidDate"));
    }
    return parsed;
  }

  function handleUnblock() {
    if (busy) return;
    let overrideUntil: string | null;
    try {
      overrideUntil = parseOverrideUntil();
    } catch (err) {
      onNotice(null);
      onError(
        err instanceof Error ? err.message : t("system.billing.actionError"),
      );
      return;
    }
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.unblockTenant, async (stepUpToken) => {
      setPending("unblock");
      onError(null);
      onNotice(null);
      try {
        const updated = await unblockSystemTenant(
          tenant.id,
          overrideUntil,
          stepUpToken,
        );
        onTenantUpdated(updated);
        onNotice(t("system.billing.unblockedNotice", { name: tenant.name }));
      } catch (err) {
        onError(
          err instanceof Error ? err.message : t("system.billing.actionError"),
        );
      } finally {
        setPending(null);
      }
    });
  }

  function handleCancel(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    const reason = cancelReason.trim() || undefined;
    requestStepUp(SYSTEM_STEP_UP_ACTIONS.cancelTenant, async (stepUpToken) => {
      setPending("cancel");
      onError(null);
      onNotice(null);
      try {
        const updated = await cancelSystemTenant(
          tenant.id,
          reason,
          stepUpToken,
        );
        onTenantUpdated(updated);
        setCancelReason("");
        onNotice(t("system.billing.canceledNotice", { name: tenant.name }));
      } catch (err) {
        onError(
          err instanceof Error ? err.message : t("system.billing.actionError"),
        );
      } finally {
        setPending(null);
      }
    });
  }

  function handleReactivate() {
    if (busy) return;
    let overrideUntil: string | null;
    try {
      overrideUntil = parseOverrideUntil();
    } catch (err) {
      onNotice(null);
      onError(
        err instanceof Error ? err.message : t("system.billing.actionError"),
      );
      return;
    }
    requestStepUp(
      SYSTEM_STEP_UP_ACTIONS.reactivateTenant,
      async (stepUpToken) => {
        setPending("reactivate");
        onError(null);
        onNotice(null);
        try {
          const updated = await reactivateSystemTenant(
            tenant.id,
            overrideUntil,
            stepUpToken,
          );
          onTenantUpdated(updated);
          onNotice(t("system.billing.reactivatedNotice", { name: tenant.name }));
        } catch (err) {
          onError(
            err instanceof Error ? err.message : t("system.billing.actionError"),
          );
        } finally {
          setPending(null);
        }
      },
    );
  }

  return (
    <article className="panel system-tenant">
      <div className="panel-title">
        <div>
          <h2>{tenant.name}</h2>
          <span className="muted-small">
            {tenant.slug} ·{" "}
            {t(
              `system.taxRegime.${tenant.tax_regime}`,
              undefined,
              tenant.tax_regime,
            )}{" "}
            ·{" "}
            {t("system.createdAt", {
              date: formatIsoDate(tenant.created_at),
            })}
          </span>
        </div>
        <div className="system-tenant-status">
          <span className={billingStatusPillClass(status)}>
            {t(billingStatusLabelKey(status), undefined, status)}
          </span>
          {inactive ? (
            <span className="pill pill-blocked">
              {t("system.billing.inactive")}
            </span>
          ) : null}
        </div>
      </div>

      <div className="system-section">
        <h3 className="system-section-title">
          {t("system.profileSectionTitle")}
        </h3>
        <div className="field">
          <label htmlFor={`profile-${tenant.id}`}>
            {t("system.businessProfile")}
          </label>
          <select
            id={`profile-${tenant.id}`}
            value={profileDraft}
            onChange={(event) =>
              setProfileDraft(event.target.value as BusinessProfile)
            }
          >
            {BUSINESS_PROFILES.map((item) => (
              <option key={item.value} value={item.value}>
                {t(
                  `signup.profile.${item.value}.label`,
                  undefined,
                  item.label,
                )}
              </option>
            ))}
          </select>
        </div>

        <div className="system-profile-preview">
          <strong>
            {t(
              `signup.profile.${selectedProfile.value}.label`,
              undefined,
              selectedProfile.label,
            )}
          </strong>
          <p>
            {t(
              `signup.profile.${selectedProfile.value}.description`,
              undefined,
              selectedProfile.description,
            )}
          </p>
          <span
            className={`pill ${
              selectedProfile.medicalRecords ? "pill-active" : ""
            }`}
          >
            {selectedProfile.medicalRecords
              ? t("system.medicalRecordsEnabled")
              : t("system.noMedicalRecords")}
          </span>
        </div>

        <button
          className="button button-small"
          type="button"
          disabled={busy || profileDraft === tenant.business_profile}
          onClick={() => void handleSaveProfile()}
        >
          {pending === "profile"
            ? t("system.saving")
            : t("system.saveProfile")}
        </button>
      </div>

      <div className="system-section">
        <h3 className="system-section-title">
          {t("system.billing.summaryTitle")}
        </h3>

        <dl className="system-billing-summary">
          <div>
            <dt>{t("system.billing.plan")}</dt>
            <dd>
              {billing.plan_name.trim()
                ? billing.plan_name
                : t("system.billing.notConfigured")}
            </dd>
          </div>
          <div>
            <dt>{t("system.billing.monthlyPrice")}</dt>
            <dd>{formatBrl(billing.monthly_price)}</dd>
          </div>
          <div>
            <dt>{t("system.billing.dueDay")}</dt>
            <dd>{billing.due_day}</dd>
          </div>
          <div>
            <dt>{t("system.billing.closingDay")}</dt>
            <dd>
              {billing.closing_day
                ? billing.closing_day
                : t("system.billing.notInformed")}
            </dd>
          </div>
          <div>
            <dt>{t("system.billing.graceDays")}</dt>
            <dd>{billing.grace_days}</dd>
          </div>
          <div>
            <dt>{t("system.billing.paidUntil")}</dt>
            <dd>
              {billing.paid_until
                ? formatDateValue(billing.paid_until)
                : t("system.billing.paidUntilNone")}
            </dd>
          </div>
          <div>
            <dt>{t("system.billing.contractStartedOn")}</dt>
            <dd>
              {billing.contract_started_on
                ? formatDateValue(billing.contract_started_on)
                : t("system.billing.notInformed")}
            </dd>
          </div>
          <div>
            <dt>{t("system.billing.contractEndsOn")}</dt>
            <dd>
              {billing.contract_ends_on
                ? formatDateValue(billing.contract_ends_on)
                : t("system.billing.notInformed")}
            </dd>
          </div>
          {billing.access_override_until ? (
            <div>
              <dt>{t("system.billing.accessOverrideUntil")}</dt>
              <dd>{formatDateValue(billing.access_override_until)}</dd>
            </div>
          ) : null}
          {billing.blocked_reason || billing.blocked_at ? (
            <div className="system-billing-reason">
              <dt>{t("system.billing.blockedReason")}</dt>
              <dd>
                {billing.blocked_reason ?? "—"}
                {billing.blocked_at ? (
                  <span className="muted-small">
                    {" "}
                    ·{" "}
                    {t("system.billing.blockedAt", {
                      date: formatDateValue(billing.blocked_at),
                    })}
                  </span>
                ) : null}
              </dd>
            </div>
          ) : null}
        </dl>

        <details className="system-billing-details">
          <summary>{t("system.billing.editTitle")}</summary>
          <form className="system-billing-form" onSubmit={handleBillingSubmit}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor={`billing-plan-${tenant.id}`}>
                  {t("system.billing.planName")}
                </label>
                <input
                  id={`billing-plan-${tenant.id}`}
                  type="text"
                  value={planName}
                  onChange={(event) => setPlanName(event.target.value)}
                  placeholder={t("system.billing.planNamePlaceholder")}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-price-${tenant.id}`}>
                  {t("system.billing.monthlyPrice")}
                </label>
                <input
                  id={`billing-price-${tenant.id}`}
                  type="text"
                  inputMode="decimal"
                  value={monthlyPrice}
                  onChange={(event) => setMonthlyPrice(event.target.value)}
                  placeholder={t("system.billing.pricePlaceholder")}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-due-${tenant.id}`}>
                  {t("system.billing.dueDay")}
                </label>
                <input
                  id={`billing-due-${tenant.id}`}
                  type="number"
                  min={1}
                  max={31}
                  step={1}
                  value={dueDay}
                  onChange={(event) => setDueDay(event.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-closing-${tenant.id}`}>
                  {t("system.billing.closingDay")}
                </label>
                <input
                  id={`billing-closing-${tenant.id}`}
                  type="number"
                  min={1}
                  max={31}
                  step={1}
                  value={closingDay}
                  onChange={(event) => setClosingDay(event.target.value)}
                  placeholder={t("system.billing.closingDayPlaceholder")}
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-grace-${tenant.id}`}>
                  {t("system.billing.graceDays")}
                </label>
                <input
                  id={`billing-grace-${tenant.id}`}
                  type="number"
                  min={0}
                  max={120}
                  step={1}
                  value={graceDays}
                  onChange={(event) => setGraceDays(event.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-paid-${tenant.id}`}>
                  {t("system.billing.paidUntil")}
                </label>
                <input
                  id={`billing-paid-${tenant.id}`}
                  type="date"
                  value={paidUntil}
                  onChange={(event) => setPaidUntil(event.target.value)}
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-contract-start-${tenant.id}`}>
                  {t("system.billing.contractStartedOn")}
                </label>
                <input
                  id={`billing-contract-start-${tenant.id}`}
                  type="date"
                  value={contractStartedOn}
                  onChange={(event) =>
                    setContractStartedOn(event.target.value)
                  }
                />
              </div>
              <div className="field">
                <label htmlFor={`billing-contract-end-${tenant.id}`}>
                  {t("system.billing.contractEndsOn")}
                </label>
                <input
                  id={`billing-contract-end-${tenant.id}`}
                  type="date"
                  value={contractEndsOn}
                  onChange={(event) => setContractEndsOn(event.target.value)}
                />
              </div>
            </div>
            <button
              className="button button-small"
              type="submit"
              disabled={busy}
            >
              {pending === "billing"
                ? t("system.saving")
                : t("system.billing.saveBilling")}
            </button>
          </form>
        </details>

        <details className="system-billing-details">
          <summary>{t("system.billing.paymentTitle")}</summary>
          <form className="system-billing-form" onSubmit={handlePaymentSubmit}>
            <div className="form-grid">
              <div className="field">
                <label htmlFor={`payment-amount-${tenant.id}`}>
                  {t("system.billing.paymentAmount")}
                </label>
                <input
                  id={`payment-amount-${tenant.id}`}
                  type="text"
                  inputMode="decimal"
                  value={paymentAmount}
                  onChange={(event) => setPaymentAmount(event.target.value)}
                  placeholder={t("system.billing.pricePlaceholder")}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`payment-date-${tenant.id}`}>
                  {t("system.billing.paymentDate")}
                </label>
                <input
                  id={`payment-date-${tenant.id}`}
                  type="date"
                  value={paymentDate}
                  onChange={(event) => setPaymentDate(event.target.value)}
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`payment-paid-until-${tenant.id}`}>
                  {t("system.billing.paidUntil")}
                </label>
                <input
                  id={`payment-paid-until-${tenant.id}`}
                  type="date"
                  value={paymentPaidUntil}
                  onChange={(event) =>
                    setPaymentPaidUntil(event.target.value)
                  }
                  required
                />
              </div>
              <div className="field">
                <label htmlFor={`payment-method-${tenant.id}`}>
                  {t("system.billing.paymentMethod")}
                </label>
                <select
                  id={`payment-method-${tenant.id}`}
                  value={paymentMethod}
                  onChange={(event) =>
                    setPaymentMethod(
                      event.target.value as SystemPaymentMethod,
                    )
                  }
                >
                  {SYSTEM_PAYMENT_METHODS.map((method) => (
                    <option key={method} value={method}>
                      {t(paymentMethodLabelKey(method))}
                    </option>
                  ))}
                </select>
              </div>
              <div className="field">
                <label htmlFor={`payment-reference-${tenant.id}`}>
                  {t("system.billing.paymentReference")}
                </label>
                <input
                  id={`payment-reference-${tenant.id}`}
                  type="text"
                  value={paymentReference}
                  onChange={(event) =>
                    setPaymentReference(event.target.value)
                  }
                  placeholder={t(
                    "system.billing.paymentReferencePlaceholder",
                  )}
                />
              </div>
            </div>
            <div className="field">
              <label htmlFor={`payment-notes-${tenant.id}`}>
                {t("system.billing.paymentNotes")}
              </label>
              <textarea
                id={`payment-notes-${tenant.id}`}
                rows={2}
                value={paymentNotes}
                onChange={(event) => setPaymentNotes(event.target.value)}
                placeholder={t("system.billing.paymentNotesPlaceholder")}
              />
            </div>
            <button
              className="button button-small"
              type="submit"
              disabled={busy}
            >
              {pending === "payment"
                ? t("system.billing.paymentSubmitting")
                : t("system.billing.paymentSubmit")}
            </button>
          </form>
        </details>
      </div>

      <div className="system-section">
        <h3 className="system-section-title">
          {t("system.billing.accessTitle")}
        </h3>
        {canUnblock || canReactivate ? (
          <div className="system-access-override">
            <div className="field">
              <label htmlFor={`override-until-${tenant.id}`}>
                {t("system.billing.accessOverrideUntil")}
              </label>
              <input
                id={`override-until-${tenant.id}`}
                type="date"
                value={unblockUntil}
                onChange={(event) => setUnblockUntil(event.target.value)}
              />
            </div>
            <div className="system-billing-actions">
              {canUnblock ? (
                <button
                  className="button button-small"
                  type="button"
                  disabled={busy}
                  onClick={() => void handleUnblock()}
                >
                  {pending === "unblock"
                    ? t("system.billing.unblocking")
                    : t("system.billing.unblockAction")}
                </button>
              ) : null}
              {canReactivate ? (
                <button
                  className="button button-small"
                  type="button"
                  disabled={busy}
                  onClick={() => void handleReactivate()}
                >
                  {pending === "reactivate"
                    ? t("system.billing.reactivating")
                    : t("system.billing.reactivateAction")}
                </button>
              ) : null}
            </div>
          </div>
        ) : null}

        {!blocked && !canceled && tenant.is_active ? (
          <details className="system-billing-details">
            <summary>{t("system.billing.blockTitle")}</summary>
            <form className="system-action-form" onSubmit={handleBlock}>
              <div className="field">
                <label htmlFor={`block-reason-${tenant.id}`}>
                  {t("system.billing.blockedReason")}
                </label>
                <input
                  id={`block-reason-${tenant.id}`}
                  type="text"
                  value={blockReason}
                  onChange={(event) => setBlockReason(event.target.value)}
                  required
                />
              </div>
              <button
                className="button button-small button-danger"
                type="submit"
                disabled={busy}
              >
                {pending === "block"
                  ? t("system.billing.blocking")
                  : t("system.billing.blockAction")}
              </button>
            </form>
          </details>
        ) : null}

        {!canceled ? (
          <details className="system-billing-details">
            <summary>{t("system.billing.cancelTitle")}</summary>
            <form className="system-action-form" onSubmit={handleCancel}>
              <div className="field">
                <label htmlFor={`cancel-reason-${tenant.id}`}>
                  {t("system.billing.cancelReason")}
                </label>
                <input
                  id={`cancel-reason-${tenant.id}`}
                  type="text"
                  value={cancelReason}
                  onChange={(event) => setCancelReason(event.target.value)}
                />
              </div>
              <button
                className="button button-small button-danger"
                type="submit"
                disabled={busy}
              >
                {pending === "cancel"
                  ? t("system.billing.canceling")
                  : t("system.billing.cancelAction")}
              </button>
            </form>
          </details>
        ) : null}
      </div>

      <div className="system-section">
        <details
          className="system-billing-details"
          onToggle={handleMercadoPagoToggle}
        >
          <summary>{t("system.mp.title")}</summary>
          {mpStatusLoading ? (
            <p className="system-billing-note">
              {t("system.billing.paymentsLoading")}
            </p>
          ) : null}
          {mpError ? <p className="error">{mpError}</p> : null}
          {mpStatus && !mpStatus.configured ? (
            <p className="system-billing-note">
              {t("system.mp.notConfigured")}
            </p>
          ) : null}
          {mpStatus ? (
            <div className="system-mp-box">
              <p className="muted-small">
                {t("system.mp.webhook")}:{" "}
                <code className="system-mp-code">
                  {mpStatus.webhook_url}
                </code>
              </p>
              {mpStatus.pix_enabled ? (
                <form
                  className="system-action-form"
                  onSubmit={handleMercadoPagoPix}
                >
                  <p className="muted-small">{t("system.mp.pixHint")}</p>
                  <button
                    className="button button-small"
                    type="submit"
                    disabled={busy}
                  >
                    {pending === "mp_pix"
                      ? t("system.mp.pixCreating")
                      : t("system.mp.pixCreate")}
                  </button>
                </form>
              ) : null}
              {mpPix ? (
                <div className="system-mp-pix">
                  <div className="system-payment-head">
                    <strong>
                      {formatBrl(mpPix.amount)}
                    </strong>
                    <span
                      className={`pill ${
                        mpPix.status === "PAID" ? "pill-active" : ""
                      }`}
                    >
                      {t(
                        mpPix.status === "FAILED"
                          ? "system.mp.status.FAILED"
                          : `ops.payments.status.${mpPix.status}`,
                        undefined,
                        mpPix.status,
                      )}
                    </span>
                  </div>
                  {mpPix.status === "PENDING" ? (
                    <>
                      {mpPix.qr_code_data_uri ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img
                          className="system-mp-qr"
                          src={mpPix.qr_code_data_uri}
                          alt={t("system.mp.qrAlt")}
                        />
                      ) : null}
                      <code className="system-mp-code">
                        {mpPix.pix_copy_paste}
                      </code>
                      <p className="muted-small">
                        {t("system.mp.pixPending")}
                      </p>
                    </>
                  ) : null}
                </div>
              ) : null}
              {mpStatus.preapproval_enabled ? (
                <form
                  className="system-action-form"
                  onSubmit={handleMercadoPagoPreapproval}
                >
                  <p className="muted-small">
                    {t("system.mp.preapprovalHint")}
                  </p>
                  <div className="field">
                    <label htmlFor={`mp-email-${tenant.id}`}>
                      {t("system.mp.payerEmail")}
                    </label>
                    <input
                      id={`mp-email-${tenant.id}`}
                      type="email"
                      value={mpPayerEmail}
                      onChange={(event) =>
                        setMpPayerEmail(event.target.value)
                      }
                      placeholder={t("system.mp.payerEmailPlaceholder")}
                      required
                    />
                  </div>
                  <button
                    className="button button-small button-ghost"
                    type="submit"
                    disabled={busy}
                  >
                    {pending === "mp_preapproval"
                      ? t("system.mp.preapprovalCreating")
                      : t("system.mp.preapprovalCreate")}
                  </button>
                </form>
              ) : null}
              {mpPreapproval?.checkout_url ? (
                <div className="system-mp-pix">
                  <p className="muted-small">
                    {t("system.mp.preapprovalReady")}
                  </p>
                  <a
                    className="button button-small"
                    href={mpPreapproval.checkout_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {t("system.mp.openCheckout")}
                  </a>
                  <code className="system-mp-code">
                    {mpPreapproval.checkout_url}
                  </code>
                </div>
              ) : null}
            </div>
          ) : null}
        </details>
      </div>

      <div className="system-section">
        <details
          className="system-billing-details"
          onToggle={handlePaymentsToggle}
        >
          <summary>{t("system.billing.paymentsHistoryTitle")}</summary>
          {paymentsLoading ? (
            <p className="system-billing-note">
              {t("system.billing.paymentsLoading")}
            </p>
          ) : null}
          {!paymentsLoading && paymentsError ? (
            <div>
              <p className="error">{paymentsError}</p>
              <button
                className="button button-small button-ghost"
                type="button"
                onClick={() => void loadPayments(true)}
              >
                {t("system.billing.paymentsRetry")}
              </button>
            </div>
          ) : null}
          {!paymentsLoading &&
          !paymentsError &&
          payments !== null &&
          payments.length === 0 ? (
            <p className="system-billing-note">
              {t("system.billing.paymentsEmpty")}
            </p>
          ) : null}
          {payments && payments.length > 0 ? (
            <ul className="system-payment-list">
              {payments.map((payment) => {
                const periodStart = payment.period_start
                  ? formatDateValue(payment.period_start)
                  : null;
                const periodEnd = payment.period_end
                  ? formatDateValue(payment.period_end)
                  : null;
                return (
                  <li className="system-payment-item" key={payment.id}>
                    <div className="system-payment-head">
                      <span>{formatDateValue(payment.paid_at)}</span>
                      <span>{formatBrl(payment.amount)}</span>
                    </div>
                    <div className="system-payment-meta">
                      <span>
                        {t(
                          paymentMethodLabelKey(payment.method),
                          undefined,
                          payment.method,
                        )}
                      </span>
                      {payment.reference ? (
                        <span>
                          {t("system.billing.paymentReference")}:{" "}
                          {payment.reference}
                        </span>
                      ) : null}
                      {periodStart || periodEnd ? (
                        <span>
                          {t("system.billing.paymentPeriod")}:{" "}
                          {t("system.billing.paymentPeriodRange", {
                            start: periodStart ?? "—",
                            end: periodEnd ?? "—",
                          })}
                        </span>
                      ) : null}
                    </div>
                    {payment.notes ? (
                      <p className="system-payment-notes">
                        {payment.notes}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          ) : null}
        </details>
      </div>

      <SystemStepUpDialog
        open={stepUpIntent !== null}
        action={stepUpIntent?.action ?? null}
        tenantId={tenant.id}
        tenantName={tenant.name}
        onCancel={handleStepUpCancel}
        onConfirm={handleStepUpConfirm}
      />
    </article>
  );
}
