"""Dashboard de gestão de billing do provedor (console master)."""

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.system import require_system_admin
from app.api.schemas.system_billing import (
    DashboardStatusFilter,
    SystemBillingDashboardResponse,
)
from app.db.session import get_system_session
from app.modules.billing.dashboard import build_billing_dashboard_context
from app.modules.billing.dashboard_export import (
    build_billing_export_csv,
    build_billing_export_xlsx,
)
from app.modules.billing.service import BillingValidationError

router = APIRouter(prefix="/system/billing", tags=["system-billing"])

_XLSX_MEDIA_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)
_CSV_MEDIA_TYPE = "text/csv; charset=utf-8"


def _validation_error(exc: BillingValidationError) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        detail=str(exc),
    )


@router.get(
    "/dashboard",
    response_model=SystemBillingDashboardResponse,
    summary="Visão geral, séries e clínicas do billing SaaS",
)
async def system_billing_dashboard(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status_filter: DashboardStatusFilter = Query(default="ALL", alias="status"),
    q: str | None = Query(default=None, max_length=120),
    contract_ends_before: date | None = Query(default=None),
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> SystemBillingDashboardResponse:
    try:
        context = await build_billing_dashboard_context(
            session,
            date_from=date_from,
            date_to=date_to,
            status_filter=status_filter,
            q=q,
            contract_ends_before=contract_ends_before,
        )
    except BillingValidationError as exc:
        raise _validation_error(exc) from exc
    return context.response


@router.get(
    "/export",
    summary="Exporta o dashboard de billing em XLSX ou CSV",
)
async def system_billing_export(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    status_filter: DashboardStatusFilter = Query(default="ALL", alias="status"),
    q: str | None = Query(default=None, max_length=120),
    contract_ends_before: date | None = Query(default=None),
    export_format: Literal["xlsx", "csv"] = Query(
        default="xlsx",
        alias="format",
    ),
    _token: str = Depends(require_system_admin),
    session: AsyncSession = Depends(get_system_session),
) -> Response:
    try:
        context = await build_billing_dashboard_context(
            session,
            date_from=date_from,
            date_to=date_to,
            status_filter=status_filter,
            q=q,
            contract_ends_before=contract_ends_before,
        )
    except BillingValidationError as exc:
        raise _validation_error(exc) from exc

    if export_format == "xlsx":
        content = build_billing_export_xlsx(
            context,
            status_filter=status_filter,
            q=q,
            contract_ends_before=contract_ends_before,
        )
        media_type = _XLSX_MEDIA_TYPE
    else:
        content = build_billing_export_csv(
            context,
            status_filter=status_filter,
            q=q,
            contract_ends_before=contract_ends_before,
        )
        media_type = _CSV_MEDIA_TYPE

    response = context.response
    filename = (
        f"major-clinicas-{response.period_from.isoformat()}-"
        f"{response.period_to.isoformat()}.{export_format}"
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
        },
    )
