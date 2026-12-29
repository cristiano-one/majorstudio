"""Testes unitários das regras puras de status de billing."""

from datetime import date
from uuid import uuid4

from app.models import TenantBilling, TenantBillingStatus
from app.modules.billing.service import evaluate_billing_status


def _billing(
    *,
    status: TenantBillingStatus = TenantBillingStatus.ACTIVE,
    paid_until: date | None = None,
    grace_days: int = 5,
    access_override_until: date | None = None,
) -> TenantBilling:
    return TenantBilling(
        tenant_id=uuid4(),
        status=status,
        paid_until=paid_until,
        grace_days=grace_days,
        access_override_until=access_override_until,
    )


def test_evaluate_keeps_terminal_or_unpaid_status() -> None:
    today = date(2026, 2, 10)
    assert (
        evaluate_billing_status(
            _billing(status=TenantBillingStatus.ACTIVE, paid_until=None),
            today=today,
        )
        == TenantBillingStatus.ACTIVE
    )
    assert (
        evaluate_billing_status(
            _billing(status=TenantBillingStatus.BLOCKED, paid_until=date(2026, 1, 1)),
            today=today,
        )
        == TenantBillingStatus.BLOCKED
    )
    assert (
        evaluate_billing_status(
            _billing(status=TenantBillingStatus.CANCELED, paid_until=date(2026, 1, 1)),
            today=today,
        )
        == TenantBillingStatus.CANCELED
    )


def test_evaluate_active_past_due_and_blocked_boundaries() -> None:
    paid_until = date(2026, 2, 5)
    billing = _billing(
        status=TenantBillingStatus.ACTIVE,
        paid_until=paid_until,
        grace_days=5,
    )
    assert (
        evaluate_billing_status(billing, today=paid_until)
        == TenantBillingStatus.ACTIVE
    )
    assert (
        evaluate_billing_status(billing, today=date(2026, 2, 6))
        == TenantBillingStatus.PAST_DUE
    )
    assert (
        evaluate_billing_status(billing, today=date(2026, 2, 10))
        == TenantBillingStatus.PAST_DUE
    )
    assert (
        evaluate_billing_status(billing, today=date(2026, 2, 11))
        == TenantBillingStatus.BLOCKED
    )
    past_due = _billing(
        status=TenantBillingStatus.PAST_DUE,
        paid_until=paid_until,
        grace_days=5,
    )
    assert (
        evaluate_billing_status(past_due, today=date(2026, 2, 10))
        == TenantBillingStatus.PAST_DUE
    )
    assert (
        evaluate_billing_status(past_due, today=date(2026, 1, 1))
        == TenantBillingStatus.ACTIVE
    )


def test_evaluate_respects_manual_access_override() -> None:
    override_until = date(2026, 2, 20)
    billing = _billing(
        status=TenantBillingStatus.ACTIVE,
        paid_until=date(2026, 2, 5),
        grace_days=5,
        access_override_until=override_until,
    )
    assert (
        evaluate_billing_status(billing, today=date(2026, 2, 20))
        == TenantBillingStatus.ACTIVE
    )
    assert (
        evaluate_billing_status(billing, today=date(2026, 2, 21))
        == TenantBillingStatus.BLOCKED
    )

    past_due = _billing(
        status=TenantBillingStatus.PAST_DUE,
        paid_until=date(2026, 2, 5),
        grace_days=5,
        access_override_until=override_until,
    )
    assert (
        evaluate_billing_status(past_due, today=date(2026, 2, 10))
        == TenantBillingStatus.ACTIVE
    )
    assert (
        evaluate_billing_status(past_due, today=date(2026, 2, 21))
        == TenantBillingStatus.BLOCKED
    )
