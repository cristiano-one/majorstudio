import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Alert,
  Pressable,
  RefreshControl,
  ScrollView,
  Text,
  TextInput,
  View,
} from "react-native";

import { getMe, getUsers, type Me, type UserSummary } from "../api";
import { friendlyApiError } from "../errors";
import { useI18n } from "../I18nProvider";
import {
  assignableRoles,
  canCreateTeamUser,
  canDeleteTeamUser,
  canEditTeamUser,
  canManageTeam,
  canToggleTeamUserActive,
  teamCommissionSummary,
  teamEmploymentLabel,
  validateTeamUserForm,
  type TeamUserFormMode,
} from "../modules/commissions/helpers";
import {
  createTeamUser,
  deleteTeamUser,
  inviteTeamUser,
  updateTeamUser,
  type TeamUserRole,
} from "../modules/commissions/api";
import { managementText } from "../modules/commissions/messages";
import { roleLabel } from "../theme";
import { useTheme } from "../ThemeProvider";

const EMPLOYMENT_OPTIONS = ["EMPLOYEE", "PARTNER", "MEI"] as const;

function OptionChip({
  label,
  selected,
  onPress,
  disabled,
}: {
  label: string;
  selected: boolean;
  onPress: () => void;
  disabled?: boolean;
}) {
  const { colors, ui } = useTheme();
  return (
    <Pressable
      disabled={disabled}
      onPress={onPress}
      accessibilityRole="button"
      accessibilityState={{ selected, disabled: Boolean(disabled) }}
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

function ToggleRow({
  label,
  checked,
  onPress,
}: {
  label: string;
  checked: boolean;
  onPress: () => void;
}) {
  const { colors, ui } = useTheme();
  return (
    <Pressable
      onPress={onPress}
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      style={[ui.row, { gap: 8, marginBottom: 12, alignItems: "flex-start" }]}
    >
      <View
        style={{
          width: 20,
          height: 20,
          borderRadius: 5,
          borderWidth: 1,
          borderColor: checked ? colors.primary : colors.border,
          backgroundColor: checked ? colors.primary : "transparent",
          alignItems: "center",
          justifyContent: "center",
          marginTop: 1,
        }}
      >
        <Text
          style={{
            color: colors.onPrimary,
            fontSize: 12,
            fontWeight: "800",
          }}
        >
          {checked ? "✓" : ""}
        </Text>
      </View>
      <Text
        style={{
          color: colors.text,
          fontSize: 12,
          flex: 1,
          lineHeight: 17,
        }}
      >
        {label}
      </Text>
    </Pressable>
  );
}

export function TeamScreen({
  me: providedMe,
  onBack,
}: {
  me?: Me;
  onBack?: () => void;
} = {}) {
  const { colors, ui } = useTheme();
  const { locale } = useI18n();
  const mt = useCallback(
    (key: string, vars?: Record<string, string | number>) =>
      managementText(locale, key, vars),
    [locale],
  );
  const [loadedMe, setLoadedMe] = useState<Me | null>(providedMe ?? null);
  const me = providedMe ?? loadedMe;
  const [users, setUsers] = useState<UserSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [restricted, setRestricted] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [busyUserId, setBusyUserId] = useState<string | null>(null);

  const [editingId, setEditingId] = useState<string | null>(null);
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sendInvite, setSendInvite] = useState(false);
  const [role, setRole] = useState<TeamUserRole>("COLLABORATOR");
  const [commissionPercentage, setCommissionPercentage] = useState("40.00");
  const [commissionBase, setCommissionBase] = useState<"GROSS" | "NET">(
    "GROSS",
  );
  const [employmentType, setEmploymentType] =
    useState<(typeof EMPLOYMENT_OPTIONS)[number]>("EMPLOYEE");
  const [canManageAiInbox, setCanManageAiInbox] = useState(false);
  const [canEarnProductCommission, setCanEarnProductCommission] =
    useState(false);

  const isManager = canManageTeam(me?.role);
  const editingUser =
    users.find((user) => user.id === editingId) ?? null;
  const roleOptions = useMemo(() => assignableRoles(me?.role), [me?.role]);

  const load = useCallback(
    async (mode: "initial" | "refresh" | "silent" = "initial") => {
      if (mode === "refresh") setRefreshing(true);
      else if (mode === "initial") setLoading(true);
      try {
        const actor = providedMe ?? (await getMe());
        if (!actor || !canManageTeam(actor.role)) {
          setLoadedMe(actor ?? null);
          setRestricted(true);
          setUsers([]);
          setError(null);
          return;
        }
        const data = await getUsers();
        setLoadedMe(actor);
        setUsers(data);
        setRestricted(false);
        setError(null);
      } catch (err) {
        setError(
          friendlyApiError(err, mt("team.loadError"), {
            403: mt("team.restricted"),
          }),
        );
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [mt, providedMe],
  );

  useEffect(() => {
    // Carga inicial dos usuários e do ator quando `me` não é fornecido.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load("initial");
  }, [load]);

  function resetForm() {
    setEditingId(null);
    setFullName("");
    setEmail("");
    setPassword("");
    setSendInvite(false);
    setRole("COLLABORATOR");
    setCommissionPercentage("40.00");
    setCommissionBase("GROSS");
    setEmploymentType("EMPLOYEE");
    setCanManageAiInbox(false);
    setCanEarnProductCommission(false);
  }

  function startEdit(user: UserSummary) {
    if (!me || !canEditTeamUser(me, user)) {
      setError(mt("team.forbidden"));
      return;
    }
    setEditingId(user.id);
    setFullName(user.full_name);
    setEmail(user.email);
    setPassword("");
    setSendInvite(false);
    setRole(user.role === "ADMIN" ? "ADMIN" : "COLLABORATOR");
    setCommissionPercentage(user.commission_percentage ?? "");
    setCommissionBase(user.commission_base === "NET" ? "NET" : "GROSS");
    setEmploymentType(
      user.employment_type === "PARTNER" || user.employment_type === "MEI"
        ? user.employment_type
        : "EMPLOYEE",
    );
    setCanManageAiInbox(Boolean(user.can_manage_ai_inbox));
    setCanEarnProductCommission(Boolean(user.can_earn_product_commission));
    setError(null);
    setNotice(null);
  }

  async function handleSave() {
    if (!me) return;
    setError(null);
    setNotice(null);
    const mode: TeamUserFormMode = editingId ? "edit" : "create";
    const validation = validateTeamUserForm({
      mode,
      fullName,
      email,
      password,
      sendInvite,
      role,
      commissionPercentage,
      commissionBase,
      employmentType,
      canManageAiInbox,
      canEarnProductCommission,
    });
    if (!validation.ok) {
      setError(mt(validation.errorKey));
      return;
    }
    const value = validation.value;
    if (editingId) {
      if (!editingUser || !canEditTeamUser(me, editingUser)) {
        setError(mt("team.forbidden"));
        return;
      }
    } else if (!canCreateTeamUser(me.role, value.role)) {
      setError(mt("team.forbidden"));
      return;
    }

    setSaving(true);
    try {
      if (editingId) {
        await updateTeamUser(editingId, {
          full_name: value.full_name,
          role: value.role,
          commission_percentage: value.commission_percentage,
          commission_base: value.commission_base,
          employment_type: value.employment_type,
          can_manage_ai_inbox: value.can_manage_ai_inbox,
          can_earn_product_commission: value.can_earn_product_commission,
        });
        setNotice(mt("team.updatedNotice"));
      } else {
        const payload = {
          full_name: value.full_name,
          email: value.email,
          role: value.role,
          commission_percentage: value.commission_percentage,
          commission_base: value.commission_base,
          employment_type: value.employment_type,
          can_manage_ai_inbox: value.can_manage_ai_inbox,
          can_earn_product_commission: value.can_earn_product_commission,
        };
        if (sendInvite) {
          await inviteTeamUser(payload);
          setNotice(mt("team.invitedNotice"));
        } else {
          await createTeamUser({
            ...payload,
            password: value.password ?? "",
          });
          setNotice(mt("team.createdNotice"));
        }
      }
      resetForm();
      await load("silent");
    } catch (err) {
      setError(
        friendlyApiError(err, mt("team.saveError"), {
          403: mt("team.forbidden"),
          404: mt("team.userNotFound"),
          409: mt("team.emailConflict"),
        }),
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleActive(user: UserSummary) {
    if (!me || !canToggleTeamUserActive(me, user)) {
      setError(mt("team.forbidden"));
      return;
    }
    setBusyUserId(user.id);
    setError(null);
    setNotice(null);
    try {
      await updateTeamUser(user.id, { is_active: !user.is_active });
      setNotice(
        mt(user.is_active ? "team.deactivatedNotice" : "team.activatedNotice"),
      );
      await load("silent");
    } catch (err) {
      setError(
        friendlyApiError(err, mt("team.updateError"), {
          403: mt("team.forbidden"),
          404: mt("team.userNotFound"),
        }),
      );
    } finally {
      setBusyUserId(null);
    }
  }

  async function handleDelete(user: UserSummary) {
    if (!me || !canDeleteTeamUser(me, user)) {
      setError(mt("team.deleteForbidden"));
      return;
    }
    setBusyUserId(user.id);
    setError(null);
    setNotice(null);
    try {
      await deleteTeamUser(user.id);
      if (editingId === user.id) resetForm();
      setNotice(mt("team.deletedNotice"));
      await load("silent");
    } catch (err) {
      setError(
        friendlyApiError(err, mt("team.deleteError"), {
          403: mt("team.deleteForbidden"),
          404: mt("team.userNotFound"),
          409: mt("team.deleteConflict"),
        }),
      );
    } finally {
      setBusyUserId(null);
    }
  }

  function confirmDelete(user: UserSummary) {
    if (!me || !canDeleteTeamUser(me, user)) {
      setError(mt("team.deleteForbidden"));
      return;
    }
    Alert.alert(
      mt("team.deleteConfirmTitle"),
      mt("team.deleteConfirm", { name: user.full_name }),
      [
        { text: mt("management.cancel"), style: "cancel" },
        {
          text: mt("team.delete"),
          style: "destructive",
          onPress: () => void handleDelete(user),
        },
      ],
    );
  }

  function selectRole(nextRole: TeamUserRole) {
    setRole(nextRole);
    if (nextRole !== "COLLABORATOR") setCanManageAiInbox(false);
  }

  const submitLabel = saving
    ? editingId
      ? mt("management.saving")
      : sendInvite
        ? mt("team.inviting")
        : mt("team.creating")
    : editingId
      ? mt("team.saveChanges")
      : mt("team.createUser");

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      keyboardShouldPersistTaps="handled"
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => void load("refresh")}
          tintColor={colors.primaryText}
        />
      }
    >
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          {onBack ? (
            <Pressable onPress={onBack} hitSlop={8}>
              <Text
                style={{
                  color: colors.primaryText,
                  fontSize: 12,
                  fontWeight: "700",
                  marginBottom: 6,
                }}
              >
                {mt("management.back")}
              </Text>
            </Pressable>
          ) : null}
          <Text style={ui.title}>{mt("team.title")}</Text>
          <Text style={ui.subtitle}>{mt("team.subtitle")}</Text>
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

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : null}

      {!loading && restricted ? (
        <Text style={ui.empty}>{mt("team.restricted")}</Text>
      ) : null}

      {!loading && me && isManager ? (
        <>
          <View style={[ui.card, { marginBottom: 16 }]}>
            <View style={ui.spaceBetween}>
              <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>
                {editingId ? mt("team.editTitle") : mt("team.newTitle")}
              </Text>
              {editingId ? (
                <Pressable style={ui.buttonGhost} onPress={resetForm}>
                  <Text style={ui.buttonGhostText}>
                    {mt("team.cancelEdit")}
                  </Text>
                </Pressable>
              ) : null}
            </View>

            <Text style={[ui.label, { marginTop: 12 }]}>
              {mt("team.fullName")}
            </Text>
            <TextInput
              style={ui.input}
              value={fullName}
              onChangeText={setFullName}
              placeholder={mt("team.fullNamePlaceholder")}
              placeholderTextColor={colors.placeholder}
              maxLength={255}
            />

            <Text style={ui.label}>{mt("team.email")}</Text>
            <TextInput
              style={[ui.input, editingId ? { opacity: 0.6 } : null]}
              value={email}
              onChangeText={setEmail}
              editable={!editingId}
              keyboardType="email-address"
              autoCapitalize="none"
              autoCorrect={false}
              placeholder={mt("team.emailPlaceholder")}
              placeholderTextColor={colors.placeholder}
            />
            {editingId ? (
              <Text
                style={{
                  color: colors.muted,
                  fontSize: 11,
                  marginTop: -6,
                  marginBottom: 10,
                }}
              >
                {mt("team.emailReadonlyNote")}
              </Text>
            ) : null}

            {!editingId ? (
              <>
                <ToggleRow
                  label={mt("team.inviteLabel")}
                  checked={sendInvite}
                  onPress={() => {
                    const next = !sendInvite;
                    setSendInvite(next);
                    if (next) setPassword("");
                  }}
                />
                {sendInvite ? (
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 11,
                      lineHeight: 16,
                      marginBottom: 12,
                    }}
                  >
                    {mt("team.inviteNote")}
                  </Text>
                ) : (
                  <>
                    <Text style={ui.label}>{mt("team.password")}</Text>
                    <TextInput
                      style={ui.input}
                      value={password}
                      onChangeText={setPassword}
                      secureTextEntry
                      autoCapitalize="none"
                      autoCorrect={false}
                      maxLength={128}
                      placeholder={mt("team.passwordPlaceholder")}
                      placeholderTextColor={colors.placeholder}
                    />
                  </>
                )}
              </>
            ) : null}

            <Text style={ui.label}>{mt("team.roleLabel")}</Text>
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {roleOptions.map((option) => (
                <OptionChip
                  key={option}
                  label={roleLabel(option, locale)}
                  selected={role === option}
                  onPress={() => selectRole(option)}
                />
              ))}
            </View>

            <Text style={ui.label}>{mt("team.commissionPercent")}</Text>
            <TextInput
              style={ui.input}
              value={commissionPercentage}
              onChangeText={setCommissionPercentage}
              keyboardType="decimal-pad"
              placeholder={mt("team.commissionPercentPlaceholder")}
              placeholderTextColor={colors.placeholder}
            />

            <Text style={ui.label}>{mt("team.commissionBase")}</Text>
            <View
              style={{
                flexDirection: "row",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {(["GROSS", "NET"] as const).map((option) => (
                <View key={option} style={{ flex: 1 }}>
                  <OptionChip
                    label={mt(
                      option === "NET"
                        ? "team.commissionBaseNet"
                        : "team.commissionBaseGross",
                    )}
                    selected={commissionBase === option}
                    onPress={() => setCommissionBase(option)}
                  />
                </View>
              ))}
            </View>

            <Text style={ui.label}>{mt("team.employmentType")}</Text>
            <View
              style={{
                flexDirection: "row",
                flexWrap: "wrap",
                gap: 8,
                marginBottom: 12,
              }}
            >
              {EMPLOYMENT_OPTIONS.map((option) => (
                <OptionChip
                  key={option}
                  label={mt(
                    option === "PARTNER"
                      ? "team.employmentPartner"
                      : option === "MEI"
                        ? "team.employmentMei"
                        : "team.employmentEmployee",
                  )}
                  selected={employmentType === option}
                  onPress={() => setEmploymentType(option)}
                />
              ))}
            </View>

            {role === "COLLABORATOR" ? (
              <ToggleRow
                label={mt("team.aiInboxAccess")}
                checked={canManageAiInbox}
                onPress={() => setCanManageAiInbox((current) => !current)}
              />
            ) : null}

            <ToggleRow
              label={mt("team.productCommission")}
              checked={canEarnProductCommission}
              onPress={() => setCanEarnProductCommission((current) => !current)}
            />

            <Pressable
              disabled={saving}
              onPress={() => void handleSave()}
              style={[ui.button, saving ? ui.buttonDisabled : null]}
            >
              <Text style={ui.buttonText}>{submitLabel}</Text>
            </Pressable>
          </View>

          <View style={ui.spaceBetween}>
            <Text style={ui.sectionTitle}>{mt("team.usersTitle")}</Text>
            <Text style={{ color: colors.muted, fontSize: 11 }}>
              {mt("team.countRegistered", { count: users.length })}
            </Text>
          </View>

          {users.length === 0 ? (
            <Text style={ui.empty}>{mt("team.empty")}</Text>
          ) : (
            users.map((item) => {
              const employment = teamEmploymentLabel(
                item.employment_type,
                locale,
              );
              const canEdit = canEditTeamUser(me, item);
              const canToggle = canToggleTeamUserActive(me, item);
              const canDelete = canDeleteTeamUser(me, item);
              const busy = busyUserId === item.id;
              const isSelf = item.id === me.id;
              return (
                <View
                  key={item.id}
                  style={[
                    ui.card,
                    editingId === item.id ? { borderColor: colors.primary } : null,
                  ]}
                >
                  <View style={ui.spaceBetween}>
                    <View style={{ flex: 1 }}>
                      <View
                        style={{
                          flexDirection: "row",
                          alignItems: "center",
                          flexWrap: "wrap",
                          gap: 6,
                        }}
                      >
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 14,
                            fontWeight: "700",
                          }}
                        >
                          {item.full_name}
                        </Text>
                        {isSelf ? (
                          <Text
                            style={{
                              color: colors.primaryText,
                              backgroundColor: colors.primarySoft,
                              fontSize: 9,
                              fontWeight: "700",
                              paddingHorizontal: 6,
                              paddingVertical: 2,
                              borderRadius: 6,
                              overflow: "hidden",
                            }}
                          >
                            {mt("team.you")}
                          </Text>
                        ) : null}
                      </View>
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 11,
                          marginTop: 2,
                        }}
                      >
                        {item.email}
                      </Text>
                    </View>
                    <Text
                      style={{
                        color: item.is_active ? colors.success : colors.muted,
                        fontSize: 11,
                        fontWeight: "700",
                      }}
                    >
                      {item.is_active ? mt("team.active") : mt("team.inactive")}
                    </Text>
                  </View>
                  <View
                    style={{
                      flexDirection: "row",
                      justifyContent: "space-between",
                      alignItems: "center",
                      marginTop: 10,
                      gap: 10,
                    }}
                  >
                    <View
                      style={{
                        flex: 1,
                        flexDirection: "row",
                        alignItems: "center",
                        flexWrap: "wrap",
                        gap: 6,
                      }}
                    >
                      <Text
                        style={{
                          color: colors.primaryText,
                          fontSize: 12,
                          fontWeight: "700",
                          flexShrink: 1,
                        }}
                      >
                        {roleLabel(item.role, locale)}
                        {item.role === "COLLABORATOR" &&
                        item.can_manage_ai_inbox
                          ? ` · ${mt("team.inboxPermission")}`
                          : ""}
                      </Text>
                      {employment ? (
                        <Text
                          style={{
                            color: colors.muted,
                            backgroundColor: colors.neutralSoft,
                            fontSize: 9,
                            fontWeight: "700",
                            paddingHorizontal: 6,
                            paddingVertical: 2,
                            borderRadius: 6,
                            overflow: "hidden",
                          }}
                        >
                          {employment}
                        </Text>
                      ) : null}
                    </View>
                    <Text
                      style={{
                        color: colors.muted,
                        fontSize: 11,
                        flexShrink: 1,
                        textAlign: "right",
                      }}
                    >
                      {teamCommissionSummary(item, locale)}
                    </Text>
                  </View>

                  {canEdit || canToggle || canDelete ? (
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 8,
                        marginTop: 12,
                      }}
                    >
                      {canEdit ? (
                        <Pressable
                          disabled={busy}
                          onPress={() => startEdit(item)}
                          style={[
                            ui.buttonGhost,
                            busy ? ui.buttonDisabled : null,
                          ]}
                        >
                          <Text style={ui.buttonGhostText}>
                            {mt("team.edit")}
                          </Text>
                        </Pressable>
                      ) : null}
                      {canToggle ? (
                        <Pressable
                          disabled={busy}
                          onPress={() => void handleToggleActive(item)}
                          style={[
                            ui.buttonGhost,
                            busy ? ui.buttonDisabled : null,
                          ]}
                        >
                          <Text style={ui.buttonGhostText}>
                            {busy
                              ? mt("management.wait")
                              : item.is_active
                                ? mt("team.deactivate")
                                : mt("team.activate")}
                          </Text>
                        </Pressable>
                      ) : null}
                      {canDelete ? (
                        <Pressable
                          disabled={busy}
                          onPress={() => confirmDelete(item)}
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
                            {mt("team.delete")}
                          </Text>
                        </Pressable>
                      ) : null}
                    </View>
                  ) : null}
                </View>
              );
            })
          )}
        </>
      ) : null}
    </ScrollView>
  );
}
