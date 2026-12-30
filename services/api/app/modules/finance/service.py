"""Regras financeiras: contas, lançamentos, caixa, DRE e comissões."""

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from app.api.schemas.finance import (
    EXPENSE_CATEGORIES,
    INCOME_CATEGORIES,
    AccountBalanceResponse,
    CashFlowResponse,
    CashRegisterCloseRequest,
    CashRegisterOpenRequest,
    CashRegisterSessionResponse,
    CommissionItemResponse,
    CommissionSummaryResponse,
    DreResponse,
    FinancialAccountOptionResponse,
    FinancialAccountResponse,
    FinancialEntryCreateRequest,
    FinancialEntryResponse,
    SaleItemResponse,
    SalesResponse,
    TitheDeliveryCreateRequest,
)
from app.core.config import settings as app_settings
from app.models import (
    AccountType,
    Appointment,
    AppointmentStatus,
    CashRegisterSession,
    CashSessionStatus,
    EmploymentType,
    FinancialAccount,
    FinancialCategory,
    FinancialEntry,
    FinancialEntryStatus,
    FinancialEntryType,
    Sale,
    SaleItemCategory,
    SaleStatus,
    TenantSettings,
    TitheDelivery,
)
from app.modules.commissions import (
    load_commission_context,
    resolve_commission,
)
from app.modules.finance.csv_safety import sanitize_spreadsheet_text
from sqlalchemy import case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

ZERO = Decimal("0.00")
CENT = Decimal("0.01")

INCOME_CATEGORY_VALUES = tuple(category.value for category in INCOME_CATEGORIES)
DEDUCTION_CATEGORIES = (
    FinancialCategory.TAX.value,
    FinancialCategory.CARD_FEE.value,
)
COST_CATEGORIES = (
    FinancialCategory.SUPPLIES.value,
    FinancialCategory.COMMISSION.value,
    FinancialCategory.PARTNER_PAYOUT.value,
)
OPERATING_CATEGORIES = (
    FinancialCategory.RENT.value,
    FinancialCategory.UTILITY.value,
    FinancialCategory.MARKETING.value,
    FinancialCategory.PAYROLL.value,
    FinancialCategory.OTHER_EXPENSE.value,
)


class FinanceValidationError(Exception):
    """Dados inválidos para o lançamento/conta."""


class FinanceNotFoundError(Exception):
    """Conta ou lançamento inexistente."""


class FinanceConflictError(Exception):
    """Nome de conta já utilizado."""


class FinanceInUseError(Exception):
    """Conta possui lançamentos e não pode ser excluída."""


class CashRegisterConflictError(Exception):
    """Operação de caixa incompatível com o estado atual (aberto/fechado)."""


class CashRegisterNotFoundError(Exception):
    """Sessão de caixa inexistente no tenant atual."""


@dataclass
class _CommissionAccumulator:
    name: str
    employment_type: EmploymentType
    count: int = 0
    sales_count: int = 0
    gross: Decimal = field(default_factory=lambda: ZERO)
    commission: Decimal = field(default_factory=lambda: ZERO)


def _entry_response(entry: FinancialEntry) -> FinancialEntryResponse:
    return FinancialEntryResponse(
        id=entry.id,
        account_id=entry.account_id,
        type=entry.type,
        category=entry.category,
        description=entry.description,
        amount=entry.amount,
        competence_date=entry.competence_date,
        cash_date=entry.cash_date,
        status=entry.status,
        appointment_id=entry.appointment_id,
        cash_session_id=entry.cash_session_id,
    )


def _account_response(account: FinancialAccount) -> FinancialAccountResponse:
    return FinancialAccountResponse(
        id=account.id,
        name=account.name,
        type=account.type,
        initial_balance=account.initial_balance,
        is_active=account.is_active,
    )


def _period_bounds(from_date: date, to_date: date) -> tuple[datetime, datetime]:
    tz = ZoneInfo(app_settings.default_tenant_timezone)
    start = datetime.combine(from_date, time.min, tzinfo=tz).astimezone(UTC)
    end = datetime.combine(
        to_date + timedelta(days=1),
        time.min,
        tzinfo=tz,
    ).astimezone(UTC)
    return start, end


async def _cash_register_enabled(
    session: AsyncSession,
    tenant_id: UUID,
) -> bool:
    config = await session.get(TenantSettings, tenant_id)
    return bool(config is not None and config.cash_register_enabled)


async def _open_cash_session(
    session: AsyncSession,
    account_id: UUID,
    *,
    for_update: bool = False,
) -> CashRegisterSession | None:
    query = select(CashRegisterSession).where(
        CashRegisterSession.account_id == account_id,
        CashRegisterSession.status == CashSessionStatus.OPEN,
    )
    if for_update:
        query = query.with_for_update()
    return await session.scalar(query)


def _ensure_active_account(account: FinancialAccount) -> None:
    if not account.is_active:
        raise FinanceValidationError("Conta/caixa inativa.")


async def require_open_cash_session(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    account: FinancialAccount,
    for_update: bool = False,
) -> CashRegisterSession | None:
    """Exige caixa aberto para mover conta CASH quando o recurso está ativo.

    Retorna None quando o controle de caixa está desativado ou a conta não é
    um caixa físico; nesses casos o comportamento anterior é preservado.
    """
    _ensure_active_account(account)
    if not await _cash_register_enabled(session, tenant_id):
        return None
    if account.type != AccountType.CASH:
        return None
    open_session = await _open_cash_session(
        session,
        account.id,
        for_update=for_update,
    )
    if open_session is None:
        raise CashRegisterConflictError(
            "Abra o caixa desta conta antes de registrar movimentações."
        )
    return open_session


async def _cash_session_totals(
    session: AsyncSession,
    session_ids: list[UUID],
) -> dict[UUID, tuple[Decimal, Decimal]]:
    if not session_ids:
        return {}
    rows = (
        await session.execute(
            select(
                FinancialEntry.cash_session_id,
                FinancialEntry.type,
                func.coalesce(func.sum(FinancialEntry.amount), 0),
            )
            .where(
                FinancialEntry.cash_session_id.in_(session_ids),
                FinancialEntry.status == FinancialEntryStatus.PAID,
            )
            .group_by(FinancialEntry.cash_session_id, FinancialEntry.type)
        )
    ).all()
    totals: dict[UUID, list[Decimal]] = {
        session_id: [ZERO, ZERO] for session_id in session_ids
    }
    for session_id, entry_type, amount in rows:
        if session_id is None:
            continue
        value = Decimal(str(amount))
        if entry_type == FinancialEntryType.INCOME:
            totals[session_id][0] += value
        else:
            totals[session_id][1] += value
    return {
        session_id: (values[0].quantize(CENT), values[1].quantize(CENT))
        for session_id, values in totals.items()
    }


def _cash_session_response(
    cash_session: CashRegisterSession,
    *,
    account_name: str,
    inflows: Decimal,
    outflows: Decimal,
) -> CashRegisterSessionResponse:
    computed_expected = (
        Decimal(cash_session.opening_amount) + inflows - outflows
    ).quantize(CENT)
    expected = computed_expected
    if (
        cash_session.status == CashSessionStatus.CLOSED
        and cash_session.expected_amount is not None
    ):
        expected = cash_session.expected_amount
    return CashRegisterSessionResponse(
        id=cash_session.id,
        account_id=cash_session.account_id,
        account_name=account_name,
        status=cash_session.status,
        opened_by=cash_session.opened_by,
        opened_at=cash_session.opened_at,
        opening_amount=cash_session.opening_amount,
        inflows=inflows,
        outflows=outflows,
        expected_amount=expected,
        counted_amount=cash_session.counted_amount,
        difference_amount=cash_session.difference_amount,
        closed_by=cash_session.closed_by,
        closed_at=cash_session.closed_at,
        notes=cash_session.notes,
        closing_notes=cash_session.closing_notes,
    )


def _csv_safe(value: str) -> str:
    """Evita injeção de fórmula ao abrir o CSV no Excel/Sheets."""
    return sanitize_spreadsheet_text(value)


async def create_account(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    name: str,
    account_type: AccountType,
    initial_balance: Decimal,
) -> FinancialAccountResponse:
    account = FinancialAccount(
        tenant_id=tenant_id,
        name=name.strip(),
        type=account_type,
        initial_balance=initial_balance,
    )
    session.add(account)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if "uq_financial_accounts_tenant_id_name" in str(exc.orig):
            raise FinanceConflictError from exc
        raise
    return _account_response(account)


async def list_accounts(session: AsyncSession) -> list[FinancialAccountResponse]:
    accounts = (
        await session.scalars(
            select(FinancialAccount).order_by(FinancialAccount.name)
        )
    ).all()
    return [_account_response(account) for account in accounts]


async def list_account_options(
    session: AsyncSession,
) -> list[FinancialAccountOptionResponse]:
    """Lista opções de conta sem expor saldos (uso por ADMIN/OWNER)."""
    accounts = (
        await session.scalars(
            select(FinancialAccount).order_by(FinancialAccount.name)
        )
    ).all()
    return [
        FinancialAccountOptionResponse(
            id=account.id,
            name=account.name,
            type=account.type,
            is_active=account.is_active,
        )
        for account in accounts
    ]


async def get_account(
    session: AsyncSession,
    account_id: UUID,
    *,
    for_update: bool = False,
) -> FinancialAccount:
    if for_update:
        account = await session.scalar(
            select(FinancialAccount)
            .where(FinancialAccount.id == account_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    else:
        account = await session.get(FinancialAccount, account_id)
    if account is None:
        raise FinanceNotFoundError
    return account


async def update_account(
    session: AsyncSession,
    *,
    account: FinancialAccount,
    changes: dict[str, object],
) -> FinancialAccountResponse:
    account = await get_account(session, account.id, for_update=True)
    if "is_active" in changes and not bool(changes["is_active"]):
        open_session = await _open_cash_session(
            session,
            account.id,
            for_update=True,
        )
        if open_session is not None:
            raise CashRegisterConflictError(
                "Feche o caixa aberto antes de desativar a conta."
            )
    if "name" in changes:
        account.name = str(changes["name"]).strip()
    if "is_active" in changes:
        account.is_active = bool(changes["is_active"])
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if "uq_financial_accounts_tenant_id_name" in str(exc.orig):
            raise FinanceConflictError from exc
        raise
    return _account_response(account)


async def delete_account(
    session: AsyncSession,
    *,
    account: FinancialAccount,
) -> None:
    await session.delete(account)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise FinanceInUseError from exc


async def create_entry(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    created_by: UUID,
    body: FinancialEntryCreateRequest,
) -> FinancialEntryResponse:
    account = await get_account(session, body.account_id, for_update=True)
    _ensure_active_account(account)
    if body.appointment_id is not None:
        appointment_exists = await session.scalar(
            select(Appointment.id).where(
                Appointment.id == body.appointment_id,
                Appointment.tenant_id == tenant_id,
            )
        )
        if appointment_exists is None:
            raise FinanceValidationError("Agendamento não encontrado")
    cash_session_id: UUID | None = None
    if body.status == FinancialEntryStatus.PAID:
        open_cash = await require_open_cash_session(
            session,
            tenant_id=tenant_id,
            account=account,
            for_update=True,
        )
        if open_cash is not None:
            cash_session_id = open_cash.id
    entry = FinancialEntry(
        tenant_id=tenant_id,
        account_id=body.account_id,
        type=body.type,
        category=body.category,
        description=body.description.strip(),
        amount=body.amount,
        competence_date=body.competence_date,
        cash_date=body.cash_date,
        status=body.status,
        appointment_id=body.appointment_id,
        cash_session_id=cash_session_id,
        created_by=created_by,
    )
    session.add(entry)
    await session.commit()
    return _entry_response(entry)


async def list_entries(
    session: AsyncSession,
    *,
    from_date: date | None = None,
    to_date: date | None = None,
    entry_status: FinancialEntryStatus | None = None,
    account_id: UUID | None = None,
    cash_session_id: UUID | None = None,
) -> list[FinancialEntryResponse]:
    query = select(FinancialEntry).order_by(
        FinancialEntry.competence_date.desc(),
        FinancialEntry.created_at.desc(),
    )
    if from_date is not None:
        query = query.where(FinancialEntry.competence_date >= from_date)
    if to_date is not None:
        query = query.where(FinancialEntry.competence_date <= to_date)
    if entry_status is not None:
        query = query.where(FinancialEntry.status == entry_status)
    if account_id is not None:
        query = query.where(FinancialEntry.account_id == account_id)
    if cash_session_id is not None:
        query = query.where(FinancialEntry.cash_session_id == cash_session_id)
    entries = (await session.scalars(query.limit(500))).all()
    return [_entry_response(entry) for entry in entries]


async def get_entry(
    session: AsyncSession,
    entry_id: UUID,
) -> FinancialEntry:
    entry = await session.get(FinancialEntry, entry_id)
    if entry is None:
        raise FinanceNotFoundError
    return entry


async def _lock_cash_session(
    session: AsyncSession,
    session_id: UUID,
) -> CashRegisterSession | None:
    return await session.scalar(
        select(CashRegisterSession)
        .where(CashRegisterSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


async def update_entry(
    session: AsyncSession,
    *,
    entry: FinancialEntry,
    changes: dict[str, object],
) -> FinancialEntryResponse:
    if isinstance(changes.get("description"), str):
        changes["description"] = str(changes["description"]).strip()
    if "category" in changes:
        category = changes["category"]
        allowed = (
            INCOME_CATEGORIES
            if entry.type == FinancialEntryType.INCOME
            else EXPENSE_CATEGORIES
        )
        if category not in allowed:
            raise FinanceValidationError("categoria incompatível com o tipo")

    target_account: FinancialAccount | None = None
    if "account_id" in changes:
        account_id = changes["account_id"]
        if not isinstance(account_id, UUID):
            raise FinanceValidationError("account_id inválido")
        target_account = await get_account(session, account_id, for_update=True)
        _ensure_active_account(target_account)
    elif (
        "status" in changes
        and changes["status"] == FinancialEntryStatus.PAID
    ):
        target_account = await get_account(
            session,
            entry.account_id,
            for_update=True,
        )
        _ensure_active_account(target_account)

    if entry.cash_session_id is not None:
        linked_session = await _lock_cash_session(
            session,
            entry.cash_session_id,
        )
        if (
            linked_session is not None
            and linked_session.status == CashSessionStatus.CLOSED
        ):
            raise CashRegisterConflictError(
                "Lançamento de caixa fechado não pode ser alterado."
            )

    for attribute in (
        "account_id",
        "category",
        "description",
        "amount",
        "competence_date",
        "cash_date",
        "status",
    ):
        if attribute in changes:
            setattr(entry, attribute, changes[attribute])
    if (
        entry.status == FinancialEntryStatus.PAID
        and entry.cash_date is None
    ):
        raise FinanceValidationError("cash_date é obrigatório para lançamento pago")

    if "account_id" in changes or "status" in changes:
        if entry.status == FinancialEntryStatus.PAID:
            if target_account is None:
                target_account = await get_account(
                    session,
                    entry.account_id,
                    for_update=True,
                )
                _ensure_active_account(target_account)
            open_cash = await require_open_cash_session(
                session,
                tenant_id=entry.tenant_id,
                account=target_account,
                for_update=True,
            )
            entry.cash_session_id = open_cash.id if open_cash is not None else None
        else:
            entry.cash_session_id = None
    await session.commit()
    return _entry_response(entry)


async def delete_entry(
    session: AsyncSession,
    *,
    entry: FinancialEntry,
) -> None:
    if entry.cash_session_id is not None:
        linked_session = await _lock_cash_session(
            session,
            entry.cash_session_id,
        )
        if (
            linked_session is not None
            and linked_session.status == CashSessionStatus.CLOSED
        ):
            raise CashRegisterConflictError(
                "Lançamento de caixa fechado não pode ser excluído."
            )
    await session.delete(entry)
    await session.commit()


async def list_cash_sessions(
    session: AsyncSession,
    *,
    status_filter: CashSessionStatus | None = None,
    account_id: UUID | None = None,
    limit: int = 100,
) -> list[CashRegisterSessionResponse]:
    query = (
        select(CashRegisterSession, FinancialAccount.name)
        .join(
            FinancialAccount,
            FinancialAccount.id == CashRegisterSession.account_id,
        )
        .order_by(CashRegisterSession.opened_at.desc())
        .limit(max(1, min(limit, 200)))
    )
    if status_filter is not None:
        query = query.where(CashRegisterSession.status == status_filter)
    if account_id is not None:
        query = query.where(CashRegisterSession.account_id == account_id)
    rows = (await session.execute(query)).all()
    totals = await _cash_session_totals(
        session,
        [cash_session.id for cash_session, _name in rows],
    )
    return [
        _cash_session_response(
            cash_session,
            account_name=account_name,
            inflows=totals.get(cash_session.id, (ZERO, ZERO))[0],
            outflows=totals.get(cash_session.id, (ZERO, ZERO))[1],
        )
        for cash_session, account_name in rows
    ]


async def open_cash_session(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_id: UUID,
    body: CashRegisterOpenRequest,
) -> CashRegisterSessionResponse:
    if not await _cash_register_enabled(session, tenant_id):
        raise CashRegisterConflictError(
            "Controle de abertura e fechamento de caixa está desativado."
        )
    account = await get_account(session, body.account_id, for_update=True)
    if account.type != AccountType.CASH:
        raise FinanceValidationError(
            "Sessões de caixa só podem ser abertas para contas do tipo Caixa."
        )
    _ensure_active_account(account)
    existing = await _open_cash_session(session, account.id)
    if existing is not None:
        raise CashRegisterConflictError(
            "Já existe um caixa aberto para esta conta."
        )
    cash_session = CashRegisterSession(
        tenant_id=tenant_id,
        account_id=account.id,
        status=CashSessionStatus.OPEN,
        opened_by=actor_id,
        opened_at=datetime.now(UTC),
        opening_amount=body.opening_amount.quantize(CENT),
        notes=(
            body.notes.strip()
            if body.notes is not None and body.notes.strip()
            else None
        ),
    )
    session.add(cash_session)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        if "uq_cash_register_sessions_open_account" in str(exc.orig):
            raise CashRegisterConflictError(
                "Já existe um caixa aberto para esta conta."
            ) from exc
        raise
    return _cash_session_response(
        cash_session,
        account_name=account.name,
        inflows=ZERO,
        outflows=ZERO,
    )


async def close_cash_session(
    session: AsyncSession,
    *,
    session_id: UUID,
    actor_id: UUID,
    body: CashRegisterCloseRequest,
) -> CashRegisterSessionResponse:
    cash_session = await session.scalar(
        select(CashRegisterSession)
        .where(CashRegisterSession.id == session_id)
        .with_for_update()
    )
    if cash_session is None:
        raise CashRegisterNotFoundError
    if cash_session.status != CashSessionStatus.OPEN:
        raise CashRegisterConflictError("Caixa já está fechado.")
    account = await session.get(FinancialAccount, cash_session.account_id)
    account_name = account.name if account is not None else ""
    totals = await _cash_session_totals(session, [cash_session.id])
    inflows, outflows = totals.get(cash_session.id, (ZERO, ZERO))
    expected = (
        Decimal(cash_session.opening_amount) + inflows - outflows
    ).quantize(CENT)
    counted = body.counted_amount.quantize(CENT)
    difference = (counted - expected).quantize(CENT)
    cash_session.status = CashSessionStatus.CLOSED
    cash_session.closed_by = actor_id
    cash_session.closed_at = datetime.now(UTC)
    cash_session.expected_amount = expected
    cash_session.counted_amount = counted
    cash_session.difference_amount = difference
    if body.notes is not None:
        closing_notes = body.notes.strip()
        cash_session.closing_notes = closing_notes or None
    await session.commit()
    return _cash_session_response(
        cash_session,
        account_name=account_name,
        inflows=inflows,
        outflows=outflows,
    )


async def cash_flow(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
) -> CashFlowResponse:
    initial = await session.scalar(
        select(func.coalesce(func.sum(FinancialAccount.initial_balance), 0))
    )
    before = await session.scalar(
        select(
            func.coalesce(
                func.sum(
                    case(
                        (
                            FinancialEntry.type == FinancialEntryType.INCOME,
                            FinancialEntry.amount,
                        ),
                        else_=-FinancialEntry.amount,
                    )
                ),
                0,
            )
        ).where(
            FinancialEntry.status == FinancialEntryStatus.PAID,
            FinancialEntry.cash_date < from_date,
        )
    )
    flows = (
        await session.execute(
            select(
                FinancialEntry.type,
                func.coalesce(func.sum(FinancialEntry.amount), 0),
            )
            .where(
                FinancialEntry.status == FinancialEntryStatus.PAID,
                FinancialEntry.cash_date >= from_date,
                FinancialEntry.cash_date <= to_date,
            )
            .group_by(FinancialEntry.type)
        )
    ).all()
    totals = {entry_type: amount for entry_type, amount in flows}
    inflows = Decimal(totals.get(FinancialEntryType.INCOME, ZERO))
    outflows = Decimal(totals.get(FinancialEntryType.EXPENSE, ZERO))
    opening = Decimal(initial or 0) + Decimal(before or 0)
    return CashFlowResponse(
        from_date=from_date,
        to_date=to_date,
        opening_balance=opening.quantize(CENT),
        inflows=inflows.quantize(CENT),
        outflows=outflows.quantize(CENT),
        closing_balance=(opening + inflows - outflows).quantize(CENT),
    )


async def account_balances(
    session: AsyncSession,
) -> list[AccountBalanceResponse]:
    accounts = (
        await session.scalars(
            select(FinancialAccount).order_by(FinancialAccount.name)
        )
    ).all()
    rows = (
        await session.execute(
            select(
                FinancialEntry.account_id,
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FinancialEntry.type
                                == FinancialEntryType.INCOME,
                                FinancialEntry.amount,
                            ),
                            else_=-FinancialEntry.amount,
                        )
                    ),
                    0,
                ),
            )
            .where(
                FinancialEntry.status == FinancialEntryStatus.PAID,
                FinancialEntry.cash_date.is_not(None),
            )
            .group_by(FinancialEntry.account_id)
        )
    ).all()
    movement = {account_id: Decimal(str(value)) for account_id, value in rows}
    return [
        AccountBalanceResponse(
            account_id=account.id,
            name=account.name,
            type=account.type,
            initial_balance=account.initial_balance,
            balance=(
                account.initial_balance
                + movement.get(account.id, ZERO)
            ).quantize(CENT),
        )
        for account in accounts
    ]


async def commission_items(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
    collaborator_id: UUID | None = None,
) -> list[CommissionItemResponse]:
    start, end = _period_bounds(from_date, to_date)
    context = await load_commission_context(session)

    query = select(Appointment).where(
        Appointment.status == AppointmentStatus.COMPLETED,
        Appointment.starts_at >= start,
        Appointment.starts_at < end,
    )
    if collaborator_id is not None:
        query = query.where(Appointment.collaborator_id == collaborator_id)
    appointments = (
        await session.scalars(query.order_by(Appointment.starts_at))
    ).all()

    grouped: dict[UUID, _CommissionAccumulator] = {}
    for appointment in appointments:
        collaborator = appointment.collaborator
        service = appointment.service
        if appointment.commission_amount is not None:
            amount = appointment.commission_amount
        else:
            amount = resolve_commission(
                context,
                collaborator,
                gross=service.price,
                cost=service.cost,
                service=service,
            ).amount
        accumulator = grouped.get(collaborator.id)
        if accumulator is None:
            accumulator = _CommissionAccumulator(
                name=collaborator.full_name,
                employment_type=collaborator.employment_type,
            )
            grouped[collaborator.id] = accumulator
        accumulator.count += 1
        accumulator.gross += service.price
        accumulator.commission += amount

    sales_query = select(Sale).where(
        Sale.status == SaleStatus.PAID,
        Sale.closed_at >= start,
        Sale.closed_at < end,
    )
    if collaborator_id is not None:
        sales_query = sales_query.where(Sale.collaborator_id == collaborator_id)
    sales = (await session.scalars(sales_query.order_by(Sale.closed_at))).all()
    for sale in sales:
        collaborator = sale.collaborator
        if collaborator is None:
            continue
        accumulator = grouped.get(collaborator.id)
        if accumulator is None:
            accumulator = _CommissionAccumulator(
                name=collaborator.full_name,
                employment_type=collaborator.employment_type,
            )
            grouped[collaborator.id] = accumulator
        appointment_service_id = (
            sale.appointment.service_id
            if sale.appointment is not None
            else None
        )
        for item in sale.items:
            if (
                appointment_service_id is not None
                and item.category == SaleItemCategory.SERVICE
                and item.service_id == appointment_service_id
            ):
                # O serviço principal já é comissionado pelo atendimento.
                continue
            if item.commission_amount is not None:
                amount = item.commission_amount
            else:
                amount = resolve_commission(
                    context,
                    collaborator,
                    gross=item.total,
                    cost=item.cost,
                    service=item.service,
                    product=item.product,
                ).amount
            accumulator.sales_count += 1
            accumulator.gross += item.total
            accumulator.commission += amount

    return [
        CommissionItemResponse(
            collaborator_id=collaborator_id,
            collaborator_name=accumulator.name,
            employment_type=accumulator.employment_type,
            completed_appointments=accumulator.count,
            completed_sales=accumulator.sales_count,
            gross_revenue=accumulator.gross.quantize(CENT),
            commission_amount=accumulator.commission.quantize(CENT),
        )
        for collaborator_id, accumulator in grouped.items()
    ]


async def commission_summary(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
    collaborator_id: UUID | None = None,
) -> CommissionSummaryResponse:
    items = await commission_items(
        session,
        from_date=from_date,
        to_date=to_date,
        collaborator_id=collaborator_id,
    )
    total = sum((item.commission_amount for item in items), ZERO)
    return CommissionSummaryResponse(
        from_date=from_date,
        to_date=to_date,
        items=items,
        total=total.quantize(CENT),
    )


async def dre(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    from_date: date,
    to_date: date,
) -> DreResponse:
    totals = (
        await session.execute(
            select(
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FinancialEntry.category.in_(
                                    INCOME_CATEGORY_VALUES
                                ),
                                FinancialEntry.amount,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("gross_revenue"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FinancialEntry.category.in_(
                                    DEDUCTION_CATEGORIES
                                ),
                                FinancialEntry.amount,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("deductions"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FinancialEntry.category.in_(COST_CATEGORIES),
                                FinancialEntry.amount,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("costs"),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                FinancialEntry.category.in_(
                                    OPERATING_CATEGORIES
                                ),
                                FinancialEntry.amount,
                            ),
                            else_=0,
                        )
                    ),
                    0,
                ).label("operating_expenses"),
            ).where(
                FinancialEntry.status == FinancialEntryStatus.PAID,
                FinancialEntry.competence_date >= from_date,
                FinancialEntry.competence_date <= to_date,
                FinancialEntry.category.in_(
                    (
                        *INCOME_CATEGORY_VALUES,
                        *DEDUCTION_CATEGORIES,
                        *COST_CATEGORIES,
                        *OPERATING_CATEGORIES,
                    )
                ),
            )
        )
    ).one()
    gross_revenue = Decimal(totals.gross_revenue or 0)
    deductions = Decimal(totals.deductions or 0)
    costs = Decimal(totals.costs or 0)
    operating = Decimal(totals.operating_expenses or 0)
    net_profit = gross_revenue - deductions - costs - operating
    commissions = await commission_items(
        session,
        from_date=from_date,
        to_date=to_date,
    )
    commissions_accrued = sum(
        (item.commission_amount for item in commissions),
        ZERO,
    )

    tenant_settings = await session.get(TenantSettings, tenant_id)
    # A configuração é lida via tenant atual (RLS); busca explícita pelo id
    # do tenant não é necessária, pois a sessão já está isolada.
    tithe_enabled = (
        tenant_settings.enable_tithe_and_offering
        if tenant_settings is not None
        else False
    )
    tithe_percentage = (
        tenant_settings.tithe_percentage
        if tenant_settings is not None
        else Decimal("10.00")
    )
    offering = (
        tenant_settings.offering_amount
        if tenant_settings is not None
        else ZERO
    )
    tithe = (
        max(net_profit, ZERO) * tithe_percentage / Decimal("100")
        if tithe_enabled
        else ZERO
    )
    after = net_profit - tithe - (offering if tithe_enabled else ZERO)
    return DreResponse(
        from_date=from_date,
        to_date=to_date,
        gross_revenue=gross_revenue.quantize(CENT),
        deductions=deductions.quantize(CENT),
        costs=costs.quantize(CENT),
        operating_expenses=operating.quantize(CENT),
        net_profit=net_profit.quantize(CENT),
        commissions_accrued=commissions_accrued.quantize(CENT),
        tithe_enabled=tithe_enabled,
        tithe_percentage=tithe_percentage,
        tithe_amount=tithe.quantize(CENT),
        offering_amount=(offering if tithe_enabled else ZERO).quantize(CENT),
        after_tithe_and_offering=after.quantize(CENT),
    )


async def sales(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
) -> SalesResponse:
    start, end = _period_bounds(from_date, to_date)
    appointments = (
        await session.scalars(
            select(Appointment)
            .where(
                Appointment.status == AppointmentStatus.COMPLETED,
                Appointment.starts_at >= start,
                Appointment.starts_at < end,
            )
            .order_by(Appointment.starts_at)
        )
    ).all()
    items: list[SaleItemResponse] = []
    context = await load_commission_context(session)
    for appointment in appointments:
        collaborator = appointment.collaborator
        service = appointment.service
        if appointment.commission_amount is not None:
            commission = appointment.commission_amount
        else:
            commission = resolve_commission(
                context,
                collaborator,
                gross=service.price,
                cost=service.cost,
                service=service,
            ).amount
        net = service.price - service.cost - commission
        items.append(
            SaleItemResponse(
                appointment_id=appointment.id,
                starts_at=appointment.starts_at,
                client_name=(
                    appointment.client_name or appointment.client.full_name
                ),
                service_name=service.name,
                collaborator_name=collaborator.full_name,
                gross_amount=service.price.quantize(CENT),
                cost_amount=service.cost.quantize(CENT),
                commission_amount=commission.quantize(CENT),
                net_amount=net.quantize(CENT),
            )
        )
    gross_total = sum((item.gross_amount for item in items), ZERO)
    net_total = sum((item.net_amount for item in items), ZERO)
    return SalesResponse(
        from_date=from_date,
        to_date=to_date,
        items=items,
        gross_total=gross_total.quantize(CENT),
        net_total=net_total.quantize(CENT),
    )


async def export_csv(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
) -> str:
    entries = (
        await session.scalars(
            select(FinancialEntry)
            .where(
                FinancialEntry.competence_date >= from_date,
                FinancialEntry.competence_date <= to_date,
            )
            .order_by(FinancialEntry.competence_date, FinancialEntry.created_at)
        )
    ).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "competencia",
            "caixa",
            "tipo",
            "categoria",
            "descricao",
            "valor",
            "status",
            "conta",
        ]
    )
    for entry in entries:
        writer.writerow(
            [
                entry.competence_date.isoformat(),
                entry.cash_date.isoformat() if entry.cash_date else "",
                entry.type.value,
                entry.category.value,
                _csv_safe(entry.description),
                f"{entry.amount:.2f}",
                entry.status.value,
                _csv_safe(entry.account.name),
            ]
        )
    return buffer.getvalue()


async def list_tithe_deliveries(
    session: AsyncSession,
    *,
    from_date: date,
    to_date: date,
) -> list[TitheDelivery]:
    return list(
        (
            await session.scalars(
                select(TitheDelivery)
                .where(
                    TitheDelivery.competence_date >= from_date,
                    TitheDelivery.competence_date <= to_date,
                )
                .order_by(TitheDelivery.competence_date.desc())
            )
        ).all()
    )


async def create_tithe_delivery(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_id: UUID,
    body: TitheDeliveryCreateRequest,
) -> TitheDelivery:
    tenant_settings = await session.get(TenantSettings, tenant_id)
    if tenant_settings is None or not tenant_settings.enable_tithe_and_offering:
        raise FinanceValidationError(
            "Dízimo e oferta estão desativados nas configurações"
        )
    delivery = TitheDelivery(
        id=uuid4(),
        tenant_id=tenant_id,
        competence_date=body.competence_date,
        tithe_amount=body.tithe_amount,
        offering_amount=body.offering_amount,
        note=body.note.strip() if body.note else None,
        created_by=actor_id,
    )
    session.add(delivery)
    await session.commit()
    return delivery


async def delete_tithe_delivery(
    session: AsyncSession,
    delivery: TitheDelivery,
) -> None:
    await session.delete(delivery)
    await session.commit()
