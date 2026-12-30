"""Endpoints do catálogo: serviços, pacotes e planos de assinatura."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas.catalog import (
    PackageCreateRequest,
    PackageResponse,
    PackageUpdateRequest,
    ServiceCollaboratorResponse,
    ServiceCreateRequest,
    ServiceResponse,
    ServiceUpdateRequest,
    SubscriptionPlanCreateRequest,
    SubscriptionPlanResponse,
    SubscriptionPlanUpdateRequest,
)
from app.core.audit import client_ip, record_audit
from app.core.auth.dependencies import (
    Principal,
    get_current_principal,
    get_tenant_session,
    require_roles,
)
from app.models import Package, Service, SubscriptionPlan, UserRole
from app.modules.catalog.service import (
    CatalogInUseError,
    CatalogReferenceError,
    CatalogValidationError,
    create_package,
    create_service,
    create_subscription_plan,
    delete_package,
    delete_service,
    delete_subscription_plan,
    update_package,
    update_service,
    update_subscription_plan,
)

router = APIRouter(tags=["catalog"])

_require_manager = require_roles(UserRole.OWNER, UserRole.ADMIN)


def _service_snapshot(service: Service) -> dict[str, object]:
    return {
        "name": service.name,
        "price": str(service.price),
        "cost": str(service.cost),
        "commission_percentage": (
            str(service.commission_percentage)
            if service.commission_percentage is not None
            else None
        ),
        "commission_base": service.commission_base.value,
        "requires_deposit": service.requires_deposit,
        "deposit_amount": (
            str(service.deposit_amount)
            if service.deposit_amount is not None
            else None
        ),
        "show_average_price": service.show_average_price,
        "is_active": service.is_active,
    }


def _package_snapshot(package: Package) -> dict[str, object]:
    return {
        "name": package.name,
        "total_price": str(package.total_price),
        "is_active": package.is_active,
    }


def _plan_snapshot(plan: SubscriptionPlan) -> dict[str, object]:
    return {
        "name": plan.name,
        "price": str(plan.price),
        "billing_cycle": plan.billing_cycle.value,
        "is_active": plan.is_active,
    }


@router.get(
    "/services",
    response_model=list[ServiceResponse | ServiceCollaboratorResponse],
    summary="Lista serviços do tenant",
)
async def list_services(
    principal: Principal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_tenant_session),
) -> list[ServiceResponse] | list[ServiceCollaboratorResponse]:
    result = await session.scalars(select(Service).order_by(Service.name))
    services = list(result.all())
    if principal.role in (UserRole.OWNER, UserRole.ADMIN):
        return [ServiceResponse.model_validate(service) for service in services]
    return [
        ServiceCollaboratorResponse.model_validate(service)
        for service in services
    ]


@router.post(
    "/services",
    response_model=ServiceResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastra serviço",
)
async def create_service_endpoint(
    body: ServiceCreateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> Service:
    service = await create_service(
        session,
        tenant_id=principal.tenant_id,
        body=body,
    )
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="service.create",
        resource_type="service",
        resource_id=service.id,
        ip_address=client_ip(request),
        details={"after": _service_snapshot(service)},
    )
    return service


@router.patch(
    "/services/{service_id}",
    response_model=ServiceResponse,
    summary="Atualiza serviço",
)
async def update_service_endpoint(
    service_id: UUID,
    body: ServiceUpdateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> Service:
    service = await session.get(Service, service_id)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço não encontrado",
        )
    changes = body.model_dump(exclude_unset=True)
    before = _service_snapshot(service)
    try:
        updated = await update_service(
            session,
            service=service,
            changes=changes,
        )
    except CatalogValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="service.update",
        resource_type="service",
        resource_id=updated.id,
        ip_address=client_ip(request),
        details={
            "fields": sorted(changes.keys()),
            "before": before,
            "after": _service_snapshot(updated),
        },
    )
    return updated


@router.delete(
    "/services/{service_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Exclui serviço sem vínculos",
)
async def delete_service_endpoint(
    service_id: UUID,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> None:
    service = await session.get(Service, service_id)
    if service is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço não encontrado",
        )
    before = _service_snapshot(service)
    try:
        await delete_service(session, service=service)
    except CatalogInUseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Serviço possui agendamentos/planos e não pode ser excluído",
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="service.delete",
        resource_type="service",
        resource_id=service_id,
        ip_address=client_ip(request),
        details={"before": before},
    )


@router.get(
    "/packages",
    response_model=list[PackageResponse],
    summary="Lista pacotes do tenant",
)
async def list_packages(
    session: AsyncSession = Depends(get_tenant_session),
) -> list[Package]:
    result = await session.scalars(select(Package).order_by(Package.name))
    return list(result.all())


@router.post(
    "/packages",
    response_model=PackageResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastra pacote de serviços",
)
async def create_package_endpoint(
    body: PackageCreateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> Package:
    try:
        package = await create_package(
            session,
            tenant_id=principal.tenant_id,
            body=body,
        )
    except CatalogReferenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço não encontrado",
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="package.create",
        resource_type="package",
        resource_id=package.id,
        ip_address=client_ip(request),
        details={"after": _package_snapshot(package)},
    )
    return package


@router.patch(
    "/packages/{package_id}",
    response_model=PackageResponse,
    summary="Atualiza pacote",
)
async def update_package_endpoint(
    package_id: UUID,
    body: PackageUpdateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> Package:
    package = await session.scalar(
        select(Package).where(Package.id == package_id)
    )
    if package is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pacote não encontrado",
        )
    changes = body.model_dump(exclude_unset=True)
    before = _package_snapshot(package)
    updated = await update_package(
        session,
        package=package,
        changes=changes,
    )
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="package.update",
        resource_type="package",
        resource_id=updated.id,
        ip_address=client_ip(request),
        details={
            "fields": sorted(changes.keys()),
            "before": before,
            "after": _package_snapshot(updated),
        },
    )
    return updated


@router.delete(
    "/packages/{package_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Exclui pacote",
)
async def delete_package_endpoint(
    package_id: UUID,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> None:
    package = await session.get(Package, package_id)
    if package is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pacote não encontrado",
        )
    before = _package_snapshot(package)
    try:
        await delete_package(session, package=package)
    except CatalogInUseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Pacote possui vínculos e não pode ser excluído",
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="package.delete",
        resource_type="package",
        resource_id=package_id,
        ip_address=client_ip(request),
        details={"before": before},
    )


@router.get(
    "/subscription-plans",
    response_model=list[SubscriptionPlanResponse],
    summary="Lista planos de assinatura do tenant",
)
async def list_subscription_plans(
    session: AsyncSession = Depends(get_tenant_session),
) -> list[SubscriptionPlan]:
    result = await session.scalars(
        select(SubscriptionPlan).order_by(SubscriptionPlan.name)
    )
    return list(result.all())


@router.post(
    "/subscription-plans",
    response_model=SubscriptionPlanResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Cadastra plano de assinatura",
)
async def create_subscription_plan_endpoint(
    body: SubscriptionPlanCreateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> SubscriptionPlan:
    try:
        plan = await create_subscription_plan(
            session,
            tenant_id=principal.tenant_id,
            body=body,
        )
    except CatalogReferenceError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Serviço não encontrado",
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="subscription_plan.create",
        resource_type="subscription_plan",
        resource_id=plan.id,
        ip_address=client_ip(request),
        details={"after": _plan_snapshot(plan)},
    )
    return plan


@router.patch(
    "/subscription-plans/{plan_id}",
    response_model=SubscriptionPlanResponse,
    summary="Atualiza plano de assinatura",
)
async def update_subscription_plan_endpoint(
    plan_id: UUID,
    body: SubscriptionPlanUpdateRequest,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> SubscriptionPlan:
    plan = await session.scalar(
        select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id)
    )
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plano não encontrado",
        )
    changes = body.model_dump(exclude_unset=True)
    before = _plan_snapshot(plan)
    updated = await update_subscription_plan(
        session,
        plan=plan,
        changes=changes,
    )
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="subscription_plan.update",
        resource_type="subscription_plan",
        resource_id=updated.id,
        ip_address=client_ip(request),
        details={
            "fields": sorted(changes.keys()),
            "before": before,
            "after": _plan_snapshot(updated),
        },
    )
    return updated


@router.delete(
    "/subscription-plans/{plan_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Exclui plano sem assinaturas",
)
async def delete_subscription_plan_endpoint(
    plan_id: UUID,
    request: Request,
    principal: Principal = Depends(_require_manager),
    session: AsyncSession = Depends(get_tenant_session),
) -> None:
    plan = await session.scalar(
        select(SubscriptionPlan).where(SubscriptionPlan.id == plan_id)
    )
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plano não encontrado",
        )
    before = _plan_snapshot(plan)
    try:
        await delete_subscription_plan(session, plan=plan)
    except CatalogInUseError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Plano possui assinaturas e não pode ser excluído",
        ) from exc
    await record_audit(
        session,
        tenant_id=principal.tenant_id,
        actor=principal,
        action="subscription_plan.delete",
        resource_type="subscription_plan",
        resource_id=plan_id,
        ip_address=client_ip(request),
        details={"before": before},
    )
