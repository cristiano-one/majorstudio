"""Contratos de automações e execuções."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.models import AutomationRunStatus, AutomationTrigger
from app.modules.automations.template_params import parse_meta_template_params


class AutomationRuleResponse(BaseModel):
    """Régua configurada pelo tenant."""

    id: UUID
    trigger: AutomationTrigger
    name: str
    template: str
    delay_minutes: int
    is_active: bool
    meta_template_name: str | None = None
    meta_template_language: str = "pt_BR"
    meta_template_params: str | None = None


class AutomationRuleUpdateRequest(BaseModel):
    """Atualização permitida na régua."""

    name: str | None = Field(default=None, min_length=2, max_length=120)
    template: str | None = Field(default=None, min_length=1, max_length=4000)
    is_active: bool | None = None
    meta_template_name: str | None = Field(default=None, max_length=128)
    meta_template_language: str | None = Field(
        default=None,
        min_length=2,
        max_length=16,
    )
    meta_template_params: str | None = Field(default=None, max_length=500)

    @field_validator(
        "meta_template_name",
        "meta_template_language",
        "meta_template_params",
        mode="before",
    )
    @classmethod
    def _strip_meta_template_fields(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value

    @field_validator("meta_template_params")
    @classmethod
    def _validate_meta_template_params(
        cls,
        value: str | None,
    ) -> str | None:
        if value is not None:
            parse_meta_template_params(value)
        return value


class AutomationRunResponse(BaseModel):
    """Log de execução."""

    id: UUID
    rule_id: UUID
    client_id: UUID
    appointment_id: UUID | None
    status: AutomationRunStatus
    scheduled_for: datetime
    sent_at: datetime | None
    error: str | None
    created_at: datetime


class AutomationRunSummary(BaseModel):
    """Resumo da execução manual/worker."""

    processed: int
    sent: int
    failed: int
    skipped: int
