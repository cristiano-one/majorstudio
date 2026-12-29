"""Exportação em XLSX e CSV do dashboard de billing do provedor."""

import csv
import io
from collections.abc import Sequence
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from app.api.schemas.system_billing import DashboardStatusFilter
from app.core.config import settings
from app.models import TenantPayment
from app.modules.billing.dashboard import BillingDashboardContext

_CENT = Decimal("0.01")
_FORMULA_PREFIXES = ("=", "+", "-", "@")
_CLINIC_HEADERS = [
    "Clínica",
    "Slug",
    "Status",
    "Ativa",
    "Plano",
    "Valor mensal",
    "Dia de vencimento",
    "Dia de fechamento",
    "Carência (dias)",
    "Pago até",
    "Liberação manual até",
    "Contrato início",
    "Contrato fim",
    "Último pagamento em",
    "Valor do último pagamento",
    "Pago no período",
    "Valor pago no período",
    "Pagamentos no período",
    "Dias em atraso",
    "Bloqueado em",
    "Motivo do bloqueio",
]
_PAYMENT_HEADERS = [
    "Clínica",
    "Data do pagamento",
    "Valor",
    "Forma de pagamento",
    "Referência",
    "Observações",
    "Período início",
    "Período fim",
    "Criado em",
]


def sanitize_formula_text(value: str | None) -> str:
    """Neutraliza injeção de fórmula em CSV/Excel (inclusive após espaços)."""
    if value is None:
        return ""
    stripped = value.lstrip()
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return f"'{value}"
    return value


def _money(value: Decimal | None) -> str:
    if value is None:
        return ""
    return f"{value.quantize(_CENT):.2f}"


def _bool_label(value: bool) -> str:
    return "Sim" if value else "Não"


def _iso(value: date | datetime | None) -> str:
    if value is None:
        return ""
    return value.isoformat()


def _filtered_export_payments(
    context: BillingDashboardContext,
    *,
    status_filter: DashboardStatusFilter,
    q: str | None,
    contract_ends_before: date | None,
) -> list[TenantPayment]:
    filters_applied = (
        status_filter != "ALL"
        or (q is not None and bool(q.strip()))
        or contract_ends_before is not None
    )
    if not filters_applied:
        return list(context.period_payments)
    allowed_tenants = {row.tenant_id for row in context.response.clinics}
    return [
        payment
        for payment in context.period_payments
        if payment.tenant_id in allowed_tenants
    ]


def _payment_row_values(
    payment: TenantPayment,
    tenant_name: str,
) -> list[object]:
    return [
        tenant_name,
        payment.paid_at,
        _money(payment.amount),
        payment.method,
        payment.reference or "",
        payment.notes or "",
        payment.period_start,
        payment.period_end,
        payment.created_at,
    ]


def build_billing_export_csv(
    context: BillingDashboardContext,
    *,
    status_filter: DashboardStatusFilter,
    q: str | None,
    contract_ends_before: date | None,
) -> bytes:
    """Gera CSV (`;`) com seções de resumo, clínicas e pagamentos."""
    response = context.response
    summary = response.summary
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")

    def write_row(values: Sequence[object]) -> None:
        writer.writerow(
            [
                sanitize_formula_text(value) if isinstance(value, str) else value
                for value in values
            ]
        )

    write_row(["[RESUMO]"])
    write_row(["Indicador", "Valor"])
    write_row(["Data inicial", response.period_from.isoformat()])
    write_row(["Data final", response.period_to.isoformat()])
    write_row(["Gerado em", response.generated_at.isoformat()])
    write_row(["Hoje", response.today.isoformat()])
    write_row(["Filtro de status", status_filter])
    write_row(["Busca (q)", q or ""])
    write_row(
        [
            "Contrato vence até",
            (
                contract_ends_before.isoformat()
                if contract_ends_before is not None
                else ""
            ),
        ]
    )
    write_row([])
    write_row(["Total de clínicas", summary.total_tenants])
    write_row(["Clínicas configuradas", summary.configured_tenants])
    write_row(["Clínicas sem configuração", summary.unconfigured_tenants])
    write_row(["Clínicas ativas", summary.active_tenants])
    write_row(["Clínicas em atraso", summary.past_due_tenants])
    write_row(["Clínicas bloqueadas", summary.blocked_tenants])
    write_row(["Clínicas canceladas", summary.canceled_tenants])
    write_row(["Clínicas pagantes no período", summary.paying_tenants_in_period])
    write_row(["Pagamentos no período", summary.payments_count_in_period])
    write_row(
        ["Total pago no período", _money(summary.total_paid_in_period)]
    )
    write_row(
        ["Ticket médio no período", _money(summary.average_ticket_in_period)]
    )
    write_row(["MRR", _money(summary.mrr)])
    write_row(["Valor em atraso", _money(summary.overdue_amount)])
    write_row(["Contratos vencendo em 30 dias", summary.contracts_ending_soon])
    write_row([])

    write_row(["Distribuição por status"])
    write_row(["Status", "Quantidade"])
    for item in response.status_distribution:
        write_row([item.status, item.count])
    write_row([])

    write_row(["Séries mensais"])
    write_row(["Mês", "Total pago", "Pagamentos", "Clínicas pagantes"])
    for point in response.monthly_series:
        write_row(
            [
                point.month,
                _money(point.paid_amount),
                point.payments_count,
                point.paying_tenants,
            ]
        )
    write_row([])

    write_row(["Formas de pagamento"])
    write_row(["Forma", "Total", "Pagamentos"])
    for method in response.payment_methods:
        write_row([method.method.value, _money(method.amount), method.count])
    write_row([])

    write_row(["Top clínicas"])
    write_row(["Clínica", "Slug", "Total pago", "Pagamentos"])
    for top in response.top_clinics:
        write_row(
            [
                top.name,
                top.slug,
                _money(top.paid_amount),
                top.payments_count,
            ]
        )
    write_row([])

    write_row(["[CLINICAS]"])
    write_row(_CLINIC_HEADERS)
    for clinic in response.clinics:
        write_row(
            [
                clinic.name,
                clinic.slug,
                clinic.status,
                _bool_label(clinic.is_active),
                clinic.plan_name,
                _money(clinic.monthly_price),
                clinic.due_day,
                clinic.closing_day if clinic.closing_day is not None else "",
                clinic.grace_days,
                _iso(clinic.paid_until),
                _iso(clinic.access_override_until),
                _iso(clinic.contract_started_on),
                _iso(clinic.contract_ends_on),
                _iso(clinic.last_payment_at),
                _money(clinic.last_payment_amount),
                _bool_label(clinic.paid_in_period),
                _money(clinic.paid_amount_in_period),
                clinic.payments_count_in_period,
                clinic.overdue_days,
                _iso(clinic.blocked_at),
                clinic.blocked_reason or "",
            ]
        )
    write_row([])

    write_row(["[PAGAMENTOS]"])
    write_row(_PAYMENT_HEADERS)
    for payment in _filtered_export_payments(
        context,
        status_filter=status_filter,
        q=q,
        contract_ends_before=contract_ends_before,
    ):
        write_row(
            _payment_row_values(
                payment,
                context.tenant_names.get(payment.tenant_id, ""),
            )
        )

    return buffer.getvalue().encode("utf-8-sig")


def _write_text(ws: Worksheet, row: int, column: int, value: str | None) -> None:
    ws.cell(
        row=row,
        column=column,
        value=sanitize_formula_text(value),
    )


def _write_date(ws: Worksheet, row: int, column: int, value: date | None) -> None:
    if value is None:
        ws.cell(row=row, column=column, value="")
        return
    cell = ws.cell(row=row, column=column, value=value)
    cell.number_format = "DD/MM/YYYY"


def _write_datetime(
    ws: Worksheet,
    row: int,
    column: int,
    value: datetime | None,
    *,
    number_format: str = "DD/MM/YYYY HH:MM",
) -> None:
    if value is None:
        ws.cell(row=row, column=column, value="")
        return
    local_value = value.astimezone(
        ZoneInfo(settings.default_tenant_timezone)
    ).replace(tzinfo=None)
    cell = ws.cell(row=row, column=column, value=local_value)
    cell.number_format = number_format


def _write_header_row(
    ws: Worksheet,
    row: int,
    headers: Sequence[str],
) -> None:
    bold = Font(bold=True)
    for column, title in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=column, value=title)
        cell.font = bold


def _set_widths(ws: Worksheet, widths: Sequence[int]) -> None:
    for column, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(column)].width = width


def _write_summary_sheet(
    ws: Worksheet,
    context: BillingDashboardContext,
    *,
    status_filter: DashboardStatusFilter,
    q: str | None,
    contract_ends_before: date | None,
) -> None:
    response = context.response
    summary = response.summary
    bold = Font(bold=True)
    _write_header_row(ws, 1, ["Indicador", "Valor"])
    ws.freeze_panes = "A2"

    row = 2
    _write_text(ws, row, 1, "Data inicial")
    _write_date(ws, row, 2, response.period_from)
    row += 1
    _write_text(ws, row, 1, "Data final")
    _write_date(ws, row, 2, response.period_to)
    row += 1
    _write_text(ws, row, 1, "Gerado em")
    _write_datetime(ws, row, 2, response.generated_at)
    row += 1
    _write_text(ws, row, 1, "Hoje")
    _write_date(ws, row, 2, response.today)
    row += 1
    _write_text(ws, row, 1, "Filtro de status")
    _write_text(ws, row, 2, status_filter)
    row += 1
    _write_text(ws, row, 1, "Busca (q)")
    _write_text(ws, row, 2, q or "")
    row += 1
    _write_text(ws, row, 1, "Contrato vence até")
    _write_date(ws, row, 2, contract_ends_before)
    row += 2

    section = ws.cell(row=row, column=1, value="Resumo")
    section.font = bold
    row += 1
    kpis: list[tuple[str, object]] = [
        ("Total de clínicas", summary.total_tenants),
        ("Clínicas configuradas", summary.configured_tenants),
        ("Clínicas sem configuração", summary.unconfigured_tenants),
        ("Clínicas ativas", summary.active_tenants),
        ("Clínicas em atraso", summary.past_due_tenants),
        ("Clínicas bloqueadas", summary.blocked_tenants),
        ("Clínicas canceladas", summary.canceled_tenants),
        (
            "Clínicas pagantes no período",
            summary.paying_tenants_in_period,
        ),
        ("Pagamentos no período", summary.payments_count_in_period),
        ("Total pago no período", _money(summary.total_paid_in_period)),
        (
            "Ticket médio no período",
            _money(summary.average_ticket_in_period),
        ),
        ("MRR", _money(summary.mrr)),
        ("Valor em atraso", _money(summary.overdue_amount)),
        (
            "Contratos vencendo em 30 dias",
            summary.contracts_ending_soon,
        ),
    ]
    for label, value in kpis:
        _write_text(ws, row, 1, label)
        if isinstance(value, str):
            _write_text(ws, row, 2, value)
        else:
            ws.cell(row=row, column=2, value=value)
        row += 1
    row += 1

    header_cell = ws.cell(row=row, column=1, value="Distribuição por status")
    header_cell.font = bold
    row += 1
    _write_header_row(ws, row, ["Status", "Quantidade"])
    row += 1
    for item in response.status_distribution:
        _write_text(ws, row, 1, item.status)
        ws.cell(row=row, column=2, value=item.count)
        row += 1
    row += 1

    header_cell = ws.cell(row=row, column=1, value="Séries mensais")
    header_cell.font = bold
    row += 1
    _write_header_row(
        ws,
        row,
        ["Mês", "Total pago", "Pagamentos", "Clínicas pagantes"],
    )
    row += 1
    for point in response.monthly_series:
        _write_text(ws, row, 1, point.month)
        _write_text(ws, row, 2, _money(point.paid_amount))
        ws.cell(row=row, column=3, value=point.payments_count)
        ws.cell(row=row, column=4, value=point.paying_tenants)
        row += 1
    row += 1

    header_cell = ws.cell(row=row, column=1, value="Formas de pagamento")
    header_cell.font = bold
    row += 1
    _write_header_row(ws, row, ["Forma", "Total", "Pagamentos"])
    row += 1
    for method in response.payment_methods:
        _write_text(ws, row, 1, method.method.value)
        _write_text(ws, row, 2, _money(method.amount))
        ws.cell(row=row, column=3, value=method.count)
        row += 1
    row += 1

    header_cell = ws.cell(row=row, column=1, value="Top clínicas")
    header_cell.font = bold
    row += 1
    _write_header_row(
        ws,
        row,
        ["Clínica", "Slug", "Total pago", "Pagamentos"],
    )
    row += 1
    for top in response.top_clinics:
        _write_text(ws, row, 1, top.name)
        _write_text(ws, row, 2, top.slug)
        _write_text(ws, row, 3, _money(top.paid_amount))
        ws.cell(row=row, column=4, value=top.payments_count)
        row += 1

    _set_widths(ws, [38, 28, 20, 22])


def _write_clinics_sheet(
    ws: Worksheet,
    context: BillingDashboardContext,
) -> None:
    _write_header_row(ws, 1, _CLINIC_HEADERS)
    ws.freeze_panes = "A2"
    for row, clinic in enumerate(context.response.clinics, start=2):
        _write_text(ws, row, 1, clinic.name)
        _write_text(ws, row, 2, clinic.slug)
        _write_text(ws, row, 3, clinic.status)
        _write_text(ws, row, 4, _bool_label(clinic.is_active))
        _write_text(ws, row, 5, clinic.plan_name)
        _write_text(ws, row, 6, _money(clinic.monthly_price))
        ws.cell(row=row, column=7, value=clinic.due_day)
        if clinic.closing_day is not None:
            ws.cell(row=row, column=8, value=clinic.closing_day)
        else:
            ws.cell(row=row, column=8, value="")
        ws.cell(row=row, column=9, value=clinic.grace_days)
        _write_date(ws, row, 10, clinic.paid_until)
        _write_date(ws, row, 11, clinic.access_override_until)
        _write_date(ws, row, 12, clinic.contract_started_on)
        _write_date(ws, row, 13, clinic.contract_ends_on)
        _write_date(ws, row, 14, clinic.last_payment_at)
        _write_text(ws, row, 15, _money(clinic.last_payment_amount))
        _write_text(ws, row, 16, _bool_label(clinic.paid_in_period))
        _write_text(
            ws,
            row,
            17,
            _money(clinic.paid_amount_in_period),
        )
        ws.cell(row=row, column=18, value=clinic.payments_count_in_period)
        ws.cell(row=row, column=19, value=clinic.overdue_days)
        _write_datetime(ws, row, 20, clinic.blocked_at)
        _write_text(ws, row, 21, clinic.blocked_reason)
    _set_widths(
        ws,
        [
            34,
            22,
            16,
            10,
            22,
            16,
            14,
            14,
            14,
            14,
            18,
            14,
            14,
            18,
            20,
            16,
            20,
            18,
            14,
            18,
            30,
        ],
    )


def _write_payments_sheet(
    ws: Worksheet,
    context: BillingDashboardContext,
    payments: Sequence[TenantPayment],
) -> None:
    _write_header_row(ws, 1, _PAYMENT_HEADERS)
    ws.freeze_panes = "A2"
    for row, payment in enumerate(payments, start=2):
        _write_text(
            ws,
            row,
            1,
            context.tenant_names.get(payment.tenant_id, ""),
        )
        _write_date(ws, row, 2, payment.paid_at)
        _write_text(ws, row, 3, _money(payment.amount))
        _write_text(ws, row, 4, payment.method)
        _write_text(ws, row, 5, payment.reference)
        _write_text(ws, row, 6, payment.notes)
        _write_date(ws, row, 7, payment.period_start)
        _write_date(ws, row, 8, payment.period_end)
        _write_datetime(ws, row, 9, payment.created_at)
    _set_widths(ws, [34, 18, 14, 20, 24, 36, 16, 16, 20])


def build_billing_export_xlsx(
    context: BillingDashboardContext,
    *,
    status_filter: DashboardStatusFilter,
    q: str | None,
    contract_ends_before: date | None,
) -> bytes:
    """Gera planilha XLSX com as abas Resumo, Clínicas e Pagamentos."""
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "Resumo"
    clinics_sheet = workbook.create_sheet("Clínicas")
    payments_sheet = workbook.create_sheet("Pagamentos")

    _write_summary_sheet(
        summary_sheet,
        context,
        status_filter=status_filter,
        q=q,
        contract_ends_before=contract_ends_before,
    )
    _write_clinics_sheet(clinics_sheet, context)
    _write_payments_sheet(
        payments_sheet,
        context,
        _filtered_export_payments(
            context,
            status_filter=status_filter,
            q=q,
            contract_ends_before=contract_ends_before,
        ),
    )

    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    return stream.getvalue()
