import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
  type ScrollViewInstance,
  type TextInputProps,
} from "react-native";

import { getServices, type Me, type Service } from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { formatPrice } from "../../format";
import { useI18n } from "../../I18nProvider";
import { hasCapability } from "../../profiles";
import { isManagerRole } from "../../tabs";
import { useTheme } from "../../ThemeProvider";
import {
  createPackage,
  createService as createCatalogService,
  deletePackage,
  deleteService as deleteCatalogService,
  getPackages,
  updatePackage,
  updateService as updateCatalogService,
} from "./api";
import {
  buildPackageCreatePayload,
  buildPackageUpdatePayload,
  buildServicePayload,
  commissionText,
  emptyPackageForm,
  emptyServiceForm,
  packageComposition,
  packageToFormValues,
  serviceToFormValues,
  type Package as CatalogPackage,
  type PackageFormValues,
  type ServiceFormValues,
} from "./helpers";
import {
  catalogMessage,
  type CatalogMessageKey,
} from "./messages";

function useCatalogText() {
  const { locale } = useI18n();
  return useCallback(
    (key: CatalogMessageKey, values?: Record<string, string | number>) =>
      catalogMessage(locale, key, values),
    [locale],
  );
}

function SelectChip({
  label,
  selected,
  disabled = false,
  onPress,
}: {
  label: string;
  selected: boolean;
  disabled?: boolean;
  onPress: () => void;
}) {
  const { colors, ui } = useTheme();
  return (
    <Pressable
      disabled={disabled}
      onPress={onPress}
      style={[
        ui.buttonGhost,
        {
          borderColor: selected ? colors.primary : colors.border,
          backgroundColor: selected ? colors.primarySoft : "transparent",
        },
        disabled ? ui.buttonDisabled : null,
      ]}
    >
      <Text
        style={[
          ui.buttonGhostText,
          selected ? { color: colors.primaryText } : null,
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

function StatusPill({
  active,
  activeLabel,
  inactiveLabel,
}: {
  active: boolean;
  activeLabel: string;
  inactiveLabel: string;
}) {
  const { colors } = useTheme();
  return (
    <Text
      style={{
        backgroundColor: active ? colors.successSoft : colors.neutralSoft,
        color: active ? colors.success : colors.muted,
        borderRadius: 999,
        paddingHorizontal: 8,
        paddingVertical: 3,
        fontSize: 10,
        fontWeight: "700",
        overflow: "hidden",
      }}
    >
      {active ? activeLabel : inactiveLabel}
    </Text>
  );
}

function FormField({
  label,
  value,
  onChangeText,
  multiline = false,
  ...rest
}: {
  label: string;
  value: string;
  onChangeText: (value: string) => void;
  multiline?: boolean;
} & Omit<
  TextInputProps,
  "style" | "value" | "onChangeText" | "placeholderTextColor"
>) {
  const { colors, ui } = useTheme();
  return (
    <View>
      <Text style={ui.label}>{label}</Text>
      <TextInput
        style={[
          ui.input,
          multiline ? { minHeight: 72, textAlignVertical: "top" } : null,
        ]}
        value={value}
        onChangeText={onChangeText}
        placeholderTextColor={colors.placeholder}
        multiline={multiline}
        {...rest}
      />
    </View>
  );
}

function RestrictedCatalog({
  title,
  backLabel,
  restrictedLabel,
  onBack,
}: {
  title: string;
  backLabel: string;
  restrictedLabel: string;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  return (
    <View style={ui.screen}>
      <ScrollView contentContainerStyle={ui.scroll}>
        <Pressable onPress={onBack} style={{ marginBottom: 12 }}>
          <Text
            style={{
              color: colors.primaryText,
              fontSize: 13,
              fontWeight: "700",
            }}
          >
            {backLabel}
          </Text>
        </Pressable>
        <Text style={ui.title}>{title}</Text>
        <Text style={[ui.empty, { marginTop: 12 }]}>{restrictedLabel}</Text>
      </ScrollView>
    </View>
  );
}

export function CatalogScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const t = useCatalogText();
  const scrollRef = useRef<ScrollViewInstance | null>(null);
  const allowed = isManagerRole(me.role);
  const packagesEnabled = hasCapability(me, "packages");

  const [selectedTab, setSelectedTab] = useState<"services" | "packages">(
    "services",
  );
  const [services, setServices] = useState<Service[]>([]);
  const [packages, setPackages] = useState<CatalogPackage[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const [serviceFormOpen, setServiceFormOpen] = useState(false);
  const [editingService, setEditingService] = useState<Service | null>(null);
  const [serviceForm, setServiceForm] =
    useState<ServiceFormValues>(emptyServiceForm);

  const [packageFormOpen, setPackageFormOpen] = useState(false);
  const [editingPackage, setEditingPackage] =
    useState<CatalogPackage | null>(null);
  const [packageForm, setPackageForm] =
    useState<PackageFormValues>(emptyPackageForm);

  const currentTab = packagesEnabled ? selectedTab : "services";

  const loadData = useCallback(
    async (isRefresh = false) => {
      if (!allowed) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const [serviceList, packageList] = await Promise.all([
          getServices(),
          packagesEnabled ? getPackages() : Promise.resolve<CatalogPackage[]>([]),
        ]);
        setServices(serviceList);
        setPackages(packageList);
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
        } else {
          setError(friendlyApiError(err, t("loadError")));
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [allowed, packagesEnabled, t],
  );

  useEffect(() => {
    // Carga inicial do catálogo e pacotes quando habilitados.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadData();
  }, [loadData]);

  const handleRequestError = useCallback(
    (
      err: unknown,
      fallbackKey: CatalogMessageKey,
      overrides: Partial<Record<number, string>> = {},
    ) => {
      if (isForbiddenError(err)) {
        setForbidden(true);
        setError(null);
        return;
      }
      setError(friendlyApiError(err, t(fallbackKey), overrides));
    },
    [t],
  );

  function scrollToTop() {
    scrollRef.current?.scrollTo({ y: 0, animated: true });
  }

  function switchTab(next: "services" | "packages") {
    setSelectedTab(next);
    setError(null);
    setNotice(null);
    setServiceFormOpen(false);
    setEditingService(null);
    setServiceForm(emptyServiceForm());
    setPackageFormOpen(false);
    setEditingPackage(null);
    setPackageForm(emptyPackageForm());
  }

  function openNewService() {
    setEditingService(null);
    setServiceForm(emptyServiceForm());
    setServiceFormOpen(true);
    setPackageFormOpen(false);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function startEditService(service: Service) {
    setEditingService(service);
    setServiceForm(serviceToFormValues(service));
    setServiceFormOpen(true);
    setPackageFormOpen(false);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function closeServiceForm() {
    setEditingService(null);
    setServiceForm(emptyServiceForm());
    setServiceFormOpen(false);
    setError(null);
  }

  function setServiceField<K extends keyof ServiceFormValues>(
    key: K,
    value: ServiceFormValues[K],
  ) {
    setServiceForm((current) => ({ ...current, [key]: value }));
  }

  async function handleSaveService() {
    const result = buildServicePayload(serviceForm);
    if (!result.ok) {
      setError(t(result.errorKey));
      setNotice(null);
      return;
    }
    setBusyKey("service-form");
    setError(null);
    setNotice(null);
    try {
      if (editingService) {
        await updateCatalogService(editingService.id, result.payload);
      } else {
        await createCatalogService(result.payload);
      }
      setServices(await getServices());
      setEditingService(null);
      setServiceForm(emptyServiceForm());
      setServiceFormOpen(false);
      setNotice(
        t(editingService ? "serviceUpdated" : "serviceCreated"),
      );
    } catch (err) {
      handleRequestError(err, "saveServiceError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleToggleService(service: Service) {
    setBusyKey(`toggle-service-${service.id}`);
    setError(null);
    setNotice(null);
    try {
      await updateCatalogService(service.id, { is_active: !service.is_active });
      setServices(await getServices());
      setNotice(t("serviceStatusUpdated"));
    } catch (err) {
      handleRequestError(err, "toggleServiceError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeleteService(service: Service) {
    setBusyKey(`delete-service-${service.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteCatalogService(service.id);
      if (editingService?.id === service.id) {
        setEditingService(null);
        setServiceForm(emptyServiceForm());
        setServiceFormOpen(false);
      }
      setServices(await getServices());
      setNotice(t("serviceDeleted"));
    } catch (err) {
      handleRequestError(err, "deleteServiceError", {
        409: t("inUseService"),
      });
    } finally {
      setBusyKey(null);
    }
  }

  function confirmDeleteService(service: Service) {
    Alert.alert(
      t("confirmDeleteServiceTitle"),
      t("confirmDeleteServiceMessage", { name: service.name }),
      [
        { text: t("cancelAction"), style: "cancel" },
        {
          text: t("confirmDeleteAction"),
          style: "destructive",
          onPress: () => void handleDeleteService(service),
        },
      ],
    );
  }

  function openNewPackage() {
    setEditingPackage(null);
    setPackageForm(emptyPackageForm());
    setPackageFormOpen(true);
    setServiceFormOpen(false);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function startEditPackage(pkg: CatalogPackage) {
    setEditingPackage(pkg);
    setPackageForm(packageToFormValues(pkg));
    setPackageFormOpen(true);
    setServiceFormOpen(false);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function closePackageForm() {
    setEditingPackage(null);
    setPackageForm(emptyPackageForm());
    setPackageFormOpen(false);
    setError(null);
  }

  function setPackageField<K extends keyof Omit<PackageFormValues, "items">>(
    key: K,
    value: PackageFormValues[K],
  ) {
    setPackageForm((current) => ({ ...current, [key]: value }));
  }

  function togglePackageService(serviceId: string) {
    setPackageForm((current) => {
      const items = { ...current.items };
      if (Object.prototype.hasOwnProperty.call(items, serviceId)) {
        delete items[serviceId];
      } else {
        items[serviceId] = "1";
      }
      return { ...current, items };
    });
  }

  function setPackageServiceQuantity(serviceId: string, quantity: string) {
    setPackageForm((current) => ({
      ...current,
      items: { ...current.items, [serviceId]: quantity },
    }));
  }

  async function handleSavePackage() {
    if (editingPackage) {
      const result = buildPackageUpdatePayload(packageForm);
      if (!result.ok) {
        setError(t(result.errorKey));
        setNotice(null);
        return;
      }
      setBusyKey("package-form");
      setError(null);
      setNotice(null);
      try {
        await updatePackage(editingPackage.id, result.payload);
        setPackages(await getPackages());
        setEditingPackage(null);
        setPackageForm(emptyPackageForm());
        setPackageFormOpen(false);
        setNotice(t("packageUpdated"));
      } catch (err) {
        handleRequestError(err, "savePackageError");
      } finally {
        setBusyKey(null);
      }
      return;
    }

    const result = buildPackageCreatePayload(packageForm);
    if (!result.ok) {
      setError(t(result.errorKey));
      setNotice(null);
      return;
    }
    setBusyKey("package-form");
    setError(null);
    setNotice(null);
    try {
      await createPackage(result.payload);
      setPackages(await getPackages());
      setEditingPackage(null);
      setPackageForm(emptyPackageForm());
      setPackageFormOpen(false);
      setNotice(t("packageCreated"));
    } catch (err) {
      handleRequestError(err, "savePackageError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleTogglePackage(pkg: CatalogPackage) {
    setBusyKey(`toggle-package-${pkg.id}`);
    setError(null);
    setNotice(null);
    try {
      await updatePackage(pkg.id, { is_active: !pkg.is_active });
      setPackages(await getPackages());
      setNotice(t("packageStatusUpdated"));
    } catch (err) {
      handleRequestError(err, "togglePackageError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeletePackage(pkg: CatalogPackage) {
    setBusyKey(`delete-package-${pkg.id}`);
    setError(null);
    setNotice(null);
    try {
      await deletePackage(pkg.id);
      if (editingPackage?.id === pkg.id) {
        setEditingPackage(null);
        setPackageForm(emptyPackageForm());
        setPackageFormOpen(false);
      }
      setPackages(await getPackages());
      setNotice(t("packageDeleted"));
    } catch (err) {
      handleRequestError(err, "deletePackageError", {
        409: t("inUsePackage"),
      });
    } finally {
      setBusyKey(null);
    }
  }

  function confirmDeletePackage(pkg: CatalogPackage) {
    Alert.alert(
      t("confirmDeletePackageTitle"),
      t("confirmDeletePackageMessage", { name: pkg.name }),
      [
        { text: t("cancelAction"), style: "cancel" },
        {
          text: t("confirmDeleteAction"),
          style: "destructive",
          onPress: () => void handleDeletePackage(pkg),
        },
      ],
    );
  }

  const sortedServices = useMemo(
    () => [...services].sort((a, b) => a.name.localeCompare(b.name)),
    [services],
  );
  const sortedPackages = useMemo(
    () => [...packages].sort((a, b) => a.name.localeCompare(b.name)),
    [packages],
  );

  if (!allowed || forbidden) {
    return (
      <RestrictedCatalog
        title={t("title")}
        backLabel={t("back")}
        restrictedLabel={t("restricted")}
        onBack={onBack}
      />
    );
  }

  const busy = busyKey !== null;

  return (
    <View style={ui.screen}>
      <ScrollView
        ref={scrollRef}
        contentContainerStyle={ui.scroll}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void loadData(true)}
            tintColor={colors.primaryText}
          />
        }
      >
        <Pressable onPress={onBack} style={{ marginBottom: 12 }}>
          <Text
            style={{
              color: colors.primaryText,
              fontSize: 13,
              fontWeight: "700",
            }}
          >
            {t("back")}
          </Text>
        </Pressable>

        <View style={ui.header}>
          <View style={{ flex: 1 }}>
            <Text style={ui.title}>{t("title")}</Text>
            <Text style={ui.subtitle}>{t("subtitle")}</Text>
          </View>
        </View>

        {packagesEnabled ? (
          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              gap: 8,
              marginBottom: 14,
            }}
          >
            <SelectChip
              label={t("tabServices")}
              selected={currentTab === "services"}
              onPress={() => switchTab("services")}
            />
            <SelectChip
              label={t("tabPackages")}
              selected={currentTab === "packages"}
              onPress={() => switchTab("packages")}
            />
          </View>
        ) : null}

        {error ? <Text style={ui.error}>{error}</Text> : null}
        {notice ? (
          <Text
            style={{
              color: colors.success,
              fontSize: 12,
              marginTop: 10,
              marginBottom: 4,
            }}
          >
            {notice}
          </Text>
        ) : null}

        {currentTab === "services" ? (
          <>
            {serviceFormOpen ? (
              <View style={ui.card}>
                <Text style={ui.sectionTitle}>
                  {editingService ? t("editService") : t("newService")}
                </Text>
                <FormField
                  label={t("fieldName")}
                  value={serviceForm.name}
                  onChangeText={(value) => setServiceField("name", value)}
                  placeholder={t("namePlaceholder")}
                  maxLength={255}
                />
                <FormField
                  label={t("fieldDescription")}
                  value={serviceForm.description}
                  onChangeText={(value) =>
                    setServiceField("description", value)
                  }
                  placeholder={t("descriptionPlaceholder")}
                  multiline
                  maxLength={2000}
                />
                <View style={{ flexDirection: "row", gap: 10 }}>
                  <View style={{ flex: 1 }}>
                    <FormField
                      label={t("fieldDuration")}
                      value={serviceForm.duration}
                      onChangeText={(value) =>
                        setServiceField("duration", value)
                      }
                      keyboardType="number-pad"
                    />
                  </View>
                  <View style={{ flex: 1 }}>
                    <FormField
                      label={t("fieldBuffer")}
                      value={serviceForm.buffer}
                      onChangeText={(value) =>
                        setServiceField("buffer", value)
                      }
                      keyboardType="number-pad"
                    />
                  </View>
                </View>
                <View style={{ flexDirection: "row", gap: 10 }}>
                  <View style={{ flex: 1 }}>
                    <FormField
                      label={t("fieldPrice")}
                      value={serviceForm.price}
                      onChangeText={(value) =>
                        setServiceField("price", value)
                      }
                      keyboardType="decimal-pad"
                      placeholder="0,00"
                    />
                  </View>
                  <View style={{ flex: 1 }}>
                    <FormField
                      label={t("fieldCost")}
                      value={serviceForm.cost}
                      onChangeText={(value) => setServiceField("cost", value)}
                      keyboardType="decimal-pad"
                      placeholder="0,00"
                    />
                  </View>
                </View>
                <FormField
                  label={t("fieldCommission")}
                  value={serviceForm.commissionPercentage}
                  onChangeText={(value) =>
                    setServiceField("commissionPercentage", value)
                  }
                  keyboardType="decimal-pad"
                  placeholder={t("commissionPlaceholder")}
                />
                <Text style={ui.label}>{t("fieldCommissionBase")}</Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <SelectChip
                    label={t("baseGross")}
                    selected={serviceForm.commissionBase === "GROSS"}
                    onPress={() => setServiceField("commissionBase", "GROSS")}
                  />
                  <SelectChip
                    label={t("baseNet")}
                    selected={serviceForm.commissionBase === "NET"}
                    onPress={() => setServiceField("commissionBase", "NET")}
                  />
                </View>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <SelectChip
                    label={t("fieldRequiresDeposit")}
                    selected={serviceForm.requiresDeposit}
                    onPress={() =>
                      setServiceField(
                        "requiresDeposit",
                        !serviceForm.requiresDeposit,
                      )
                    }
                  />
                  <SelectChip
                    label={t("fieldShowAveragePrice")}
                    selected={serviceForm.showAveragePrice}
                    onPress={() =>
                      setServiceField(
                        "showAveragePrice",
                        !serviceForm.showAveragePrice,
                      )
                    }
                  />
                  <SelectChip
                    label={t("fieldActive")}
                    selected={serviceForm.isActive}
                    onPress={() =>
                      setServiceField("isActive", !serviceForm.isActive)
                    }
                  />
                </View>
                {serviceForm.requiresDeposit ? (
                  <FormField
                    label={t("fieldDepositAmount")}
                    value={serviceForm.depositAmount}
                    onChangeText={(value) =>
                      setServiceField("depositAmount", value)
                    }
                    keyboardType="decimal-pad"
                    placeholder="0,00"
                  />
                ) : null}
                <View style={{ flexDirection: "row", gap: 8, marginTop: 4 }}>
                  <Pressable
                    disabled={busy}
                    onPress={() => void handleSaveService()}
                    style={[
                      ui.button,
                      { flex: 1 },
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text style={ui.buttonText}>
                      {busyKey === "service-form"
                        ? t("saving")
                        : editingService
                          ? t("saveChanges")
                          : t("createService")}
                    </Text>
                  </Pressable>
                  <Pressable
                    disabled={busy}
                    onPress={closeServiceForm}
                    style={ui.buttonGhost}
                  >
                    <Text style={ui.buttonGhostText}>{t("cancel")}</Text>
                  </Pressable>
                </View>
              </View>
            ) : null}

            <View style={[ui.spaceBetween, { marginBottom: 10 }]}>
              <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
                {t("serviceCount", { count: services.length })}
              </Text>
              <Pressable
                disabled={busy}
                onPress={openNewService}
                style={[
                  ui.buttonGhost,
                  { borderColor: colors.primaryBorder },
                  busy ? ui.buttonDisabled : null,
                ]}
              >
                <Text
                  style={[
                    ui.buttonGhostText,
                    { color: colors.primaryText },
                  ]}
                >
                  + {t("newService")}
                </Text>
              </Pressable>
            </View>

            {loading ? (
              <ActivityIndicator
                style={{ marginVertical: 24 }}
                color={colors.primaryText}
              />
            ) : sortedServices.length === 0 ? (
              <Text style={ui.empty}>{t("emptyServices")}</Text>
            ) : (
              sortedServices.map((service) => (
                <View key={service.id} style={ui.card}>
                  <View style={ui.spaceBetween}>
                    <View style={{ flex: 1 }}>
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 14,
                          fontWeight: "700",
                        }}
                      >
                        {service.name}
                      </Text>
                      {service.description ? (
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 12,
                            marginTop: 2,
                          }}
                        >
                          {service.description}
                        </Text>
                      ) : null}
                    </View>
                    <StatusPill
                      active={service.is_active}
                      activeLabel={t("statusActive")}
                      inactiveLabel={t("statusInactive")}
                    />
                  </View>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 13,
                      fontWeight: "700",
                      marginTop: 8,
                    }}
                  >
                    {formatPrice(service.price)}
                  </Text>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      marginTop: 3,
                    }}
                  >
                    {service.buffer_minutes > 0
                      ? t("serviceMeta", {
                          duration: service.duration_minutes,
                          buffer: service.buffer_minutes,
                        })
                      : t("serviceMetaNoBuffer", {
                          duration: service.duration_minutes,
                        })}
                    {` · ${commissionText(
                      service.commission_percentage,
                      service.commission_base === "GROSS"
                        ? t("baseGross")
                        : t("baseNet"),
                    )}`}
                  </Text>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      marginTop: 3,
                    }}
                  >
                    {t("costLine", { amount: formatPrice(service.cost) })}
                    {service.requires_deposit
                      ? ` · ${t("depositLine", {
                          amount: formatPrice(service.deposit_amount),
                        })}`
                      : ""}
                  </Text>
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginTop: 10,
                    }}
                  >
                    <Pressable
                      disabled={busy}
                      onPress={() => startEditService(service)}
                      style={[
                        ui.buttonGhost,
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>{t("edit")}</Text>
                    </Pressable>
                    <Pressable
                      disabled={busy}
                      onPress={() => void handleToggleService(service)}
                      style={[
                        ui.buttonGhost,
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>
                        {busyKey === `toggle-service-${service.id}`
                          ? t("saving")
                          : service.is_active
                            ? t("deactivate")
                            : t("activate")}
                      </Text>
                    </Pressable>
                    <Pressable
                      disabled={busy}
                      onPress={() => confirmDeleteService(service)}
                      style={[
                        ui.buttonGhost,
                        { borderColor: colors.dangerBorder },
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text
                        style={[
                          ui.buttonGhostText,
                          { color: colors.danger },
                        ]}
                      >
                        {t("delete")}
                      </Text>
                    </Pressable>
                  </View>
                </View>
              ))
            )}
          </>
        ) : (
          <>
            {packageFormOpen ? (
              <View style={ui.card}>
                <Text style={ui.sectionTitle}>
                  {editingPackage ? t("editPackage") : t("newPackage")}
                </Text>
                <FormField
                  label={t("fieldName")}
                  value={packageForm.name}
                  onChangeText={(value) => setPackageField("name", value)}
                  placeholder={t("namePlaceholder")}
                  maxLength={255}
                />
                <FormField
                  label={t("fieldDescription")}
                  value={packageForm.description}
                  onChangeText={(value) =>
                    setPackageField("description", value)
                  }
                  placeholder={t("descriptionPlaceholder")}
                  multiline
                  maxLength={2000}
                />
                <FormField
                  label={t("fieldTotalPrice")}
                  value={packageForm.totalPrice}
                  onChangeText={(value) => setPackageField("totalPrice", value)}
                  keyboardType="decimal-pad"
                  placeholder="0,00"
                />
                <Text style={ui.label}>{t("fieldIncludedServices")}</Text>
                {sortedServices.length === 0 ? (
                  <Text style={[ui.empty, { marginBottom: 12 }]}>
                    {t("noServicesForPackage")}
                  </Text>
                ) : (
                  <View style={{ marginBottom: 8 }}>
                    {sortedServices.map((service) => {
                      const included = Object.prototype.hasOwnProperty.call(
                        packageForm.items,
                        service.id,
                      );
                      const locked = Boolean(editingPackage) || busy;
                      return (
                        <View
                          key={service.id}
                          style={{
                            flexDirection: "row",
                            alignItems: "center",
                            gap: 8,
                            marginBottom: 8,
                          }}
                        >
                          <Pressable
                            disabled={locked}
                            onPress={() => togglePackageService(service.id)}
                            style={[
                              ui.buttonGhost,
                              {
                                flex: 1,
                                borderColor: included
                                  ? colors.primary
                                  : colors.border,
                                backgroundColor: included
                                  ? colors.primarySoft
                                  : "transparent",
                              },
                              locked ? ui.buttonDisabled : null,
                            ]}
                          >
                            <Text
                              style={[
                                ui.buttonGhostText,
                                included
                                  ? { color: colors.primaryText }
                                  : null,
                              ]}
                            >
                              {`${service.name} · ${formatPrice(service.price)}`}
                            </Text>
                          </Pressable>
                          {included ? (
                            <TextInput
                              style={[
                                ui.input,
                                {
                                  width: 72,
                                  marginBottom: 0,
                                  textAlign: "center",
                                },
                              ]}
                              value={packageForm.items[service.id] ?? ""}
                              onChangeText={(value) =>
                                setPackageServiceQuantity(service.id, value)
                              }
                              editable={!locked}
                              keyboardType="number-pad"
                              placeholder={t("serviceQuantityLabel")}
                              placeholderTextColor={colors.placeholder}
                            />
                          ) : null}
                        </View>
                      );
                    })}
                  </View>
                )}
                {editingPackage ? (
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      lineHeight: 16,
                      marginBottom: 10,
                    }}
                  >
                    {t("editPackageNote")}
                  </Text>
                ) : null}
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <SelectChip
                    label={t("fieldActive")}
                    selected={packageForm.isActive}
                    onPress={() =>
                      setPackageField("isActive", !packageForm.isActive)
                    }
                  />
                </View>
                <View style={{ flexDirection: "row", gap: 8 }}>
                  <Pressable
                    disabled={busy}
                    onPress={() => void handleSavePackage()}
                    style={[
                      ui.button,
                      { flex: 1 },
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text style={ui.buttonText}>
                      {busyKey === "package-form"
                        ? t("saving")
                        : editingPackage
                          ? t("saveChanges")
                          : t("createPackage")}
                    </Text>
                  </Pressable>
                  <Pressable
                    disabled={busy}
                    onPress={closePackageForm}
                    style={ui.buttonGhost}
                  >
                    <Text style={ui.buttonGhostText}>{t("cancel")}</Text>
                  </Pressable>
                </View>
              </View>
            ) : null}

            <View style={[ui.spaceBetween, { marginBottom: 10 }]}>
              <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
                {t("packageCount", { count: packages.length })}
              </Text>
              <Pressable
                disabled={busy}
                onPress={openNewPackage}
                style={[
                  ui.buttonGhost,
                  { borderColor: colors.primaryBorder },
                  busy ? ui.buttonDisabled : null,
                ]}
              >
                <Text
                  style={[
                    ui.buttonGhostText,
                    { color: colors.primaryText },
                  ]}
                >
                  + {t("newPackage")}
                </Text>
              </Pressable>
            </View>

            {loading ? (
              <ActivityIndicator
                style={{ marginVertical: 24 }}
                color={colors.primaryText}
              />
            ) : sortedPackages.length === 0 ? (
              <Text style={ui.empty}>{t("emptyPackages")}</Text>
            ) : (
              sortedPackages.map((pkg) => (
                <View key={pkg.id} style={ui.card}>
                  <View style={ui.spaceBetween}>
                    <View style={{ flex: 1 }}>
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 14,
                          fontWeight: "700",
                        }}
                      >
                        {pkg.name}
                      </Text>
                      {pkg.description ? (
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 12,
                            marginTop: 2,
                          }}
                        >
                          {pkg.description}
                        </Text>
                      ) : null}
                    </View>
                    <StatusPill
                      active={pkg.is_active}
                      activeLabel={t("statusActive")}
                      inactiveLabel={t("statusInactive")}
                    />
                  </View>
                  <Text
                    style={{
                      color: colors.text,
                      fontSize: 13,
                      fontWeight: "700",
                      marginTop: 8,
                    }}
                  >
                    {formatPrice(pkg.total_price)}
                  </Text>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      marginTop: 3,
                    }}
                  >
                    {t("composition", {
                      items: packageComposition(
                        pkg.items,
                        services,
                        t("fallbackService"),
                      ),
                    })}
                  </Text>
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginTop: 10,
                    }}
                  >
                    <Pressable
                      disabled={busy}
                      onPress={() => startEditPackage(pkg)}
                      style={[
                        ui.buttonGhost,
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>{t("edit")}</Text>
                    </Pressable>
                    <Pressable
                      disabled={busy}
                      onPress={() => void handleTogglePackage(pkg)}
                      style={[
                        ui.buttonGhost,
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>
                        {busyKey === `toggle-package-${pkg.id}`
                          ? t("saving")
                          : pkg.is_active
                            ? t("deactivate")
                            : t("activate")}
                      </Text>
                    </Pressable>
                    <Pressable
                      disabled={busy}
                      onPress={() => confirmDeletePackage(pkg)}
                      style={[
                        ui.buttonGhost,
                        { borderColor: colors.dangerBorder },
                        busy ? ui.buttonDisabled : null,
                      ]}
                    >
                      <Text
                        style={[
                          ui.buttonGhostText,
                          { color: colors.danger },
                        ]}
                      >
                        {t("delete")}
                      </Text>
                    </Pressable>
                  </View>
                </View>
              ))
            )}
          </>
        )}
      </ScrollView>
    </View>
  );
}
