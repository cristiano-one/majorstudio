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

import { getInventory, type InventoryItem, type Me } from "../../api";
import { friendlyApiError, isForbiddenError } from "../../errors";
import { formatIsoDate, formatPrice, formatTime } from "../../format";
import { useI18n } from "../../I18nProvider";
import { isManagerRole } from "../../tabs";
import { useTheme } from "../../ThemeProvider";
import {
  addStockMovement,
  createInventoryItem,
  deleteInventoryItem,
  deleteStockMovement,
  getStockMovements,
  updateInventoryItem,
} from "./api";
import {
  buildInventoryItemCreatePayload,
  buildInventoryItemUpdatePayload,
  buildStockMovementPayload,
  DOCUMENT_TYPES,
  documentTypeLabel,
  emptyInventoryItemForm,
  emptyMovementForm,
  filterInventoryItems,
  formatQuantity,
  inventoryItemToFormValues,
  inventoryKindLabel,
  inventoryKpis,
  INVENTORY_KINDS,
  movementDocumentLabel,
  movementKindLabel,
  MOVEMENT_KINDS,
  PAYMENT_METHODS,
  paymentMethodLabel,
  type InventoryItemFormValues,
  type MovementFormValues,
  type StockMovement,
  type StockMovementKind,
} from "./helpers";
import {
  inventoryMessage,
  type InventoryMessageKey,
} from "./messages";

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

function Pill({
  label,
  background,
  color,
}: {
  label: string;
  background: string;
  color: string;
}) {
  return (
    <Text
      style={{
        backgroundColor: background,
        color,
        borderRadius: 999,
        paddingHorizontal: 8,
        paddingVertical: 3,
        fontSize: 10,
        fontWeight: "700",
        overflow: "hidden",
      }}
    >
      {label}
    </Text>
  );
}

function KpiCard({
  label,
  value,
  danger = false,
}: {
  label: string;
  value: string;
  danger?: boolean;
}) {
  const { colors } = useTheme();
  return (
    <View
      style={{
        flexGrow: 1,
        flexBasis: "46%",
        backgroundColor: colors.surface,
        borderColor: colors.border,
        borderWidth: 1,
        borderRadius: 14,
        padding: 12,
      }}
    >
      <Text
        style={{
          color: colors.muted,
          fontSize: 10,
          fontWeight: "700",
          letterSpacing: 0.4,
        }}
      >
        {label}
      </Text>
      <Text
        style={{
          color: danger ? colors.danger : colors.text,
          fontSize: 17,
          fontWeight: "800",
          marginTop: 4,
        }}
      >
        {value}
      </Text>
    </View>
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

function RestrictedInventory({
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

export function InventoryScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack: () => void;
}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const t = useCallback(
    (key: InventoryMessageKey, values?: Record<string, string | number>) =>
      inventoryMessage(locale, key, values),
    [locale],
  );
  const scrollRef = useRef<ScrollViewInstance | null>(null);
  const allowed = isManagerRole(me.role);

  const [items, setItems] = useState<InventoryItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [kindFilter, setKindFilter] = useState<"ALL" | InventoryItem["kind"]>(
    "ALL",
  );

  const [itemFormOpen, setItemFormOpen] = useState(false);
  const [editingItem, setEditingItem] = useState<InventoryItem | null>(null);
  const [itemForm, setItemForm] =
    useState<InventoryItemFormValues>(emptyInventoryItemForm);

  const [movementItem, setMovementItem] = useState<InventoryItem | null>(null);
  const [movementForm, setMovementForm] =
    useState<MovementFormValues>(emptyMovementForm);
  const [showInvoice, setShowInvoice] = useState(false);
  const [movements, setMovements] = useState<StockMovement[]>([]);
  const [movementsLoading, setMovementsLoading] = useState(false);

  const kpis = useMemo(() => inventoryKpis(items), [items]);
  const filteredItems = useMemo(
    () => filterInventoryItems(items, query, kindFilter),
    [items, query, kindFilter],
  );

  const loadItems = useCallback(
    async (isRefresh = false) => {
      if (!allowed) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        const data = await getInventory();
        setItems(data);
        setMovementItem((current) =>
          current
            ? data.find((candidate) => candidate.id === current.id) ?? null
            : current,
        );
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
    [allowed, t],
  );

  useEffect(() => {
    // Carga inicial do estoque.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void loadItems();
  }, [loadItems]);

  const loadMovements = useCallback(
    async (itemId: string) => {
      setMovementsLoading(true);
      try {
        const data = await getStockMovements(itemId, { limit: 50 });
        setMovements(data);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
        } else {
          setError(friendlyApiError(err, t("movementsLoadError")));
        }
      } finally {
        setMovementsLoading(false);
      }
    },
    [t],
  );

  const handleRequestError = useCallback(
    (
      err: unknown,
      fallbackKey: InventoryMessageKey,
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

  function resetMovementPanel() {
    setMovementItem(null);
    setMovements([]);
    setMovementForm(emptyMovementForm());
    setShowInvoice(false);
  }

  function setItemField<K extends keyof InventoryItemFormValues>(
    key: K,
    value: InventoryItemFormValues[K],
  ) {
    setItemForm((current) => ({ ...current, [key]: value }));
  }

  function setMovementField<K extends keyof MovementFormValues>(
    key: K,
    value: MovementFormValues[K],
  ) {
    setMovementForm((current) => ({ ...current, [key]: value }));
  }

  function openNewItem() {
    resetMovementPanel();
    setEditingItem(null);
    setItemForm(emptyInventoryItemForm());
    setItemFormOpen(true);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function startEditItem(item: InventoryItem) {
    resetMovementPanel();
    setEditingItem(item);
    setItemForm(inventoryItemToFormValues(item));
    setItemFormOpen(true);
    setError(null);
    setNotice(null);
    scrollToTop();
  }

  function closeItemForm() {
    setEditingItem(null);
    setItemForm(emptyInventoryItemForm());
    setItemFormOpen(false);
    setError(null);
  }

  function startMovement(item: InventoryItem) {
    setItemFormOpen(false);
    setEditingItem(null);
    setItemForm(emptyInventoryItemForm());
    setMovementItem(item);
    setMovements([]);
    setMovementForm(emptyMovementForm());
    setShowInvoice(false);
    setError(null);
    setNotice(null);
    scrollToTop();
    void loadMovements(item.id);
  }

  function closeMovementPanel() {
    resetMovementPanel();
    setError(null);
  }

  function selectMovementKind(kind: StockMovementKind) {
    setMovementForm((current) => ({ ...current, kind }));
    if (kind !== "IN") setShowInvoice(false);
  }

  async function handleSaveItem() {
    const wasEditing = Boolean(editingItem);
    let saveAction: () => Promise<InventoryItem>;
    if (editingItem) {
      const result = buildInventoryItemUpdatePayload(itemForm);
      if (!result.ok) {
        setError(t(result.errorKey));
        setNotice(null);
        return;
      }
      const editingId = editingItem.id;
      saveAction = () => updateInventoryItem(editingId, result.payload);
    } else {
      const result = buildInventoryItemCreatePayload(itemForm);
      if (!result.ok) {
        setError(t(result.errorKey));
        setNotice(null);
        return;
      }
      saveAction = () => createInventoryItem(result.payload);
    }
    setBusyKey("item-form");
    setError(null);
    setNotice(null);
    try {
      await saveAction();
      setItems(await getInventory());
      setEditingItem(null);
      setItemForm(emptyInventoryItemForm());
      setItemFormOpen(false);
      setNotice(t(wasEditing ? "itemUpdated" : "itemCreated"));
    } catch (err) {
      handleRequestError(err, "saveItemError", {
        409: t("itemConflict"),
      });
    } finally {
      setBusyKey(null);
    }
  }

  async function handleToggleItem(item: InventoryItem) {
    setBusyKey(`toggle-item-${item.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateInventoryItem(item.id, {
        is_active: !item.is_active,
      });
      setItems((current) =>
        current.map((entry) => (entry.id === updated.id ? updated : entry)),
      );
      if (movementItem?.id === updated.id) setMovementItem(updated);
      setNotice(t("itemStatusUpdated"));
    } catch (err) {
      handleRequestError(err, "toggleItemError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeleteItem(item: InventoryItem) {
    setBusyKey(`delete-item-${item.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteInventoryItem(item.id);
      if (editingItem?.id === item.id) {
        setEditingItem(null);
        setItemForm(emptyInventoryItemForm());
        setItemFormOpen(false);
      }
      if (movementItem?.id === item.id) resetMovementPanel();
      setItems(await getInventory());
      setNotice(t("itemDeleted"));
    } catch (err) {
      handleRequestError(err, "deleteItemError");
    } finally {
      setBusyKey(null);
    }
  }

  function confirmDeleteItem(item: InventoryItem) {
    Alert.alert(
      t("confirmDeleteTitle"),
      t("confirmDeleteMessage", { name: item.name }),
      [
        { text: t("cancelAction"), style: "cancel" },
        {
          text: t("confirmDeleteAction"),
          style: "destructive",
          onPress: () => void handleDeleteItem(item),
        },
      ],
    );
  }

  async function refreshAfterMovement(itemId: string) {
    const refreshed = await getInventory();
    setItems(refreshed);
    const current =
      refreshed.find((candidate) => candidate.id === itemId) ?? null;
    setMovementItem(current);
    if (current) {
      setMovements(await getStockMovements(itemId, { limit: 50 }));
    } else {
      setMovements([]);
    }
  }

  async function handleSaveMovement() {
    if (!movementItem) return;
    const result = buildStockMovementPayload(movementForm, {
      currentQuantity: movementItem.quantity,
    });
    if (!result.ok) {
      setError(t(result.errorKey));
      setNotice(null);
      return;
    }
    setBusyKey("movement-form");
    setError(null);
    setNotice(null);
    try {
      await addStockMovement(movementItem.id, result.payload);
      await refreshAfterMovement(movementItem.id);
      setMovementForm(emptyMovementForm());
      setShowInvoice(false);
      setNotice(t("movementCreated"));
    } catch (err) {
      handleRequestError(err, "movementSaveError");
    } finally {
      setBusyKey(null);
    }
  }

  async function handleDeleteMovement(movement: StockMovement) {
    if (!movementItem) return;
    setBusyKey(`delete-movement-${movement.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteStockMovement(movementItem.id, movement.id);
      await refreshAfterMovement(movementItem.id);
      setNotice(t("movementDeleted"));
    } catch (err) {
      handleRequestError(err, "movementDeleteError");
    } finally {
      setBusyKey(null);
    }
  }

  function confirmDeleteMovement(movement: StockMovement) {
    Alert.alert(
      t("confirmDeleteMovementTitle"),
      t("confirmDeleteMovementMessage"),
      [
        { text: t("cancelAction"), style: "cancel" },
        {
          text: t("confirmDeleteAction"),
          style: "destructive",
          onPress: () => void handleDeleteMovement(movement),
        },
      ],
    );
  }

  async function handleRefresh() {
    await loadItems(true);
    if (movementItem) await loadMovements(movementItem.id);
  }

  if (!allowed || forbidden) {
    return (
      <RestrictedInventory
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
            onRefresh={() => void handleRefresh()}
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

        {itemFormOpen ? (
          <View style={ui.card}>
            <Text style={ui.sectionTitle}>
              {editingItem ? t("editItem") : t("newItem")}
            </Text>
            <Text style={ui.label}>{t("fieldKind")}</Text>
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {INVENTORY_KINDS.map((kind) => (
                <SelectChip
                  key={kind}
                  label={inventoryKindLabel(kind, locale)}
                  selected={itemForm.kind === kind}
                  onPress={() => setItemField("kind", kind)}
                />
              ))}
            </View>
            <FormField
              label={t("fieldName")}
              value={itemForm.name}
              onChangeText={(value) => setItemField("name", value)}
              placeholder={t("namePlaceholder")}
              maxLength={255}
            />
            <FormField
              label={t("fieldSku")}
              value={itemForm.sku}
              onChangeText={(value) => setItemField("sku", value)}
              placeholder={t("skuPlaceholder")}
              maxLength={64}
            />
            <View style={{ flexDirection: "row", gap: 10 }}>
              <View style={{ flex: 1 }}>
                <FormField
                  label={t("fieldUnit")}
                  value={itemForm.unit}
                  onChangeText={(value) => setItemField("unit", value)}
                  placeholder={t("unitPlaceholder")}
                  maxLength={20}
                />
              </View>
              {!editingItem ? (
                <View style={{ flex: 1 }}>
                  <FormField
                    label={t("fieldQuantity")}
                    value={itemForm.quantity}
                    onChangeText={(value) => setItemField("quantity", value)}
                    keyboardType="decimal-pad"
                    placeholder="0,000"
                  />
                </View>
              ) : null}
            </View>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <View style={{ flex: 1 }}>
                <FormField
                  label={t("fieldMinQuantity")}
                  value={itemForm.minQuantity}
                  onChangeText={(value) => setItemField("minQuantity", value)}
                  keyboardType="decimal-pad"
                  placeholder="0,000"
                />
              </View>
              <View style={{ flex: 1 }}>
                <FormField
                  label={t("fieldUnitCost")}
                  value={itemForm.unitCost}
                  onChangeText={(value) => setItemField("unitCost", value)}
                  keyboardType="decimal-pad"
                  placeholder="0,00"
                />
              </View>
            </View>
            <FormField
              label={t("fieldSalePrice")}
              value={itemForm.salePrice}
              onChangeText={(value) => setItemField("salePrice", value)}
              keyboardType="decimal-pad"
              placeholder="0,00"
            />
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                marginTop: -6,
                marginBottom: 10,
              }}
            >
              {t("salePriceHelper")}
            </Text>
            <FormField
              label={t("fieldCommission")}
              value={itemForm.commissionPercentage}
              onChangeText={(value) =>
                setItemField("commissionPercentage", value)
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
                selected={itemForm.commissionBase === "GROSS"}
                onPress={() => setItemField("commissionBase", "GROSS")}
              />
              <SelectChip
                label={t("baseNet")}
                selected={itemForm.commissionBase === "NET"}
                onPress={() => setItemField("commissionBase", "NET")}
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
                label={t("fieldActive")}
                selected={itemForm.isActive}
                onPress={() => setItemField("isActive", !itemForm.isActive)}
              />
            </View>
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                lineHeight: 16,
                marginBottom: 10,
              }}
            >
              {editingItem ? t("balanceNote") : t("invoiceNote")}
            </Text>
            <View style={{ flexDirection: "row", gap: 8 }}>
              <Pressable
                disabled={busy}
                onPress={() => void handleSaveItem()}
                style={[
                  ui.button,
                  { flex: 1 },
                  busy ? ui.buttonDisabled : null,
                ]}
              >
                <Text style={ui.buttonText}>
                  {busyKey === "item-form"
                    ? t("saving")
                    : editingItem
                      ? t("saveChanges")
                      : t("createItem")}
                </Text>
              </Pressable>
              <Pressable
                disabled={busy}
                onPress={closeItemForm}
                style={ui.buttonGhost}
              >
                <Text style={ui.buttonGhostText}>{t("cancel")}</Text>
              </Pressable>
            </View>
          </View>
        ) : null}

        {movementItem ? (
          <View style={ui.card}>
            <View style={ui.spaceBetween}>
              <Text style={[ui.sectionTitle, { marginBottom: 0, flex: 1 }]}>
                {t("movementTitle", { name: movementItem.name })}
              </Text>
              <Pressable
                disabled={busy}
                onPress={closeMovementPanel}
                style={ui.buttonGhost}
              >
                <Text style={ui.buttonGhostText}>{t("closePanel")}</Text>
              </Pressable>
            </View>
            <Text
              style={{
                color: colors.muted,
                fontSize: 11,
                marginTop: 4,
                marginBottom: 12,
              }}
            >
              {t("currentBalance", {
                quantity: formatQuantity(movementItem.quantity),
                unit: movementItem.unit,
                cost: formatPrice(movementItem.unit_cost),
                sale: formatPrice(movementItem.sale_price),
              })}
            </Text>

            <Text style={ui.label}>{t("movementType")}</Text>
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {MOVEMENT_KINDS.map((kind) => (
                <SelectChip
                  key={kind}
                  label={movementKindLabel(kind, locale)}
                  selected={movementForm.kind === kind}
                  onPress={() => selectMovementKind(kind)}
                />
              ))}
            </View>
            <FormField
              label={t("movementQuantity")}
              value={movementForm.quantity}
              onChangeText={(value) => setMovementField("quantity", value)}
              keyboardType="decimal-pad"
              placeholder="0,000"
            />
            {movementForm.kind === "ADJUSTMENT" ? (
              <Text
                style={{
                  color: colors.muted,
                  fontSize: 11,
                  marginTop: -6,
                  marginBottom: 10,
                }}
              >
                {t("adjustmentHint")}
              </Text>
            ) : null}
            <FormField
              label={t("movementReason")}
              value={movementForm.reason}
              onChangeText={(value) => setMovementField("reason", value)}
              placeholder={t("reasonPlaceholder")}
              maxLength={500}
            />

            {movementForm.kind === "IN" ? (
              <>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 10,
                  }}
                >
                  <SelectChip
                    label={t("invoiceToggle")}
                    selected={showInvoice}
                    onPress={() => setShowInvoice((current) => !current)}
                  />
                </View>
                {showInvoice ? (
                  <View
                    style={{
                      borderTopColor: colors.divider,
                      borderTopWidth: 1,
                      paddingTop: 12,
                      marginBottom: 4,
                    }}
                  >
                    <Text style={ui.sectionTitle}>{t("invoiceSection")}</Text>
                    <Text style={ui.label}>{t("documentType")}</Text>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 8,
                        marginBottom: 12,
                      }}
                    >
                      <SelectChip
                        label={t("documentNone")}
                        selected={movementForm.documentType === ""}
                        onPress={() => setMovementField("documentType", "")}
                      />
                      {DOCUMENT_TYPES.map((type) => (
                        <SelectChip
                          key={type}
                          label={documentTypeLabel(type, locale)}
                          selected={movementForm.documentType === type}
                          onPress={() => setMovementField("documentType", type)}
                        />
                      ))}
                    </View>
                    <View style={{ flexDirection: "row", gap: 10 }}>
                      <View style={{ flex: 1 }}>
                        <FormField
                          label={t("documentNumber")}
                          value={movementForm.documentNumber}
                          onChangeText={(value) =>
                            setMovementField("documentNumber", value)
                          }
                          maxLength={60}
                        />
                      </View>
                      <View style={{ flex: 1 }}>
                        <FormField
                          label={t("documentSeries")}
                          value={movementForm.documentSeries}
                          onChangeText={(value) =>
                            setMovementField("documentSeries", value)
                          }
                          maxLength={20}
                        />
                      </View>
                    </View>
                    <View style={{ flexDirection: "row", gap: 10 }}>
                      <View style={{ flex: 1 }}>
                        <FormField
                          label={t("issueDate")}
                          value={movementForm.issueDate}
                          onChangeText={(value) =>
                            setMovementField("issueDate", value)
                          }
                          placeholder="AAAA-MM-DD"
                          maxLength={10}
                        />
                      </View>
                      <View style={{ flex: 1 }}>
                        <FormField
                          label={t("totalAmount")}
                          value={movementForm.totalAmount}
                          onChangeText={(value) =>
                            setMovementField("totalAmount", value)
                          }
                          keyboardType="decimal-pad"
                          placeholder="0,00"
                        />
                      </View>
                    </View>
                    <FormField
                      label={t("supplierName")}
                      value={movementForm.supplierName}
                      onChangeText={(value) =>
                        setMovementField("supplierName", value)
                      }
                      maxLength={255}
                    />
                    <FormField
                      label={t("supplierTaxId")}
                      value={movementForm.supplierTaxId}
                      onChangeText={(value) =>
                        setMovementField("supplierTaxId", value)
                      }
                      maxLength={20}
                    />
                    <Text style={ui.label}>{t("paymentMethod")}</Text>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 8,
                        marginBottom: 12,
                      }}
                    >
                      <SelectChip
                        label={t("paymentNone")}
                        selected={movementForm.paymentMethod === ""}
                        onPress={() => setMovementField("paymentMethod", "")}
                      />
                      {PAYMENT_METHODS.map((method) => (
                        <SelectChip
                          key={method}
                          label={paymentMethodLabel(method, locale)}
                          selected={movementForm.paymentMethod === method}
                          onPress={() =>
                            setMovementField("paymentMethod", method)
                          }
                        />
                      ))}
                    </View>
                    <FormField
                      label={t("accessKey")}
                      value={movementForm.accessKey}
                      onChangeText={(value) =>
                        setMovementField("accessKey", value)
                      }
                      placeholder={t("accessKeyPlaceholder")}
                      keyboardType="number-pad"
                      maxLength={44}
                    />
                  </View>
                ) : null}
              </>
            ) : null}

            <Pressable
              disabled={busy}
              onPress={() => void handleSaveMovement()}
              style={[ui.button, busy ? ui.buttonDisabled : null]}
            >
              <Text style={ui.buttonText}>
                {busyKey === "movement-form"
                  ? t("saving")
                  : t("registerMovement")}
              </Text>
            </Pressable>

            <Text
              style={[
                ui.sectionTitle,
                {
                  marginTop: 16,
                  marginBottom: 6,
                  paddingTop: 12,
                  borderTopColor: colors.divider,
                  borderTopWidth: 1,
                },
              ]}
            >
              {t("movementsTitle")}
            </Text>
            {movementsLoading ? (
              <ActivityIndicator
                style={{ marginVertical: 12 }}
                color={colors.primaryText}
              />
            ) : movements.length === 0 ? (
              <Text style={ui.empty}>{t("movementsEmpty")}</Text>
            ) : (
              movements.map((movement) => (
                <View
                  key={movement.id}
                  style={{
                    borderTopColor: colors.divider,
                    borderTopWidth: 1,
                    paddingTop: 10,
                    marginTop: 10,
                  }}
                >
                  <View style={ui.spaceBetween}>
                    <View
                      style={{
                        flexDirection: "row",
                        alignItems: "center",
                        gap: 8,
                        flex: 1,
                        flexWrap: "wrap",
                      }}
                    >
                      <Pill
                        label={movementKindLabel(movement.kind, locale)}
                        background={colors.primarySoft}
                        color={colors.primaryText}
                      />
                      <Text
                        style={{
                          color: colors.text,
                          fontSize: 13,
                          fontWeight: "700",
                        }}
                      >
                        {`${formatQuantity(movement.quantity)} ${movementItem.unit}`}
                      </Text>
                    </View>
                    <Text style={{ color: colors.muted, fontSize: 10 }}>
                      {t("movementDateTime", {
                        date: formatIsoDate(movement.created_at),
                        time: formatTime(movement.created_at),
                      })}
                    </Text>
                  </View>
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      marginTop: 4,
                    }}
                  >
                    {movementDocumentLabel(movement, locale)}
                    {movement.total_amount
                      ? ` · ${formatPrice(movement.total_amount)}`
                      : ""}
                    {movement.supplier_name
                      ? ` · ${movement.supplier_name}`
                      : ""}
                  </Text>
                  {movement.reason ? (
                    <Text
                      style={{
                        color: colors.label,
                        fontSize: 11,
                        marginTop: 4,
                      }}
                    >
                      {movement.reason}
                    </Text>
                  ) : null}
                  <Pressable
                    disabled={busy}
                    onPress={() => confirmDeleteMovement(movement)}
                    style={{ marginTop: 6, alignSelf: "flex-start" }}
                  >
                    <Text
                      style={{
                        color: colors.danger,
                        fontSize: 11,
                        fontWeight: "600",
                      }}
                    >
                      {busyKey === `delete-movement-${movement.id}`
                        ? t("saving")
                        : t("delete")}
                    </Text>
                  </Pressable>
                </View>
              ))
            )}
          </View>
        ) : null}

        <View
          style={{
            flexDirection: "row",
            flexWrap: "wrap",
            gap: 8,
            marginBottom: 14,
          }}
        >
          <KpiCard label={t("kpiItems")} value={String(kpis.totalItems)} />
          <KpiCard label={t("kpiProducts")} value={String(kpis.productCount)} />
          <KpiCard
            label={t("kpiLowStock")}
            value={String(kpis.lowStockCount)}
            danger={kpis.lowStockCount > 0}
          />
          <KpiCard
            label={t("kpiStockValue")}
            value={formatPrice(kpis.stockValue)}
          />
        </View>

        <TextInput
          style={ui.input}
          value={query}
          onChangeText={setQuery}
          placeholder={t("searchPlaceholder")}
          placeholderTextColor={colors.placeholder}
        />
        <View
          style={{
            flexDirection: "row",
            flexWrap: "wrap",
            gap: 8,
            marginBottom: 14,
          }}
        >
          <SelectChip
            label={t("filterAll")}
            selected={kindFilter === "ALL"}
            onPress={() => setKindFilter("ALL")}
          />
          {INVENTORY_KINDS.map((kind) => (
            <SelectChip
              key={kind}
              label={
                kind === "PRODUCT"
                  ? t("filterProducts")
                  : t("filterSupplies")
              }
              selected={kindFilter === kind}
              onPress={() => setKindFilter(kind)}
            />
          ))}
        </View>

        <View style={[ui.spaceBetween, { marginBottom: 10 }]}>
          <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
            {`${t("kpiItems")} (${filteredItems.length})`}
          </Text>
          <Pressable
            disabled={busy}
            onPress={openNewItem}
            style={[
              ui.buttonGhost,
              { borderColor: colors.primaryBorder },
              busy ? ui.buttonDisabled : null,
            ]}
          >
            <Text style={[ui.buttonGhostText, { color: colors.primaryText }]}>
              + {t("newItem")}
            </Text>
          </Pressable>
        </View>

        {loading ? (
          <ActivityIndicator
            style={{ marginVertical: 24 }}
            color={colors.primaryText}
          />
        ) : filteredItems.length === 0 ? (
          <Text style={ui.empty}>
            {items.length === 0 ? t("empty") : t("emptyFiltered")}
          </Text>
        ) : (
          filteredItems.map((item) => {
            const baseLabel =
              item.commission_base === "GROSS"
                ? t("baseGross")
                : t("baseNet");
            const commission = item.commission_percentage
              ? `${item.commission_percentage}% · ${baseLabel}`
              : "—";
            return (
              <View key={item.id} style={ui.card}>
                <View style={ui.spaceBetween}>
                  <View style={{ flex: 1 }}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 14,
                        fontWeight: "700",
                      }}
                    >
                      {item.name}
                    </Text>
                    <Text
                      style={{
                        color: colors.muted,
                        fontSize: 11,
                        marginTop: 2,
                      }}
                    >
                      {item.sku
                        ? `${t("skuLine", { sku: item.sku })} · `
                        : ""}
                      {inventoryKindLabel(item.kind, locale)}
                    </Text>
                  </View>
                  {item.low_stock ? (
                    <Pill
                      label={t("statusLow")}
                      background={colors.dangerSoft}
                      color={colors.danger}
                    />
                  ) : !item.is_active ? (
                    <Pill
                      label={t("statusInactive")}
                      background={colors.neutralSoft}
                      color={colors.muted}
                    />
                  ) : (
                    <Pill
                      label={t("statusActive")}
                      background={colors.successSoft}
                      color={colors.success}
                    />
                  )}
                </View>
                <Text
                  style={{
                    color: colors.text,
                    fontSize: 13,
                    fontWeight: "700",
                    marginTop: 8,
                  }}
                >
                  {`${formatQuantity(item.quantity)} ${item.unit}`}
                </Text>
                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    marginTop: 3,
                  }}
                >
                  {t("minStockLine", {
                    quantity: formatQuantity(item.min_quantity),
                    unit: item.unit,
                  })}
                </Text>
                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    marginTop: 3,
                  }}
                >
                  {formatPrice(item.sale_price)}
                  {` · ${t("costLine", {
                    price: formatPrice(item.unit_cost),
                  })}`}
                  {item.margin_percentage !== null
                    ? ` · ${t("marginLine", {
                        percent: item.margin_percentage,
                      })}`
                    : ""}
                </Text>
                <Text
                  style={{
                    color: colors.muted,
                    fontSize: 11,
                    marginTop: 3,
                  }}
                >
                  {t("commissionLine", { label: commission })}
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
                    onPress={() => startMovement(item)}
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
                      {t("move")}
                    </Text>
                  </Pressable>
                  <Pressable
                    disabled={busy}
                    onPress={() => startEditItem(item)}
                    style={[ui.buttonGhost, busy ? ui.buttonDisabled : null]}
                  >
                    <Text style={ui.buttonGhostText}>{t("edit")}</Text>
                  </Pressable>
                  <Pressable
                    disabled={busy}
                    onPress={() => void handleToggleItem(item)}
                    style={[ui.buttonGhost, busy ? ui.buttonDisabled : null]}
                  >
                    <Text style={ui.buttonGhostText}>
                      {busyKey === `toggle-item-${item.id}`
                        ? t("saving")
                        : item.is_active
                          ? t("deactivate")
                          : t("activate")}
                    </Text>
                  </Pressable>
                  <Pressable
                    disabled={busy}
                    onPress={() => confirmDeleteItem(item)}
                    style={[
                      ui.buttonGhost,
                      { borderColor: colors.dangerBorder },
                      busy ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text
                      style={[ui.buttonGhostText, { color: colors.danger }]}
                    >
                      {t("delete")}
                    </Text>
                  </Pressable>
                </View>
              </View>
            );
          })
        )}
      </ScrollView>
    </View>
  );
}
