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

import {
  closeCashRegisterSession,
  createFinancialEntry,
  getAccountBalances,
  getCashFlow,
  getCashRegisterSessions,
  getCommissions,
  getFinancialAccountOptions,
  getFinancialAccounts,
  getFinancialEntries,
  getTenantSettings,
  openCashRegisterSession,
  type AccountBalance,
  type CashFlow,
  type CashRegisterSession,
  type CommissionSummary,
  type FinancialAccount,
  type FinancialAccountOption,
  type FinancialCategory,
  type FinancialEntry,
  type FinancialEntryStatus,
  type FinancialEntryType,
  type Me,
} from "../api";
import { friendlyApiError, isForbiddenError } from "../errors";
import {
  accountTypeLabel,
  cashDifferenceKind,
  cashDifferenceLabel,
  cashSessionDifferenceText,
  categoriesForType,
  filterCashAccounts,
  financeCategoryLabel,
  financeEntryStatusLabel,
  financeEntryTypeLabel,
  monthLabel,
  monthRange,
  shiftMonth,
  sumMoney,
} from "../finance";
import {
  formatDateLabel,
  formatPrice,
  formatTime,
  todayInTenant,
} from "../format";
import { useI18n } from "../I18nProvider";
import { interpolate } from "../i18n";
import { normalizeMoneyInput } from "../money";
import {
  createFinancialAccount,
  deleteFinancialAccount,
  deleteFinancialEntry,
  getFinanceDre,
  getFinanceSales,
  markFinancialEntryPaid,
  updateFinancialAccount,
  updateFinancialEntry,
  type Dre,
  type FinanceAccountType,
  type FinanceSalesSummary,
} from "../modules/finance/coreApi";
import {
  DEFAULT_ENTRY_FILTERS,
  accountOptionsFromAccounts,
  buildDreRows,
  commissionEntries,
  entryTotals,
  filterEntries,
  mergeAccountBalances,
  validateAccountDraft,
  validateAccountName,
  validateEntryDraft,
  visibleFinanceSections,
  type EntryDraft,
  type EntryFilters,
  type FinanceSection,
} from "../modules/finance/coreHelpers";
import { financeTranslate } from "../modules/finance/coreI18n";
import { canAccessFinance } from "../tabs";
import { useTheme } from "../ThemeProvider";

export function FinanceScreen({
  me,
  onBack,
}: {
  me: Me;
  onBack?: () => void;
}) {
  const { colors, ui } = useTheme();
  const { t, locale } = useI18n();
  const ft = (key: string, fallback?: string) =>
    financeTranslate(locale, key, fallback);
  const allowed = canAccessFinance(me);
  const isOwner = me.role === "OWNER";
  const sections = useMemo(() => visibleFinanceSections(me.role), [me.role]);
  const [activeSection, setActiveSection] = useState<FinanceSection>(() =>
    isOwner ? "summary" : "entries",
  );
  const section: FinanceSection = sections.includes(activeSection)
    ? activeSection
    : (sections[0] ?? "entries");

  const [anchor, setAnchor] = useState(todayInTenant());
  const period = useMemo(() => monthRange(anchor), [anchor]);
  const [balances, setBalances] = useState<AccountBalance[]>([]);
  const [accounts, setAccounts] = useState<FinancialAccount[]>([]);
  const [cashFlow, setCashFlow] = useState<CashFlow | null>(null);
  const [dre, setDre] = useState<Dre | null>(null);
  const [sales, setSales] = useState<FinanceSalesSummary | null>(null);
  const [accountOptions, setAccountOptions] = useState<
    FinancialAccountOption[]
  >([]);
  const [entries, setEntries] = useState<FinancialEntry[]>([]);
  const [commissions, setCommissions] = useState<CommissionSummary | null>(
    null,
  );
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [forbidden, setForbidden] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [accountSaving, setAccountSaving] = useState(false);
  const [commissionSaving, setCommissionSaving] = useState(false);

  const [cashRegisterEnabled, setCashRegisterEnabled] = useState(false);
  const [cashSessions, setCashSessions] = useState<CashRegisterSession[]>([]);
  const [cashAccountId, setCashAccountId] = useState<string | null>(null);
  const [cashOpeningInput, setCashOpeningInput] = useState("");
  const [cashOpeningNotes, setCashOpeningNotes] = useState("");
  const [cashCounted, setCashCounted] = useState<Record<string, string>>({});
  const [cashCloseNotes, setCashCloseNotes] = useState<
    Record<string, string>
  >({});
  const [cashBusy, setCashBusy] = useState<string | null>(null);

  const [accountId, setAccountId] = useState<string | null>(null);
  const [entryType, setEntryType] = useState<FinancialEntryType>("INCOME");
  const [category, setCategory] = useState<FinancialCategory>(
    categoriesForType("INCOME")[0],
  );
  const [description, setDescription] = useState("");
  const [amountInput, setAmountInput] = useState("");
  const [entryStatus, setEntryStatus] =
    useState<FinancialEntryStatus>("PAID");
  const [entryCompetenceDate, setEntryCompetenceDate] = useState(() =>
    todayInTenant(),
  );
  const [entryCashDate, setEntryCashDate] = useState(() => todayInTenant());
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [entryFilters, setEntryFilters] = useState<EntryFilters>(() => ({
    ...DEFAULT_ENTRY_FILTERS,
  }));

  const [accountName, setAccountName] = useState("");
  const [accountType, setAccountType] = useState<FinanceAccountType>("CASH");
  const [accountInitialBalance, setAccountInitialBalance] = useState("0.00");
  const [accountIsActive, setAccountIsActive] = useState(true);
  const [editingAccountId, setEditingAccountId] = useState<string | null>(null);

  const [commissionAccountId, setCommissionAccountId] = useState<
    string | null
  >(null);
  const [commissionCollaboratorId, setCommissionCollaboratorId] =
    useState("");
  const [commissionDescription, setCommissionDescription] = useState("");
  const [commissionAmountInput, setCommissionAmountInput] = useState("");
  const [commissionCompetenceDate, setCommissionCompetenceDate] = useState(() =>
    todayInTenant(),
  );
  const [commissionStatus, setCommissionStatus] =
    useState<FinancialEntryStatus>("PAID");
  const [commissionCashDate, setCommissionCashDate] = useState(() =>
    todayInTenant(),
  );

  const categoryOptions = categoriesForType(entryType);
  const totalBalance = useMemo(
    () => sumMoney(balances.map((item) => item.balance)),
    [balances],
  );
  const openCashSessions = useMemo(
    () => cashSessions.filter((session) => session.status === "OPEN"),
    [cashSessions],
  );
  const closedCashSessions = useMemo(
    () =>
      cashSessions
        .filter((session) => session.status === "CLOSED")
        .slice(0, 5),
    [cashSessions],
  );
  const cashAccounts = useMemo(
    () => filterCashAccounts(accountOptions),
    [accountOptions],
  );
  const availableCashAccounts = useMemo(
    () =>
      cashAccounts.filter(
        (account) =>
          !openCashSessions.some(
            (session) => session.account_id === account.id,
          ),
      ),
    [cashAccounts, openCashSessions],
  );
  const effectiveCashAccountId = useMemo(() => {
    if (
      cashAccountId &&
      availableCashAccounts.some((account) => account.id === cashAccountId)
    ) {
      return cashAccountId;
    }
    return availableCashAccounts[0]?.id ?? null;
  }, [availableCashAccounts, cashAccountId]);
  const filteredEntries = useMemo(
    () => filterEntries(entries, entryFilters),
    [entries, entryFilters],
  );
  const filteredTotals = useMemo(
    () => entryTotals(filteredEntries),
    [filteredEntries],
  );
  const commissionList = useMemo(
    () => commissionEntries(entries),
    [entries],
  );
  const accountsWithBalances = useMemo(
    () => mergeAccountBalances(accounts, balances),
    [accounts, balances],
  );
  const dreRows = useMemo(() => (dre ? buildDreRows(dre) : []), [dre]);
  const accountNameById = useMemo(() => {
    const map = new Map<string, string>();
    for (const account of accounts) map.set(account.id, account.name);
    for (const option of accountOptions) map.set(option.id, option.name);
    return map;
  }, [accounts, accountOptions]);
  const hasEntryFilters =
    entryFilters.status !== "ALL" ||
    entryFilters.type !== "ALL" ||
    Boolean(entryFilters.accountId) ||
    entryFilters.query.trim().length > 0;

  const load = useCallback(
    async (isRefresh = false) => {
      if (!allowed) return;
      if (isRefresh) setRefreshing(true);
      else setLoading(true);
      try {
        if (isOwner) {
          const [
            accountData,
            balanceData,
            flowData,
            entryData,
            commissionData,
            dreData,
            salesData,
            settingsData,
            cashSessionData,
          ] = await Promise.all([
            getFinancialAccounts(),
            getAccountBalances(),
            getCashFlow(period.fromDate, period.toDate),
            getFinancialEntries(period.fromDate, period.toDate),
            getCommissions(period.fromDate, period.toDate),
            getFinanceDre(period.fromDate, period.toDate),
            getFinanceSales(period.fromDate, period.toDate),
            getTenantSettings(),
            getCashRegisterSessions({ limit: 50 }),
          ]);
          const options = accountOptionsFromAccounts(accountData);
          setAccounts(accountData);
          setBalances(balanceData);
          setCashFlow(flowData);
          setEntries(entryData);
          setCommissions(commissionData);
          setDre(dreData);
          setSales(salesData);
          setAccountOptions(options);
          setCashRegisterEnabled(Boolean(settingsData.cash_register_enabled));
          setCashSessions(cashSessionData);
          setAccountId((current) =>
            current && options.some((option) => option.id === current)
              ? current
              : (options[0]?.id ?? null),
          );
          setCommissionAccountId((current) =>
            current && options.some((option) => option.id === current)
              ? current
              : (options[0]?.id ?? null),
          );
        } else {
          const [
            optionData,
            entryData,
            commissionData,
            salesData,
            settingsData,
            cashSessionData,
          ] = await Promise.all([
            getFinancialAccountOptions(),
            getFinancialEntries(period.fromDate, period.toDate),
            getCommissions(period.fromDate, period.toDate),
            getFinanceSales(period.fromDate, period.toDate),
            getTenantSettings(),
            getCashRegisterSessions({ limit: 50 }),
          ]);
          const activeOptions = optionData.filter(
            (option) => option.is_active,
          );
          setAccounts([]);
          setBalances([]);
          setCashFlow(null);
          setDre(null);
          setEntries(entryData);
          setCommissions(commissionData);
          setSales(salesData);
          setAccountOptions(activeOptions);
          setCashRegisterEnabled(Boolean(settingsData.cash_register_enabled));
          setCashSessions(cashSessionData);
          setAccountId((current) =>
            current &&
            activeOptions.some((option) => option.id === current)
              ? current
              : (activeOptions[0]?.id ?? null),
          );
          setCommissionAccountId((current) =>
            current &&
            activeOptions.some((option) => option.id === current)
              ? current
              : (activeOptions[0]?.id ?? null),
          );
        }
        setForbidden(false);
        setError(null);
      } catch (err) {
        if (isForbiddenError(err)) {
          setForbidden(true);
          setError(null);
          setAccounts([]);
          setBalances([]);
          setCashFlow(null);
          setDre(null);
          setSales(null);
          setAccountOptions([]);
          setEntries([]);
          setCommissions(null);
        } else {
          setError(
            friendlyApiError(
              err,
              t("finance.loadError", "Falha ao carregar o financeiro."),
              {
                403: t(
                  "finance.ownerOnly",
                  "O financeiro é restrito a gestores (OWNER/ADMIN).",
                ),
              },
            ),
          );
        }
      } finally {
        setLoading(false);
        setRefreshing(false);
      }
    },
    [allowed, isOwner, period.fromDate, period.toDate, t],
  );

  useEffect(() => {
    // Carga do período selecionado.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  const ownerOnlyOverride = t(
    "finance.ownerOnly",
    "O financeiro é restrito a gestores (OWNER/ADMIN).",
  );
  const accountsOwnerOverride = ft(
    "finance.accounts.ownerOnly",
    "Contas e caixas são exclusivas do dono (OWNER).",
  );

  function entryValidationMessage(code: string): string {
    if (code === "account") {
      return t(
        "finance.selectAccount",
        "Selecione uma conta/caixa para o lançamento.",
      );
    }
    if (code === "amount") {
      return t(
        "finance.invalidAmount",
        "Informe um valor válido e maior que zero.",
      );
    }
    if (code === "description") {
      return t(
        "finance.invalidDescription",
        "Informe uma descrição com pelo menos 2 caracteres.",
      );
    }
    if (code === "category") {
      return ft(
        "finance.entries.invalidCategory",
        "Categoria incompatível com o tipo do lançamento.",
      );
    }
    return ft(
      "finance.entries.invalidDate",
      "Informe uma data válida no formato AAAA-MM-DD.",
    );
  }

  function resetEntryForm() {
    setEditingEntryId(null);
    setEntryType("INCOME");
    setCategory(categoriesForType("INCOME")[0]);
    setDescription("");
    setAmountInput("");
    setEntryStatus("PAID");
    setEntryCompetenceDate(todayInTenant());
    setEntryCashDate(todayInTenant());
  }

  function startEditEntry(entry: FinancialEntry) {
    setActiveSection("entries");
    setEditingEntryId(entry.id);
    setAccountId(entry.account_id);
    setEntryType(entry.type);
    setCategory(entry.category);
    setDescription(entry.description);
    setAmountInput(entry.amount);
    setEntryStatus(entry.status);
    setEntryCompetenceDate(entry.competence_date);
    setEntryCashDate(entry.cash_date ?? entry.competence_date);
    setError(null);
    setNotice(null);
  }

  async function handleSaveEntry() {
    const draft: EntryDraft = {
      accountId,
      type: entryType,
      category,
      description,
      amount: amountInput,
      competenceDate: entryCompetenceDate,
      status: entryStatus,
      cashDate: entryCashDate,
    };
    const validation = validateEntryDraft(draft);
    if (!validation.ok) {
      setError(entryValidationMessage(validation.code));
      return;
    }
    const editing = editingEntryId !== null;
    setSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (editingEntryId) {
        await updateFinancialEntry(editingEntryId, validation.payload);
      } else {
        await createFinancialEntry({
          ...validation.payload,
          type: entryType,
        });
      }
      resetEntryForm();
      setNotice(
        editing
          ? ft("finance.entries.updated", "Lançamento atualizado.")
          : t("finance.entryRegistered", "Lançamento registrado."),
      );
      await load();
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          editing
            ? ft(
                "finance.entries.saveError",
                "Não foi possível salvar o lançamento.",
              )
            : t(
                "finance.createError",
                "Não foi possível registrar o lançamento.",
              ),
          { 403: ownerOnlyOverride },
        ),
      );
    } finally {
      setSaving(false);
    }
  }

  async function handleDeleteEntry(
    entry: FinancialEntry,
    doneMessage: string,
    errorFallback: string,
  ) {
    if (actionBusy) return;
    setActionBusy(`entry-delete-${entry.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteFinancialEntry(entry.id);
      if (editingEntryId === entry.id) resetEntryForm();
      await load();
      setNotice(doneMessage);
    } catch (err) {
      setError(
        friendlyApiError(err, errorFallback, { 403: ownerOnlyOverride }),
      );
    } finally {
      setActionBusy(null);
    }
  }

  function confirmDeleteEntry(entry: FinancialEntry) {
    Alert.alert(
      ft("finance.entries.deleteTitle", "Excluir lançamento"),
      interpolate(
        ft(
          "finance.entries.deleteConfirm",
          'Excluir o lançamento "{description}"?',
        ),
        { description: entry.description },
      ),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: t("common.delete", "Excluir"),
          style: "destructive",
          onPress: () => {
            void handleDeleteEntry(
              entry,
              ft("finance.entries.deleted", "Lançamento excluído."),
              ft(
                "finance.entries.deleteError",
                "Não foi possível excluir o lançamento.",
              ),
            );
          },
        },
      ],
    );
  }

  async function handleMarkEntryPaid(
    entry: FinancialEntry,
    doneMessage: string,
    errorFallback: string,
  ) {
    if (actionBusy) return;
    setActionBusy(`entry-paid-${entry.id}`);
    setError(null);
    setNotice(null);
    try {
      await markFinancialEntryPaid(entry.id, todayInTenant());
      await load();
      setNotice(doneMessage);
    } catch (err) {
      setError(
        friendlyApiError(err, errorFallback, { 403: ownerOnlyOverride }),
      );
    } finally {
      setActionBusy(null);
    }
  }

  function resetAccountForm() {
    setEditingAccountId(null);
    setAccountName("");
    setAccountType("CASH");
    setAccountInitialBalance("0.00");
    setAccountIsActive(true);
  }

  function startEditAccount(account: FinancialAccount) {
    setEditingAccountId(account.id);
    setAccountName(account.name);
    setAccountType(account.type);
    setAccountInitialBalance(account.initial_balance);
    setAccountIsActive(account.is_active);
    setError(null);
    setNotice(null);
  }

  function accountValidationMessage(code: string): string {
    return code === "initialBalance"
      ? ft(
          "finance.accounts.invalidInitialBalance",
          "Informe um saldo inicial válido (igual ou maior que zero).",
        )
      : ft(
          "finance.accounts.invalidName",
          "Informe um nome com pelo menos 2 caracteres.",
        );
  }

  async function handleSaveAccount() {
    let name: string;
    let payload: {
      name: string;
      type: FinanceAccountType;
      initial_balance: string;
    } | null = null;
    if (editingAccountId) {
      const validated = validateAccountName(accountName);
      if (!validated) {
        setError(
          ft(
            "finance.accounts.invalidName",
            "Informe um nome com pelo menos 2 caracteres.",
          ),
        );
        return;
      }
      name = validated;
    } else {
      const validation = validateAccountDraft({
        name: accountName,
        type: accountType,
        initialBalance: accountInitialBalance,
      });
      if (!validation.ok) {
        setError(accountValidationMessage(validation.code));
        return;
      }
      payload = validation.payload;
      name = validation.payload.name;
    }
    const editing = editingAccountId !== null;
    setAccountSaving(true);
    setError(null);
    setNotice(null);
    try {
      if (editingAccountId) {
        await updateFinancialAccount(editingAccountId, {
          name,
          is_active: accountIsActive,
        });
      } else if (payload) {
        await createFinancialAccount(payload);
      }
      resetAccountForm();
      setNotice(
        editing
          ? ft("finance.accounts.updated", "Conta atualizada.")
          : ft("finance.accounts.created", "Conta cadastrada."),
      );
      await load();
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          ft(
            "finance.accounts.saveError",
            "Não foi possível salvar a conta.",
          ),
          { 403: accountsOwnerOverride },
        ),
      );
    } finally {
      setAccountSaving(false);
    }
  }

  async function handleToggleAccountActive(account: FinancialAccount) {
    if (actionBusy) return;
    setActionBusy(`account-toggle-${account.id}`);
    setError(null);
    setNotice(null);
    try {
      const updated = await updateFinancialAccount(account.id, {
        is_active: !account.is_active,
      });
      if (editingAccountId === account.id) {
        setAccountIsActive(updated.is_active);
      }
      await load();
      setNotice(ft("finance.accounts.updated", "Conta atualizada."));
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          ft(
            "finance.accounts.saveError",
            "Não foi possível salvar a conta.",
          ),
          { 403: accountsOwnerOverride },
        ),
      );
    } finally {
      setActionBusy(null);
    }
  }

  async function handleDeleteAccount(account: FinancialAccount) {
    if (actionBusy) return;
    setActionBusy(`account-delete-${account.id}`);
    setError(null);
    setNotice(null);
    try {
      await deleteFinancialAccount(account.id);
      if (editingAccountId === account.id) resetAccountForm();
      await load();
      setNotice(ft("finance.accounts.deleted", "Conta excluída."));
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          ft(
            "finance.accounts.deleteError",
            "Não foi possível excluir a conta.",
          ),
          { 403: accountsOwnerOverride },
        ),
      );
    } finally {
      setActionBusy(null);
    }
  }

  function confirmDeleteAccount(account: FinancialAccount) {
    Alert.alert(
      ft("finance.accounts.deleteTitle", "Excluir conta/caixa"),
      interpolate(
        ft(
          "finance.accounts.deleteConfirm",
          'Excluir a conta "{name}"? Contas com lançamentos não podem ser excluídas.',
        ),
        { name: account.name },
      ),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: t("common.delete", "Excluir"),
          style: "destructive",
          onPress: () => {
            void handleDeleteAccount(account);
          },
        },
      ],
    );
  }

  function resolveCommissionDescription(): string {
    const trimmed = commissionDescription.trim();
    if (trimmed) return trimmed;
    const collaborator = commissions?.items.find(
      (item) => item.collaborator_id === commissionCollaboratorId,
    );
    if (collaborator) {
      return interpolate(
        ft("finance.commissions.autoDescription", "Comissão - {name}"),
        { name: collaborator.collaborator_name },
      );
    }
    return ft("finance.commissions.defaultDescription", "Comissão");
  }

  async function handleCreateCommission() {
    const draft: EntryDraft = {
      accountId: commissionAccountId,
      type: "EXPENSE",
      category: "COMMISSION",
      description: resolveCommissionDescription(),
      amount: commissionAmountInput,
      competenceDate: commissionCompetenceDate,
      status: commissionStatus,
      cashDate: commissionCashDate,
    };
    const validation = validateEntryDraft(draft);
    if (!validation.ok) {
      if (validation.code === "account") {
        setError(
          ft(
            "finance.commissions.needAccount",
            "Selecione uma conta/caixa para a comissão.",
          ),
        );
      } else if (validation.code === "amount") {
        setError(
          ft(
            "finance.commissions.invalidAmount",
            "Informe um valor válido e maior que zero.",
          ),
        );
      } else if (validation.code === "description") {
        setError(
          t(
            "finance.invalidDescription",
            "Informe uma descrição com pelo menos 2 caracteres.",
          ),
        );
      } else {
        setError(
          ft(
            "finance.commissions.invalidDate",
            "Informe uma data válida no formato AAAA-MM-DD.",
          ),
        );
      }
      return;
    }
    setCommissionSaving(true);
    setError(null);
    setNotice(null);
    try {
      await createFinancialEntry({
        ...validation.payload,
        type: "EXPENSE",
      });
      setCommissionDescription("");
      setCommissionAmountInput("");
      setNotice(
        ft(
          "finance.commissions.createdNotice",
          "Despesa de comissão registrada.",
        ),
      );
      await load();
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          ft(
            "finance.commissions.createError",
            "Não foi possível registrar a comissão.",
          ),
          { 403: ownerOnlyOverride },
        ),
      );
    } finally {
      setCommissionSaving(false);
    }
  }

  function confirmDeleteCommission(entry: FinancialEntry) {
    Alert.alert(
      ft("finance.commissions.deleteTitle", "Excluir comissão"),
      interpolate(
        ft(
          "finance.commissions.deleteConfirm",
          'Excluir a despesa de comissão "{description}"?',
        ),
        { description: entry.description },
      ),
      [
        { text: t("common.cancel", "Cancelar"), style: "cancel" },
        {
          text: t("common.delete", "Excluir"),
          style: "destructive",
          onPress: () => {
            void handleDeleteEntry(
              entry,
              ft("finance.commissions.deleted", "Comissão excluída."),
              ft(
                "finance.commissions.deleteError",
                "Não foi possível excluir a comissão.",
              ),
            );
          },
        },
      ],
    );
  }

  async function handleOpenCashSession() {
    if (!effectiveCashAccountId) {
      setError(
        t(
          "finance.cashRegister.selectAccount",
          "Selecione uma conta/caixa.",
        ),
      );
      return;
    }
    if (!cashOpeningInput.trim()) {
      setError(
        t(
          "finance.cashRegister.invalidAmount",
          "Informe um valor válido igual ou maior que zero.",
        ),
      );
      return;
    }
    const amount = normalizeMoneyInput(cashOpeningInput, { allowZero: true });
    if (!amount) {
      setError(
        t(
          "finance.cashRegister.invalidAmount",
          "Informe um valor válido igual ou maior que zero.",
        ),
      );
      return;
    }
    setCashBusy("open");
    setError(null);
    setNotice(null);
    try {
      await openCashRegisterSession({
        account_id: effectiveCashAccountId,
        opening_amount: amount,
        notes: cashOpeningNotes.trim() || null,
      });
      setCashOpeningInput("");
      setCashOpeningNotes("");
      setNotice(t("finance.cashRegister.opened", "Caixa aberto."));
      await load();
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          t("finance.cashRegister.openError", "Não foi possível abrir o caixa."),
        ),
      );
    } finally {
      setCashBusy(null);
    }
  }

  async function handleCloseCashSession(sessionId: string) {
    const raw = cashCounted[sessionId] ?? "";
    if (!raw.trim()) {
      setError(
        t(
          "finance.cashRegister.invalidAmount",
          "Informe um valor válido igual ou maior que zero.",
        ),
      );
      return;
    }
    const amount = normalizeMoneyInput(raw, { allowZero: true });
    if (!amount) {
      setError(
        t(
          "finance.cashRegister.invalidAmount",
          "Informe um valor válido igual ou maior que zero.",
        ),
      );
      return;
    }
    setCashBusy(sessionId);
    setError(null);
    setNotice(null);
    try {
      const closed = await closeCashRegisterSession(sessionId, {
        counted_amount: amount,
        notes: (cashCloseNotes[sessionId] ?? "").trim() || null,
      });
      setCashCounted((current) => ({ ...current, [sessionId]: "" }));
      setCashCloseNotes((current) => ({ ...current, [sessionId]: "" }));
      const difference = cashSessionDifferenceText(
        closed,
        (value) => formatPrice(value),
        locale,
      );
      const label = cashDifferenceLabel(closed.difference_amount, locale);
      setNotice(
        difference
          ? `${t("finance.cashRegister.closed", "Caixa fechado.")} ${label}: ${difference}`
          : t("finance.cashRegister.closed", "Caixa fechado."),
      );
      await load();
    } catch (err) {
      setError(
        friendlyApiError(
          err,
          t(
            "finance.cashRegister.closeError",
            "Não foi possível fechar o caixa.",
          ),
        ),
      );
    } finally {
      setCashBusy(null);
    }
  }

  if (!allowed || forbidden) {
    return (
      <View style={[ui.screen, { padding: 18 }]}>
        {onBack ? (
          <Pressable
            accessibilityRole="button"
            onPress={onBack}
            style={{ alignSelf: "flex-start", marginBottom: 8 }}
          >
            <Text
              style={{
                color: colors.primaryText,
                fontSize: 13,
                fontWeight: "700",
              }}
            >
              {ft("finance.back", "← Voltar")}
            </Text>
          </Pressable>
        ) : null}
        <Text style={ui.title}>
          {t("finance.title", "Financeiro e caixa")}
        </Text>
        <Text style={[ui.empty, { marginTop: 12 }]}>
          {t(
            "finance.restrictedText",
            "Acesso restrito a gestores (OWNER/ADMIN). Colaboradores não visualizam dados financeiros.",
          )}
        </Text>
      </View>
    );
  }

  return (
    <ScrollView
      style={ui.screen}
      contentContainerStyle={ui.scroll}
      refreshControl={
        <RefreshControl
          refreshing={refreshing}
          onRefresh={() => load(true)}
          tintColor={colors.primaryText}
        />
      }
    >
      <View style={ui.header}>
        <View style={{ flex: 1 }}>
          {onBack ? (
            <Pressable
              accessibilityRole="button"
              onPress={onBack}
              style={{ alignSelf: "flex-start", marginBottom: 6 }}
            >
              <Text
                style={{
                  color: colors.primaryText,
                  fontSize: 13,
                  fontWeight: "700",
                }}
              >
                {ft("finance.back", "← Voltar")}
              </Text>
            </Pressable>
          ) : null}
          <Text style={ui.title}>
            {t("finance.title", "Financeiro e caixa")}
          </Text>
          <Text style={ui.subtitle}>
            {isOwner
              ? t(
                  "finance.subtitle",
                  "Fluxo de caixa, saldos, lançamentos e comissões da clínica.",
                )
              : t(
                  "finance.subtitleAdmin",
                  "Lançamentos e comissões da clínica.",
                )}
          </Text>
        </View>
      </View>

      <ScrollView
        horizontal
        showsHorizontalScrollIndicator={false}
        style={{ marginBottom: 14 }}
        contentContainerStyle={{ gap: 8 }}
      >
        {sections.map((item) => {
          const selected = section === item;
          return (
            <Pressable
              key={item}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              onPress={() => {
                setActiveSection(item);
                setError(null);
                setNotice(null);
              }}
              style={[
                ui.buttonGhost,
                {
                  borderColor: selected ? colors.primary : colors.border,
                  backgroundColor: selected
                    ? colors.primarySoft
                    : "transparent",
                },
              ]}
            >
              <Text
                style={[
                  ui.buttonGhostText,
                  selected ? { color: colors.primaryText } : null,
                ]}
              >
                {ft(`finance.section.${item}`, item)}
              </Text>
            </Pressable>
          );
        })}
      </ScrollView>

      {section !== "accounts" ? (
        <View
          style={{
            flexDirection: "row",
            alignItems: "center",
            gap: 8,
            marginBottom: 14,
          }}
        >
          <Pressable
            style={ui.buttonGhost}
            onPress={() => setAnchor(shiftMonth(anchor, -1))}
          >
            <Text style={ui.buttonGhostText}>←</Text>
          </Pressable>
          <View style={[ui.buttonGhost, { flex: 1 }]}>
            <Text style={ui.buttonGhostText}>
              {monthLabel(anchor, locale)}
            </Text>
          </View>
          <Pressable
            style={ui.buttonGhost}
            onPress={() => setAnchor(shiftMonth(anchor, 1))}
          >
            <Text style={ui.buttonGhostText}>→</Text>
          </Pressable>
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

      {loading ? (
        <ActivityIndicator
          style={{ marginVertical: 24 }}
          color={colors.primaryText}
        />
      ) : (
        <>
          {section === "summary" ? (
            <>
              {cashRegisterEnabled ? (
                <>
                  <Text style={ui.sectionTitle}>
                    {t(
                      "finance.cashRegister.title",
                      "Abertura e fechamento de caixa",
                    )}
                  </Text>
                  {openCashSessions.length === 0 ? (
                    <Text style={[ui.empty, { marginBottom: 10 }]}>
                      {t(
                        "finance.cashRegister.emptyOpen",
                        "Nenhum caixa aberto no momento.",
                      )}
                    </Text>
                  ) : (
                    openCashSessions.map((session) => {
                      const rows: [string, string][] = [
                        [
                          t(
                            "finance.cashRegister.openingAmount",
                            "Fundo de troca (R$)",
                          ),
                          formatPrice(session.opening_amount),
                        ],
                        [
                          t("finance.cashRegister.inflows", "Entradas"),
                          formatPrice(session.inflows),
                        ],
                        [
                          t("finance.cashRegister.outflows", "Saídas"),
                          formatPrice(session.outflows),
                        ],
                        [
                          t(
                            "finance.cashRegister.expected",
                            "Esperado em caixa",
                          ),
                          formatPrice(session.expected_amount),
                        ],
                      ];
                      const busy = cashBusy === session.id;
                      return (
                        <View
                          key={session.id}
                          style={[ui.card, { marginBottom: 12 }]}
                        >
                          <Text
                            style={{
                              color: colors.text,
                              fontSize: 14,
                              fontWeight: "800",
                            }}
                          >
                            {session.account_name}
                          </Text>
                          <Text
                            style={{
                              color: colors.muted,
                              fontSize: 11,
                              marginTop: 2,
                              marginBottom: 8,
                            }}
                          >
                            {interpolate(
                              t(
                                "finance.cashRegister.openedAt",
                                "Aberto em {date}",
                              ),
                              {
                                date: formatDateLabel(
                                  session.opened_at.slice(0, 10),
                                ),
                              },
                            )}
                          </Text>
                          {rows.map(([label, value]) => (
                            <View key={label} style={ui.spaceBetween}>
                              <Text
                                style={{ color: colors.muted, fontSize: 11 }}
                              >
                                {label}
                              </Text>
                              <Text
                                style={{
                                  color: colors.text,
                                  fontSize: 12,
                                  fontWeight: "700",
                                }}
                              >
                                {value}
                              </Text>
                            </View>
                          ))}
                          <Text style={ui.label}>
                            {t(
                              "finance.cashRegister.counted",
                              "Contagem física (R$)",
                            )}
                          </Text>
                          <TextInput
                            style={ui.input}
                            value={cashCounted[session.id] ?? ""}
                            onChangeText={(value) =>
                              setCashCounted((current) => ({
                                ...current,
                                [session.id]: value,
                              }))
                            }
                            keyboardType="decimal-pad"
                            placeholder={t("common.moneyPlaceholder", "0,00")}
                            placeholderTextColor={colors.placeholder}
                          />
                          <Text style={ui.label}>
                            {t(
                              "finance.cashRegister.closeNotes",
                              "Observação do fechamento (opcional)",
                            )}
                          </Text>
                          <TextInput
                            style={ui.input}
                            value={cashCloseNotes[session.id] ?? ""}
                            onChangeText={(value) =>
                              setCashCloseNotes((current) => ({
                                ...current,
                                [session.id]: value,
                              }))
                            }
                            placeholderTextColor={colors.placeholder}
                          />
                          <Pressable
                            disabled={cashBusy !== null}
                            onPress={() =>
                              void handleCloseCashSession(session.id)
                            }
                            style={[
                              ui.button,
                              cashBusy !== null ? ui.buttonDisabled : null,
                            ]}
                          >
                            <Text style={ui.buttonText}>
                              {busy
                                ? t(
                                    "finance.cashRegister.closingNow",
                                    "Fechando…",
                                  )
                                : t(
                                    "finance.cashRegister.closeButton",
                                    "Fechar caixa",
                                  )}
                            </Text>
                          </Pressable>
                        </View>
                      );
                    })
                  )}

                  {availableCashAccounts.length > 0 ? (
                    <View style={[ui.card, { marginBottom: 16 }]}>
                      <Text style={ui.sectionTitle}>
                        {t("finance.cashRegister.openTitle", "Abrir caixa")}
                      </Text>
                      <Text style={ui.label}>
                        {t(
                          "finance.cashRegister.account",
                          "Conta / caixa físico",
                        )}
                      </Text>
                      <View
                        style={{
                          flexDirection: "row",
                          flexWrap: "wrap",
                          gap: 8,
                          marginBottom: 12,
                        }}
                      >
                        {availableCashAccounts.map((account) => {
                          const selected =
                            effectiveCashAccountId === account.id;
                          return (
                            <Pressable
                              key={account.id}
                              onPress={() => setCashAccountId(account.id)}
                              style={[
                                ui.buttonGhost,
                                {
                                  borderColor: selected
                                    ? colors.primary
                                    : colors.border,
                                  backgroundColor: selected
                                    ? colors.primarySoft
                                    : "transparent",
                                },
                              ]}
                            >
                              <Text
                                style={[
                                  ui.buttonGhostText,
                                  selected
                                    ? { color: colors.primaryText }
                                    : null,
                                ]}
                              >
                                {account.name}
                              </Text>
                            </Pressable>
                          );
                        })}
                      </View>
                      <Text style={ui.label}>
                        {t(
                          "finance.cashRegister.openingAmount",
                          "Fundo de troca (R$)",
                        )}
                      </Text>
                      <TextInput
                        style={ui.input}
                        value={cashOpeningInput}
                        onChangeText={setCashOpeningInput}
                        keyboardType="decimal-pad"
                        placeholder={t("common.moneyPlaceholder", "0,00")}
                        placeholderTextColor={colors.placeholder}
                      />
                      <Text style={ui.label}>
                        {t(
                          "finance.cashRegister.notes",
                          "Observação (opcional)",
                        )}
                      </Text>
                      <TextInput
                        style={ui.input}
                        value={cashOpeningNotes}
                        onChangeText={setCashOpeningNotes}
                        placeholderTextColor={colors.placeholder}
                      />
                      <Pressable
                        disabled={cashBusy !== null}
                        onPress={() => void handleOpenCashSession()}
                        style={[
                          ui.button,
                          cashBusy !== null ? ui.buttonDisabled : null,
                        ]}
                      >
                        <Text style={ui.buttonText}>
                          {cashBusy === "open"
                            ? t(
                                "finance.cashRegister.openingNow",
                                "Abrindo…",
                              )
                            : t(
                                "finance.cashRegister.openButton",
                                "Abrir caixa",
                              )}
                        </Text>
                      </Pressable>
                    </View>
                  ) : null}

                  {closedCashSessions.length > 0 ? (
                    <>
                      <Text style={ui.sectionTitle}>
                        {t(
                          "finance.cashRegister.historyTitle",
                          "Últimos fechamentos",
                        )}
                      </Text>
                      {closedCashSessions.map((session) => {
                        const kind = cashDifferenceKind(
                          session.difference_amount,
                        );
                        const tone =
                          kind === "positive"
                            ? colors.success
                            : kind === "negative"
                              ? colors.danger
                              : colors.muted;
                        return (
                          <View key={session.id} style={ui.card}>
                            <View style={ui.spaceBetween}>
                              <View style={{ flex: 1 }}>
                                <Text
                                  style={{
                                    color: colors.text,
                                    fontSize: 13,
                                    fontWeight: "700",
                                  }}
                                >
                                  {session.account_name}
                                </Text>
                                <Text
                                  style={{
                                    color: colors.muted,
                                    fontSize: 10,
                                    marginTop: 2,
                                  }}
                                >
                                  {formatDateLabel(
                                    (
                                      session.closed_at ?? session.opened_at
                                    ).slice(0, 10),
                                  )}{" "}
                                  ·{" "}
                                  {t(
                                    "finance.cashRegister.expected",
                                    "Esperado em caixa",
                                  )}{" "}
                                  {formatPrice(session.expected_amount)} ·{" "}
                                  {t(
                                    "finance.cashRegister.counted",
                                    "Contagem física (R$)",
                                  )}{" "}
                                  {session.counted_amount
                                    ? formatPrice(session.counted_amount)
                                    : "—"}
                                </Text>
                              </View>
                              <Text
                                style={{
                                  color: tone,
                                  fontSize: 12,
                                  fontWeight: "800",
                                }}
                              >
                                {cashSessionDifferenceText(
                                  session,
                                  (value) => formatPrice(value),
                                  locale,
                                )}
                              </Text>
                            </View>
                          </View>
                        );
                      })}
                    </>
                  ) : null}
                </>
              ) : !isOwner ? (
                <Text style={[ui.empty, { marginBottom: 12 }]}>
                  {ft(
                    "finance.summary.adminHint",
                    "Fluxo de caixa e saldos são exclusivos do dono (OWNER). O caixa do dia continua disponível para gestores.",
                  )}
                </Text>
              ) : null}

              {isOwner ? (
                <>
                  <Text style={ui.sectionTitle}>
                    {t("finance.cashFlow", "Fluxo de caixa")}
                  </Text>
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginBottom: 16,
                    }}
                  >
                    <SummaryCard
                      label={t("finance.openingBalance", "Saldo inicial")}
                      value={formatPrice(cashFlow?.opening_balance ?? "0.00")}
                    />
                    <SummaryCard
                      label={t("finance.inflows", "Entradas")}
                      value={formatPrice(cashFlow?.inflows ?? "0.00")}
                      tone={colors.success}
                    />
                    <SummaryCard
                      label={t("finance.outflows", "Saídas")}
                      value={formatPrice(cashFlow?.outflows ?? "0.00")}
                      tone={colors.danger}
                    />
                    <SummaryCard
                      label={t("finance.closingBalance", "Saldo final")}
                      value={formatPrice(cashFlow?.closing_balance ?? "0.00")}
                      tone={colors.primaryText}
                    />
                  </View>

                  <Text style={ui.sectionTitle}>
                    {interpolate(
                      t("finance.balancesTitle", "Saldo em contas · {total}"),
                      { total: formatPrice(totalBalance) },
                    )}
                  </Text>
                  {balances.length === 0 ? (
                    <Text style={[ui.empty, { marginBottom: 16 }]}>
                      {t(
                        "finance.noAccounts",
                        "Nenhuma conta/caixa cadastrada.",
                      )}
                    </Text>
                  ) : (
                    balances.map((account) => (
                      <View key={account.account_id} style={ui.card}>
                        <View style={ui.spaceBetween}>
                          <View style={{ flex: 1 }}>
                            <Text
                              style={{
                                color: colors.text,
                                fontSize: 13,
                                fontWeight: "700",
                              }}
                            >
                              {account.name}
                            </Text>
                            <Text
                              style={{
                                color: colors.muted,
                                fontSize: 11,
                                marginTop: 2,
                              }}
                            >
                              {interpolate(
                                t(
                                  "finance.accountLine",
                                  "{type} · inicial {amount}",
                                ),
                                {
                                  type: accountTypeLabel(
                                    account.type,
                                    locale,
                                  ),
                                  amount: formatPrice(account.initial_balance),
                                },
                              )}
                            </Text>
                          </View>
                          <Text
                            style={{
                              color: colors.success,
                              fontSize: 14,
                              fontWeight: "800",
                            }}
                          >
                            {formatPrice(account.balance)}
                          </Text>
                        </View>
                      </View>
                    ))
                  )}
                </>
              ) : null}
            </>
          ) : null}

          {section === "entries" ? (
            <>
              <View style={ui.card}>
                <View style={ui.spaceBetween}>
                  <Text style={ui.sectionTitle}>
                    {editingEntryId
                      ? ft("finance.entries.editTitle", "Editar lançamento")
                      : t("finance.newEntry", "Novo lançamento")}
                  </Text>
                  {editingEntryId ? (
                    <Pressable
                      accessibilityRole="button"
                      onPress={() => {
                        resetEntryForm();
                        setError(null);
                      }}
                      style={[
                        ui.buttonGhost,
                        { paddingVertical: 5, paddingHorizontal: 10 },
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>
                        {ft(
                          "finance.entries.cancelEdit",
                          "Cancelar edição",
                        )}
                      </Text>
                    </Pressable>
                  ) : null}
                </View>
                <Text style={ui.label}>{t("finance.type", "Tipo")}</Text>
                <View
                  style={{
                    flexDirection: "row",
                    gap: 8,
                    marginBottom: editingEntryId ? 6 : 12,
                  }}
                >
                  {(["INCOME", "EXPENSE"] as FinancialEntryType[]).map(
                    (type) => {
                      const selected = entryType === type;
                      return (
                        <Pressable
                          key={type}
                          disabled={editingEntryId !== null}
                          onPress={() => {
                            setEntryType(type);
                            setCategory(categoriesForType(type)[0]);
                          }}
                          style={[
                            ui.buttonGhost,
                            {
                              flex: 1,
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                            editingEntryId !== null
                              ? ui.buttonDisabled
                              : null,
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected
                                ? { color: colors.primaryText }
                                : null,
                            ]}
                          >
                            {financeEntryTypeLabel(type, locale)}
                          </Text>
                        </Pressable>
                      );
                    },
                  )}
                </View>
                {editingEntryId ? (
                  <Text
                    style={{
                      color: colors.muted,
                      fontSize: 10,
                      marginBottom: 10,
                    }}
                  >
                    {ft(
                      "finance.entries.typeLocked",
                      "O tipo não pode ser alterado em um lançamento existente.",
                    )}
                  </Text>
                ) : null}

                <Text style={ui.label}>
                  {t("finance.account", "Conta / caixa")}
                </Text>
                {accountOptions.length === 0 ? (
                  <Text style={[ui.empty, { marginBottom: 12 }]}>
                    {t(
                      "finance.noAccountsWeb",
                      "Cadastre uma conta/caixa no painel web para lançar entradas e saídas.",
                    )}
                  </Text>
                ) : (
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginBottom: 12,
                    }}
                  >
                    {accountOptions.map((account) => {
                      const selected = accountId === account.id;
                      return (
                        <Pressable
                          key={account.id}
                          onPress={() => setAccountId(account.id)}
                          style={[
                            ui.buttonGhost,
                            {
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected ? { color: colors.primaryText } : null,
                            ]}
                          >
                            {account.name}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                )}

                <Text style={ui.label}>
                  {t("finance.categoryLabel", "Categoria")}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  {categoryOptions.map((option) => {
                    const selected = category === option;
                    return (
                      <Pressable
                        key={option}
                        onPress={() => setCategory(option)}
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            selected ? { color: colors.primaryText } : null,
                          ]}
                        >
                          {financeCategoryLabel(option, locale)}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>

                <Text style={ui.label}>
                  {t("finance.description", "Descrição")}
                </Text>
                <TextInput
                  style={ui.input}
                  value={description}
                  onChangeText={setDescription}
                  placeholder={t(
                    "finance.descriptionPlaceholder",
                    "Ex.: compra de insumos",
                  )}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>{t("finance.amount", "Valor")}</Text>
                <TextInput
                  style={ui.input}
                  value={amountInput}
                  onChangeText={setAmountInput}
                  keyboardType="decimal-pad"
                  placeholder={t("common.moneyPlaceholder", "0,00")}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>
                  {ft("finance.entries.competence", "Competência (AAAA-MM-DD)")}
                </Text>
                <TextInput
                  style={ui.input}
                  value={entryCompetenceDate}
                  onChangeText={setEntryCompetenceDate}
                  autoCapitalize="none"
                  placeholder={ft("finance.entries.datePlaceholder", "AAAA-MM-DD")}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>{t("finance.status", "Status")}</Text>
                <View
                  style={{ flexDirection: "row", gap: 8, marginBottom: 12 }}
                >
                  {(["PAID", "PENDING"] as FinancialEntryStatus[]).map(
                    (status) => {
                      const selected = entryStatus === status;
                      return (
                        <Pressable
                          key={status}
                          onPress={() => setEntryStatus(status)}
                          style={[
                            ui.buttonGhost,
                            {
                              flex: 1,
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected
                                ? { color: colors.primaryText }
                                : null,
                            ]}
                          >
                            {financeEntryStatusLabel(status, locale)}
                          </Text>
                        </Pressable>
                      );
                    },
                  )}
                </View>
                {entryStatus === "PAID" ? (
                  <>
                    <Text style={ui.label}>
                      {ft(
                        "finance.entries.cashDate",
                        "Data de pagamento (AAAA-MM-DD)",
                      )}
                    </Text>
                    <TextInput
                      style={ui.input}
                      value={entryCashDate}
                      onChangeText={setEntryCashDate}
                      autoCapitalize="none"
                      placeholder={ft(
                        "finance.entries.datePlaceholder",
                        "AAAA-MM-DD",
                      )}
                      placeholderTextColor={colors.placeholder}
                    />
                  </>
                ) : null}
                <Pressable
                  disabled={saving || accountOptions.length === 0}
                  onPress={() => void handleSaveEntry()}
                  style={[
                    ui.button,
                    saving || accountOptions.length === 0
                      ? ui.buttonDisabled
                      : null,
                  ]}
                >
                  <Text style={ui.buttonText}>
                    {saving
                      ? editingEntryId
                        ? ft("finance.entries.saving", "Salvando…")
                        : t("finance.registering", "Registrando…")
                      : editingEntryId
                        ? ft(
                            "finance.entries.saveChanges",
                            "Salvar alterações",
                          )
                        : t("finance.register", "Registrar lançamento")}
                  </Text>
                </Pressable>
              </View>

              <View style={[ui.card, { marginTop: 4 }]}>
                <View style={ui.spaceBetween}>
                  <Text style={ui.sectionTitle}>
                    {interpolate(
                      ft(
                        "finance.entries.count",
                        "{count} lançamento(s)",
                      ),
                      { count: filteredEntries.length },
                    )}
                  </Text>
                  {hasEntryFilters ? (
                    <Pressable
                      accessibilityRole="button"
                      onPress={() =>
                        setEntryFilters({ ...DEFAULT_ENTRY_FILTERS })
                      }
                      style={[
                        ui.buttonGhost,
                        { paddingVertical: 5, paddingHorizontal: 10 },
                      ]}
                    >
                      <Text style={ui.buttonGhostText}>
                        {ft(
                          "finance.entries.clearFilters",
                          "Limpar filtros",
                        )}
                      </Text>
                    </Pressable>
                  ) : null}
                </View>
                <Text style={ui.label}>
                  {ft("finance.entries.filtersTitle", "Filtros")}
                </Text>
                <Text
                  style={{
                    color: colors.label,
                    fontSize: 11,
                    fontWeight: "600",
                    marginBottom: 4,
                  }}
                >
                  {t("finance.status", "Status")}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 10,
                  }}
                >
                  {(["ALL", "PENDING", "PAID"] as const).map((status) => {
                    const selected = entryFilters.status === status;
                    const label =
                      status === "ALL"
                        ? ft(
                            "finance.entries.filterStatusAll",
                            "Todos os status",
                          )
                        : financeEntryStatusLabel(status, locale);
                    return (
                      <Pressable
                        key={status}
                        onPress={() =>
                          setEntryFilters((current) => ({
                            ...current,
                            status,
                          }))
                        }
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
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
                  })}
                </View>
                <Text
                  style={{
                    color: colors.label,
                    fontSize: 11,
                    fontWeight: "600",
                    marginBottom: 4,
                  }}
                >
                  {t("finance.type", "Tipo")}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 10,
                  }}
                >
                  {(["ALL", "INCOME", "EXPENSE"] as const).map((type) => {
                    const selected = entryFilters.type === type;
                    const label =
                      type === "ALL"
                        ? ft("finance.entries.filterTypeAll", "Todos os tipos")
                        : financeEntryTypeLabel(type, locale);
                    return (
                      <Pressable
                        key={type}
                        onPress={() =>
                          setEntryFilters((current) => ({
                            ...current,
                            type,
                          }))
                        }
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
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
                  })}
                </View>
                <Text
                  style={{
                    color: colors.label,
                    fontSize: 11,
                    fontWeight: "600",
                    marginBottom: 4,
                  }}
                >
                  {t("finance.account", "Conta / caixa")}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 10,
                  }}
                >
                  <Pressable
                    onPress={() =>
                      setEntryFilters((current) => ({
                        ...current,
                        accountId: null,
                      }))
                    }
                    style={[
                      ui.buttonGhost,
                      {
                        borderColor:
                          entryFilters.accountId === null
                            ? colors.primary
                            : colors.border,
                        backgroundColor:
                          entryFilters.accountId === null
                            ? colors.primarySoft
                            : "transparent",
                      },
                    ]}
                  >
                    <Text
                      style={[
                        ui.buttonGhostText,
                        entryFilters.accountId === null
                          ? { color: colors.primaryText }
                          : null,
                      ]}
                    >
                      {ft(
                        "finance.entries.filterAccountAll",
                        "Todas as contas",
                      )}
                    </Text>
                  </Pressable>
                  {accountOptions.map((account) => {
                    const selected = entryFilters.accountId === account.id;
                    return (
                      <Pressable
                        key={account.id}
                        onPress={() =>
                          setEntryFilters((current) => ({
                            ...current,
                            accountId: account.id,
                          }))
                        }
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            selected ? { color: colors.primaryText } : null,
                          ]}
                        >
                          {account.name}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
                <TextInput
                  style={ui.input}
                  value={entryFilters.query}
                  onChangeText={(value) =>
                    setEntryFilters((current) => ({
                      ...current,
                      query: value,
                    }))
                  }
                  placeholder={ft(
                    "finance.entries.searchPlaceholder",
                    "Buscar descrição ou categoria",
                  )}
                  placeholderTextColor={colors.placeholder}
                />
              </View>

              <Text
                style={{
                  color: colors.muted,
                  fontSize: 11,
                  marginBottom: 10,
                }}
              >
                {interpolate(
                  ft(
                    "finance.entries.totals",
                    "Entradas {income} · Saídas {expense} · Saldo {net}",
                  ),
                  {
                    income: formatPrice(filteredTotals.income),
                    expense: formatPrice(filteredTotals.expense),
                    net: formatPrice(filteredTotals.net),
                  },
                )}
              </Text>

              {filteredEntries.length === 0 ? (
                <Text style={ui.empty}>
                  {entries.length === 0
                    ? t(
                        "finance.noEntries",
                        "Nenhum lançamento no período.",
                      )
                    : ft(
                        "finance.entries.filteredEmpty",
                        "Nenhum lançamento encontrado com os filtros atuais.",
                      )}
                </Text>
              ) : (
                filteredEntries.map((entry) => (
                  <View key={entry.id} style={ui.card}>
                    <View style={ui.spaceBetween}>
                      <View style={{ flex: 1 }}>
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 13,
                            fontWeight: "700",
                          }}
                        >
                          {entry.description}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 11,
                            marginTop: 2,
                          }}
                        >
                          {financeCategoryLabel(entry.category, locale)} ·{" "}
                          {formatDateLabel(entry.competence_date)} ·{" "}
                          {financeEntryStatusLabel(entry.status, locale)}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 10,
                            marginTop: 2,
                          }}
                        >
                          {accountNameById.get(entry.account_id) ?? "—"}
                          {entry.cash_date
                            ? ` · ${interpolate(
                                ft(
                                  "finance.entries.cashDateShort",
                                  "Pago em {date}",
                                ),
                                {
                                  date: formatDateLabel(entry.cash_date),
                                },
                              )}`
                            : ""}
                        </Text>
                      </View>
                      <Text
                        style={{
                          color:
                            entry.type === "INCOME"
                              ? colors.success
                              : colors.danger,
                          fontSize: 13,
                          fontWeight: "800",
                        }}
                      >
                        {entry.type === "INCOME" ? "+" : "−"}{" "}
                        {formatPrice(entry.amount)}
                      </Text>
                    </View>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 8,
                        marginTop: 10,
                      }}
                    >
                      <Pressable
                        accessibilityRole="button"
                        onPress={() => startEditEntry(entry)}
                        style={ui.buttonGhost}
                      >
                        <Text style={ui.buttonGhostText}>
                          {ft("finance.entries.edit", "Editar")}
                        </Text>
                      </Pressable>
                      {entry.status === "PENDING" ? (
                        <Pressable
                          accessibilityRole="button"
                          disabled={actionBusy !== null}
                          onPress={() =>
                            void handleMarkEntryPaid(
                              entry,
                              ft(
                                "finance.entries.markPaidNotice",
                                "Lançamento marcado como pago.",
                              ),
                              ft(
                                "finance.entries.markPaidError",
                                "Não foi possível marcar o lançamento como pago.",
                              ),
                            )
                          }
                          style={[
                            ui.buttonGhost,
                            actionBusy !== null ? ui.buttonDisabled : null,
                          ]}
                        >
                          <Text style={ui.buttonGhostText}>
                            {ft(
                              "finance.entries.markPaid",
                              "Marcar como pago",
                            )}
                          </Text>
                        </Pressable>
                      ) : null}
                      <Pressable
                        accessibilityRole="button"
                        disabled={actionBusy !== null}
                        onPress={() => confirmDeleteEntry(entry)}
                        style={[
                          ui.buttonGhost,
                          actionBusy !== null ? ui.buttonDisabled : null,
                          { borderColor: colors.dangerBorder },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            { color: colors.danger },
                          ]}
                        >
                          {ft("finance.entries.delete", "Excluir")}
                        </Text>
                      </Pressable>
                    </View>
                  </View>
                ))
              )}
            </>
          ) : null}

          {section === "accounts" ? (
            isOwner ? (
              <>
                <View style={ui.spaceBetween}>
                  <Text style={ui.sectionTitle}>
                    {ft("finance.accounts.title", "Contas e caixas")}
                  </Text>
                  <Text style={{ color: colors.muted, fontSize: 11 }}>
                    {interpolate(
                      ft("finance.accounts.count", "{count} conta(s)"),
                      { count: accountsWithBalances.length },
                    )}
                  </Text>
                </View>
                {accountsWithBalances.length === 0 ? (
                  <Text style={[ui.empty, { marginBottom: 14 }]}>
                    {ft(
                      "finance.accounts.empty",
                      "Nenhuma conta/caixa cadastrada.",
                    )}
                  </Text>
                ) : (
                  accountsWithBalances.map((account) => {
                    const busy = actionBusy !== null;
                    return (
                      <View key={account.id} style={ui.card}>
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
                                  fontSize: 13,
                                  fontWeight: "700",
                                }}
                              >
                                {account.name}
                              </Text>
                              <Text
                                style={{
                                  color: account.is_active
                                    ? colors.success
                                    : colors.muted,
                                  backgroundColor: account.is_active
                                    ? colors.successSoft
                                    : colors.neutralSoft,
                                  fontSize: 9,
                                  fontWeight: "700",
                                  paddingHorizontal: 6,
                                  paddingVertical: 1,
                                  borderRadius: 6,
                                  overflow: "hidden",
                                }}
                              >
                                {account.is_active
                                  ? ft("finance.accounts.active", "Ativa")
                                  : ft(
                                      "finance.accounts.inactive",
                                      "Inativa",
                                    )}
                              </Text>
                            </View>
                            <Text
                              style={{
                                color: colors.muted,
                                fontSize: 11,
                                marginTop: 2,
                              }}
                            >
                              {accountTypeLabel(account.type, locale)} ·{" "}
                              {ft(
                                "finance.accounts.initialBalance",
                                "Saldo inicial (R$)",
                              )}{" "}
                              {formatPrice(account.initial_balance)}
                            </Text>
                          </View>
                          <Text
                            style={{
                              color: colors.success,
                              fontSize: 14,
                              fontWeight: "800",
                            }}
                          >
                            {formatPrice(account.balance)}
                          </Text>
                        </View>
                        <View
                          style={{
                            flexDirection: "row",
                            flexWrap: "wrap",
                            gap: 8,
                            marginTop: 10,
                          }}
                        >
                          <Pressable
                            accessibilityRole="button"
                            onPress={() => startEditAccount(account)}
                            style={ui.buttonGhost}
                          >
                            <Text style={ui.buttonGhostText}>
                              {ft("finance.accounts.edit", "Editar")}
                            </Text>
                          </Pressable>
                          <Pressable
                            accessibilityRole="button"
                            disabled={busy}
                            onPress={() =>
                              void handleToggleAccountActive(account)
                            }
                            style={[
                              ui.buttonGhost,
                              busy ? ui.buttonDisabled : null,
                            ]}
                          >
                            <Text style={ui.buttonGhostText}>
                              {account.is_active
                                ? ft(
                                    "finance.accounts.deactivate",
                                    "Desativar",
                                  )
                                : ft("finance.accounts.activate", "Ativar")}
                            </Text>
                          </Pressable>
                          <Pressable
                            accessibilityRole="button"
                            disabled={busy}
                            onPress={() => confirmDeleteAccount(account)}
                            style={[
                              ui.buttonGhost,
                              busy ? ui.buttonDisabled : null,
                              { borderColor: colors.dangerBorder },
                            ]}
                          >
                            <Text
                              style={[
                                ui.buttonGhostText,
                                { color: colors.danger },
                              ]}
                            >
                              {ft("finance.accounts.delete", "Excluir")}
                            </Text>
                          </Pressable>
                        </View>
                      </View>
                    );
                  })
                )}

                <View style={[ui.card, { marginTop: 4 }]}>
                  <View style={ui.spaceBetween}>
                    <Text style={ui.sectionTitle}>
                      {editingAccountId
                        ? ft(
                            "finance.accounts.editTitle",
                            "Editar conta/caixa",
                          )
                        : ft("finance.accounts.newTitle", "Nova conta/caixa")}
                    </Text>
                    {editingAccountId ? (
                      <Pressable
                        accessibilityRole="button"
                        onPress={() => {
                          resetAccountForm();
                          setError(null);
                        }}
                        style={[
                          ui.buttonGhost,
                          { paddingVertical: 5, paddingHorizontal: 10 },
                        ]}
                      >
                        <Text style={ui.buttonGhostText}>
                          {ft(
                            "finance.accounts.cancelEdit",
                            "Cancelar edição",
                          )}
                        </Text>
                      </Pressable>
                    ) : null}
                  </View>
                  <Text style={ui.label}>
                    {ft("finance.accounts.name", "Nome")}
                  </Text>
                  <TextInput
                    style={ui.input}
                    value={accountName}
                    onChangeText={setAccountName}
                    placeholder={ft(
                      "finance.accounts.namePlaceholder",
                      "Ex.: Caixa principal",
                    )}
                    placeholderTextColor={colors.placeholder}
                  />
                  <Text style={ui.label}>
                    {ft("finance.accounts.type", "Tipo")}
                  </Text>
                  <View
                    style={{ flexDirection: "row", gap: 8, marginBottom: 12 }}
                  >
                    {(["CASH", "BANK"] as FinanceAccountType[]).map((type) => {
                      const selected = accountType === type;
                      return (
                        <Pressable
                          key={type}
                          disabled={editingAccountId !== null}
                          onPress={() => setAccountType(type)}
                          style={[
                            ui.buttonGhost,
                            {
                              flex: 1,
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                            editingAccountId !== null
                              ? ui.buttonDisabled
                              : null,
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected
                                ? { color: colors.primaryText }
                                : null,
                            ]}
                          >
                            {type === "CASH"
                              ? ft("finance.accounts.typeCash", "Caixa")
                              : ft("finance.accounts.typeBank", "Banco")}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                  <Text style={ui.label}>
                    {ft(
                      "finance.accounts.initialBalance",
                      "Saldo inicial (R$)",
                    )}
                  </Text>
                  <TextInput
                    style={[
                      ui.input,
                      editingAccountId !== null ? { opacity: 0.6 } : null,
                    ]}
                    value={accountInitialBalance}
                    onChangeText={setAccountInitialBalance}
                    editable={editingAccountId === null}
                    keyboardType="decimal-pad"
                    placeholder={t("common.moneyPlaceholder", "0,00")}
                    placeholderTextColor={colors.placeholder}
                  />
                  {editingAccountId ? (
                    <>
                      <Text style={ui.label}>
                        {ft("finance.accounts.status", "Status")}
                      </Text>
                      <View
                        style={{
                          flexDirection: "row",
                          gap: 8,
                          marginBottom: 12,
                        }}
                      >
                        {[true, false].map((active) => {
                          const selected = accountIsActive === active;
                          return (
                            <Pressable
                              key={String(active)}
                              onPress={() => setAccountIsActive(active)}
                              style={[
                                ui.buttonGhost,
                                {
                                  flex: 1,
                                  borderColor: selected
                                    ? colors.primary
                                    : colors.border,
                                  backgroundColor: selected
                                    ? colors.primarySoft
                                    : "transparent",
                                },
                              ]}
                            >
                              <Text
                                style={[
                                  ui.buttonGhostText,
                                  selected
                                    ? { color: colors.primaryText }
                                    : null,
                                ]}
                              >
                                {active
                                  ? ft("finance.accounts.active", "Ativa")
                                  : ft(
                                      "finance.accounts.inactive",
                                      "Inativa",
                                    )}
                              </Text>
                            </Pressable>
                          );
                        })}
                      </View>
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 10,
                          marginBottom: 10,
                        }}
                      >
                        {ft(
                          "finance.accounts.editNote",
                          "Tipo e saldo inicial não podem ser alterados após o cadastro.",
                        )}
                      </Text>
                    </>
                  ) : null}
                  <Pressable
                    disabled={accountSaving}
                    onPress={() => void handleSaveAccount()}
                    style={[
                      ui.button,
                      accountSaving ? ui.buttonDisabled : null,
                    ]}
                  >
                    <Text style={ui.buttonText}>
                      {accountSaving
                        ? ft("finance.accounts.saving", "Salvando…")
                        : editingAccountId
                          ? ft(
                              "finance.accounts.saveChanges",
                              "Salvar alterações",
                            )
                          : ft(
                              "finance.accounts.create",
                              "Cadastrar conta",
                            )}
                    </Text>
                  </Pressable>
                </View>
              </>
            ) : (
              <Text style={ui.empty}>
                {ft(
                  "finance.accounts.ownerOnly",
                  "Contas e caixas são exclusivas do dono (OWNER).",
                )}
              </Text>
            )
          ) : null}

          {section === "dre" ? (
            isOwner ? (
              <View style={ui.card}>
                <View style={ui.spaceBetween}>
                  <Text style={ui.sectionTitle}>
                    {ft("finance.dre.title", "DRE simplificada")}
                  </Text>
                  {dre?.tithe_enabled ? (
                    <Text
                      style={{
                        color: colors.success,
                        backgroundColor: colors.successSoft,
                        fontSize: 9,
                        fontWeight: "700",
                        paddingHorizontal: 6,
                        paddingVertical: 2,
                        borderRadius: 6,
                        overflow: "hidden",
                      }}
                    >
                      {ft(
                        "finance.dre.titheActive",
                        "Dízimo/oferta ativos",
                      )}
                    </Text>
                  ) : null}
                </View>
                {!dre ? (
                  <Text style={ui.empty}>
                    {ft("finance.dre.empty", "Sem dados para o período.")}
                  </Text>
                ) : (
                  <>
                    {dreRows.map((row) => (
                      <View
                        key={row.key}
                        style={[
                          ui.spaceBetween,
                          {
                            paddingVertical: 8,
                            borderBottomColor: colors.divider,
                            borderBottomWidth: 1,
                          },
                        ]}
                      >
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 12,
                            fontWeight: row.highlight ? "800" : "500",
                            flex: 1,
                          }}
                        >
                          {financeTranslate(
                            locale,
                            `finance.dre.row.${row.key}`,
                            row.key,
                          )}
                        </Text>
                        <Text
                          style={{
                            color: row.negative
                              ? colors.danger
                              : row.highlight
                                ? colors.success
                                : colors.text,
                            fontSize: 12,
                            fontWeight: row.highlight ? "800" : "700",
                          }}
                        >
                          {row.negative ? "− " : ""}
                          {formatPrice(row.value)}
                        </Text>
                      </View>
                    ))}
                    {dre.tithe_enabled ? (
                      <Text
                        style={{
                          color: colors.muted,
                          fontSize: 10,
                          marginTop: 10,
                        }}
                      >
                        {interpolate(
                          ft(
                            "finance.dre.titheNote",
                            "Dízimo de {percentage}% sobre o lucro líquido positivo.",
                          ),
                          {
                            percentage: dre.tithe_percentage.replace(
                              /\.00$/,
                              "",
                            ),
                          },
                        )}
                      </Text>
                    ) : null}
                  </>
                )}
              </View>
            ) : (
              <Text style={ui.empty}>
                {ft(
                  "finance.dre.ownerOnly",
                  "O DRE é exclusivo do dono (OWNER).",
                )}
              </Text>
            )
          ) : null}

          {section === "sales" ? (
            <>
              <View
                style={{
                  flexDirection: "row",
                  flexWrap: "wrap",
                  gap: 8,
                  marginBottom: 14,
                }}
              >
                <SummaryCard
                  label={ft("finance.sales.grossTotal", "Bruto total")}
                  value={formatPrice(sales?.gross_total ?? "0.00")}
                />
                <SummaryCard
                  label={ft("finance.sales.netTotal", "Líquido total")}
                  value={formatPrice(sales?.net_total ?? "0.00")}
                  tone={colors.success}
                />
              </View>
              <Text style={ui.sectionTitle}>
                {ft(
                  "finance.sales.title",
                  "Vendas e atendimentos concluídos",
                )}
              </Text>
              {!sales || sales.items.length === 0 ? (
                <Text style={ui.empty}>
                  {ft(
                    "finance.sales.empty",
                    "Nenhum atendimento concluído no período.",
                  )}
                </Text>
              ) : (
                sales.items.map((item) => (
                  <View key={item.appointment_id} style={ui.card}>
                    <View style={ui.spaceBetween}>
                      <View style={{ flex: 1 }}>
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 13,
                            fontWeight: "700",
                          }}
                        >
                          {item.client_name}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 11,
                            marginTop: 2,
                          }}
                        >
                          {item.service_name} ·{" "}
                          {formatDateLabel(item.starts_at.slice(0, 10))}{" "}
                          {formatTime(item.starts_at)}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 10,
                            marginTop: 2,
                          }}
                        >
                          {ft(
                            "finance.sales.collaborator",
                            "Profissional",
                          )}
                          : {item.collaborator_name}
                        </Text>
                      </View>
                      <Text
                        style={{
                          color: colors.success,
                          fontSize: 14,
                          fontWeight: "800",
                        }}
                      >
                        {formatPrice(item.net_amount)}
                      </Text>
                    </View>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 12,
                        marginTop: 8,
                      }}
                    >
                      <Text style={{ color: colors.muted, fontSize: 10 }}>
                        {ft("finance.sales.gross", "Bruto")}:{" "}
                        <Text
                          style={{ color: colors.text, fontWeight: "700" }}
                        >
                          {formatPrice(item.gross_amount)}
                        </Text>
                      </Text>
                      <Text style={{ color: colors.muted, fontSize: 10 }}>
                        {ft("finance.sales.cost", "Custo")}:{" "}
                        <Text
                          style={{ color: colors.text, fontWeight: "700" }}
                        >
                          {formatPrice(item.cost_amount)}
                        </Text>
                      </Text>
                      <Text style={{ color: colors.muted, fontSize: 10 }}>
                        {ft("finance.sales.commission", "Comissão")}:{" "}
                        <Text
                          style={{ color: colors.text, fontWeight: "700" }}
                        >
                          {formatPrice(item.commission_amount)}
                        </Text>
                      </Text>
                      <Text style={{ color: colors.muted, fontSize: 10 }}>
                        {ft("finance.sales.net", "Líquido")}:{" "}
                        <Text
                          style={{ color: colors.success, fontWeight: "700" }}
                        >
                          {formatPrice(item.net_amount)}
                        </Text>
                      </Text>
                    </View>
                  </View>
                ))
              )}
            </>
          ) : null}

          {section === "commissions" ? (
            <>
              <Text style={ui.sectionTitle}>
                {t("finance.commissionsTitle", "Comissões do período")}
              </Text>
              {!commissions || commissions.items.length === 0 ? (
                <Text style={[ui.empty, { marginBottom: 16 }]}>
                  {t(
                    "finance.noCommissions",
                    "Nenhuma comissão apurada no período.",
                  )}
                </Text>
              ) : (
                <View style={[ui.card, { marginBottom: 16 }]}>
                  {commissions.items.map((item) => {
                    const isPayout =
                      item.employment_type === "PARTNER" ||
                      item.employment_type === "MEI";
                    let employmentTag: string | null = null;
                    if (isPayout) {
                      employmentTag = t("finance.commissionPayout", "Repasse");
                    } else if (item.employment_type === "EMPLOYEE") {
                      employmentTag = t("finance.commissionPayroll", "Folha");
                    }
                    return (
                      <View
                        key={item.collaborator_id}
                        style={[
                          ui.spaceBetween,
                          {
                            paddingVertical: 8,
                            borderBottomColor: colors.divider,
                            borderBottomWidth: 1,
                          },
                        ]}
                      >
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
                                fontSize: 12,
                                fontWeight: "700",
                              }}
                            >
                              {item.collaborator_name}
                            </Text>
                            {employmentTag ? (
                              <Text
                                style={{
                                  color: isPayout
                                    ? colors.warning
                                    : colors.muted,
                                  backgroundColor: isPayout
                                    ? colors.warningSoft
                                    : colors.neutralSoft,
                                  fontSize: 9,
                                  fontWeight: "700",
                                  paddingHorizontal: 6,
                                  paddingVertical: 1,
                                  borderRadius: 6,
                                  overflow: "hidden",
                                }}
                              >
                                {employmentTag}
                              </Text>
                            ) : null}
                          </View>
                          <Text
                            style={{
                              color: colors.muted,
                              fontSize: 10,
                              marginTop: 2,
                            }}
                          >
                            {interpolate(
                              t(
                                "finance.commissionLine",
                                "{appointments} atendimento(s) · {sales} venda(s) · bruto {amount}",
                              ),
                              {
                                appointments: item.completed_appointments,
                                sales: item.completed_sales ?? 0,
                                amount: formatPrice(item.gross_revenue),
                              },
                            )}
                          </Text>
                        </View>
                        <Text
                          style={{
                            color: colors.success,
                            fontSize: 13,
                            fontWeight: "800",
                          }}
                        >
                          {formatPrice(item.commission_amount)}
                        </Text>
                      </View>
                    );
                  })}
                  <View style={[ui.spaceBetween, { paddingTop: 10 }]}>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 13,
                        fontWeight: "700",
                      }}
                    >
                      {t("finance.total", "Total")}
                    </Text>
                    <Text
                      style={{
                        color: colors.text,
                        fontSize: 14,
                        fontWeight: "800",
                      }}
                    >
                      {formatPrice(commissions.total)}
                    </Text>
                  </View>
                </View>
              )}

              <View style={ui.card}>
                <Text style={ui.sectionTitle}>
                  {ft(
                    "finance.commissions.formTitle",
                    "Lançar despesa de comissão",
                  )}
                </Text>
                <Text style={ui.label}>
                  {ft("finance.commissions.account", "Conta / caixa")}
                </Text>
                {accountOptions.length === 0 ? (
                  <Text style={[ui.empty, { marginBottom: 12 }]}>
                    {t(
                      "finance.noAccountsWeb",
                      "Cadastre uma conta/caixa no painel web para lançar entradas e saídas.",
                    )}
                  </Text>
                ) : (
                  <View
                    style={{
                      flexDirection: "row",
                      flexWrap: "wrap",
                      gap: 8,
                      marginBottom: 12,
                    }}
                  >
                    {accountOptions.map((account) => {
                      const selected = commissionAccountId === account.id;
                      return (
                        <Pressable
                          key={account.id}
                          onPress={() => setCommissionAccountId(account.id)}
                          style={[
                            ui.buttonGhost,
                            {
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected ? { color: colors.primaryText } : null,
                            ]}
                          >
                            {account.name}
                          </Text>
                        </Pressable>
                      );
                    })}
                  </View>
                )}
                <Text style={ui.label}>
                  {ft(
                    "finance.commissions.professional",
                    "Profissional (opcional)",
                  )}
                </Text>
                <View
                  style={{
                    flexDirection: "row",
                    flexWrap: "wrap",
                    gap: 8,
                    marginBottom: 12,
                  }}
                >
                  <Pressable
                    onPress={() => setCommissionCollaboratorId("")}
                    style={[
                      ui.buttonGhost,
                      {
                        borderColor:
                          commissionCollaboratorId === ""
                            ? colors.primary
                            : colors.border,
                        backgroundColor:
                          commissionCollaboratorId === ""
                            ? colors.primarySoft
                            : "transparent",
                      },
                    ]}
                  >
                    <Text
                      style={[
                        ui.buttonGhostText,
                        commissionCollaboratorId === ""
                          ? { color: colors.primaryText }
                          : null,
                      ]}
                    >
                      {ft("finance.commissions.unlinked", "Sem vínculo")}
                    </Text>
                  </Pressable>
                  {(commissions?.items ?? []).map((item) => {
                    const selected =
                      commissionCollaboratorId === item.collaborator_id;
                    return (
                      <Pressable
                        key={item.collaborator_id}
                        onPress={() =>
                          setCommissionCollaboratorId(item.collaborator_id)
                        }
                        style={[
                          ui.buttonGhost,
                          {
                            borderColor: selected
                              ? colors.primary
                              : colors.border,
                            backgroundColor: selected
                              ? colors.primarySoft
                              : "transparent",
                          },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            selected ? { color: colors.primaryText } : null,
                          ]}
                        >
                          {item.collaborator_name}
                        </Text>
                      </Pressable>
                    );
                  })}
                </View>
                <Text style={ui.label}>
                  {ft(
                    "finance.commissions.description",
                    "Descrição (opcional)",
                  )}
                </Text>
                <TextInput
                  style={ui.input}
                  value={commissionDescription}
                  onChangeText={setCommissionDescription}
                  placeholder={ft(
                    "finance.commissions.descriptionPlaceholder",
                    "Ex.: comissão de atendimentos",
                  )}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>
                  {ft("finance.commissions.amount", "Valor (R$)")}
                </Text>
                <TextInput
                  style={ui.input}
                  value={commissionAmountInput}
                  onChangeText={setCommissionAmountInput}
                  keyboardType="decimal-pad"
                  placeholder={t("common.moneyPlaceholder", "0,00")}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>
                  {ft(
                    "finance.commissions.competence",
                    "Competência (AAAA-MM-DD)",
                  )}
                </Text>
                <TextInput
                  style={ui.input}
                  value={commissionCompetenceDate}
                  onChangeText={setCommissionCompetenceDate}
                  autoCapitalize="none"
                  placeholder={ft(
                    "finance.entries.datePlaceholder",
                    "AAAA-MM-DD",
                  )}
                  placeholderTextColor={colors.placeholder}
                />
                <Text style={ui.label}>
                  {ft("finance.commissions.status", "Status")}
                </Text>
                <View
                  style={{ flexDirection: "row", gap: 8, marginBottom: 12 }}
                >
                  {(["PAID", "PENDING"] as FinancialEntryStatus[]).map(
                    (status) => {
                      const selected = commissionStatus === status;
                      return (
                        <Pressable
                          key={status}
                          onPress={() => setCommissionStatus(status)}
                          style={[
                            ui.buttonGhost,
                            {
                              flex: 1,
                              borderColor: selected
                                ? colors.primary
                                : colors.border,
                              backgroundColor: selected
                                ? colors.primarySoft
                                : "transparent",
                            },
                          ]}
                        >
                          <Text
                            style={[
                              ui.buttonGhostText,
                              selected
                                ? { color: colors.primaryText }
                                : null,
                            ]}
                          >
                            {financeEntryStatusLabel(status, locale)}
                          </Text>
                        </Pressable>
                      );
                    },
                  )}
                </View>
                {commissionStatus === "PAID" ? (
                  <>
                    <Text style={ui.label}>
                      {ft(
                        "finance.commissions.cashDate",
                        "Data de pagamento (AAAA-MM-DD)",
                      )}
                    </Text>
                    <TextInput
                      style={ui.input}
                      value={commissionCashDate}
                      onChangeText={setCommissionCashDate}
                      autoCapitalize="none"
                      placeholder={ft(
                        "finance.entries.datePlaceholder",
                        "AAAA-MM-DD",
                      )}
                      placeholderTextColor={colors.placeholder}
                    />
                  </>
                ) : null}
                <Pressable
                  disabled={commissionSaving || accountOptions.length === 0}
                  onPress={() => void handleCreateCommission()}
                  style={[
                    ui.button,
                    commissionSaving || accountOptions.length === 0
                      ? ui.buttonDisabled
                      : null,
                  ]}
                >
                  <Text style={ui.buttonText}>
                    {commissionSaving
                      ? ft("finance.commissions.submitting", "Registrando…")
                      : ft(
                          "finance.commissions.submit",
                          "Registrar comissão",
                        )}
                  </Text>
                </Pressable>
              </View>

              <View style={ui.spaceBetween}>
                <Text style={ui.sectionTitle}>
                  {ft(
                    "finance.commissions.periodTitle",
                    "Lançamentos de comissão do período",
                  )}
                </Text>
                <Text style={{ color: colors.muted, fontSize: 11 }}>
                  {interpolate(
                    ft(
                      "finance.commissions.periodCount",
                      "{count} lançamento(s)",
                    ),
                    { count: commissionList.length },
                  )}
                </Text>
              </View>
              {commissionList.length === 0 ? (
                <Text style={[ui.empty, { marginBottom: 16 }]}>
                  {ft(
                    "finance.commissions.periodEmpty",
                    "Nenhuma despesa de comissão no período.",
                  )}
                </Text>
              ) : (
                commissionList.map((entry) => (
                  <View key={entry.id} style={ui.card}>
                    <View style={ui.spaceBetween}>
                      <View style={{ flex: 1 }}>
                        <Text
                          style={{
                            color: colors.text,
                            fontSize: 13,
                            fontWeight: "700",
                          }}
                        >
                          {entry.description}
                        </Text>
                        <Text
                          style={{
                            color: colors.muted,
                            fontSize: 11,
                            marginTop: 2,
                          }}
                        >
                          {formatDateLabel(entry.competence_date)} ·{" "}
                          {financeEntryStatusLabel(entry.status, locale)}
                          {entry.cash_date
                            ? ` · ${interpolate(
                                ft(
                                  "finance.entries.cashDateShort",
                                  "Pago em {date}",
                                ),
                                {
                                  date: formatDateLabel(entry.cash_date),
                                },
                              )}`
                            : ""}
                        </Text>
                      </View>
                      <Text
                        style={{
                          color: colors.danger,
                          fontSize: 13,
                          fontWeight: "800",
                        }}
                      >
                        − {formatPrice(entry.amount)}
                      </Text>
                    </View>
                    <View
                      style={{
                        flexDirection: "row",
                        flexWrap: "wrap",
                        gap: 8,
                        marginTop: 10,
                      }}
                    >
                      {entry.status === "PENDING" ? (
                        <Pressable
                          accessibilityRole="button"
                          disabled={actionBusy !== null}
                          onPress={() =>
                            void handleMarkEntryPaid(
                              entry,
                              ft(
                                "finance.commissions.markPaidNotice",
                                "Comissão marcada como paga.",
                              ),
                              ft(
                                "finance.commissions.markPaidError",
                                "Não foi possível marcar a comissão como paga.",
                              ),
                            )
                          }
                          style={[
                            ui.buttonGhost,
                            actionBusy !== null ? ui.buttonDisabled : null,
                          ]}
                        >
                          <Text style={ui.buttonGhostText}>
                            {ft(
                              "finance.commissions.markPaid",
                              "Marcar como paga",
                            )}
                          </Text>
                        </Pressable>
                      ) : null}
                      <Pressable
                        accessibilityRole="button"
                        onPress={() => startEditEntry(entry)}
                        style={ui.buttonGhost}
                      >
                        <Text style={ui.buttonGhostText}>
                          {ft("finance.commissions.edit", "Editar")}
                        </Text>
                      </Pressable>
                      <Pressable
                        accessibilityRole="button"
                        disabled={actionBusy !== null}
                        onPress={() => confirmDeleteCommission(entry)}
                        style={[
                          ui.buttonGhost,
                          actionBusy !== null ? ui.buttonDisabled : null,
                          { borderColor: colors.dangerBorder },
                        ]}
                      >
                        <Text
                          style={[
                            ui.buttonGhostText,
                            { color: colors.danger },
                          ]}
                        >
                          {ft("finance.commissions.delete", "Excluir")}
                        </Text>
                      </Pressable>
                    </View>
                  </View>
                ))
              )}
            </>
          ) : null}
        </>
      )}
    </ScrollView>
  );
}

function SummaryCard({
  label,
  value,
  tone,
}: {
  label: string;
  value: string;
  tone?: string;
}) {
  const { colors, ui } = useTheme();
  return (
    <View style={[ui.card, { flex: 1, minWidth: "45%", marginBottom: 0 }]}>
      <Text style={{ color: colors.muted, fontSize: 9, fontWeight: "700" }}>
        {label.toUpperCase()}
      </Text>
      <Text
        style={{
          color: tone ?? colors.text,
          fontSize: 17,
          fontWeight: "800",
          marginTop: 2,
        }}
      >
        {value}
      </Text>
    </View>
  );
}
