"""Testes unitários da janela de 24h e dos parâmetros de template Meta."""

from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from app.modules.automations.service import render_meta_template_parameters
from app.modules.automations.template_params import parse_meta_template_params
from app.modules.whatsapp.policy import (
    CUSTOMER_SERVICE_WINDOW,
    is_within_customer_service_window,
)

pytestmark = [pytest.mark.security]


def test_customer_service_window_is_24_hours() -> None:
    assert timedelta(hours=24) == CUSTOMER_SERVICE_WINDOW


def test_window_open_exactly_at_24h_and_expired_after() -> None:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    assert is_within_customer_service_window(
        now - timedelta(hours=24),
        now=now,
    )
    assert not is_within_customer_service_window(
        now - timedelta(hours=24, microseconds=1),
        now=now,
    )
    assert not is_within_customer_service_window(
        now - timedelta(days=2),
        now=now,
    )


def test_window_without_inbound_is_closed() -> None:
    assert not is_within_customer_service_window(None)
    assert not is_within_customer_service_window(None, now=datetime.now(UTC))


def test_window_normalizes_naive_and_timezone_aware_datetimes() -> None:
    now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)
    naive_last = datetime(2026, 12, 27, 12, 0)
    assert is_within_customer_service_window(naive_last, now=now)
    # 09:00 em UTC-3 equivale a 12:00 UTC do dia anterior (24h exatas).
    brt = timezone(timedelta(hours=-3))
    assert is_within_customer_service_window(
        datetime(2026, 12, 27, 9, 0, tzinfo=brt),
        now=now,
    )
    assert not is_within_customer_service_window(
        datetime(2026, 12, 27, 8, 59, tzinfo=brt),
        now=now,
    )


def test_parse_meta_template_params_validates_empty_and_unknown_keys() -> None:
    assert parse_meta_template_params(None) == []
    assert parse_meta_template_params("") == []
    assert parse_meta_template_params("   ") == []
    assert parse_meta_template_params(" first_name , service ") == [
        "first_name",
        "service",
    ]
    for invalid in (
        "first_name,,date",
        "first_name,",
        ",first_name",
        "first_name,unknown",
        "tenant_id",
    ):
        with pytest.raises(ValueError):
            parse_meta_template_params(invalid)


def test_render_meta_template_parameters_preserves_configured_order(
    monkeypatch,
) -> None:
    from app.core.config import settings

    monkeypatch.setattr(settings, "default_tenant_timezone", "America/Sao_Paulo")
    monkeypatch.setattr(
        settings,
        "public_booking_base_url",
        "https://major.test",
    )
    client = SimpleNamespace(
        full_name="Maria Souza",
        phone="5511999999999",
    )
    appointment = SimpleNamespace(
        client_name="Maria Cliente",
        service=SimpleNamespace(name="Corte"),
        collaborator=SimpleNamespace(full_name="João"),
        starts_at=datetime(2026, 12, 29, 13, 0, tzinfo=UTC),
        checkin_token="token-checkin",
    )
    params = render_meta_template_parameters(
        "checkin_url,first_name,service,date,time",
        client=client,  # type: ignore[arg-type]
        appointment=appointment,  # type: ignore[arg-type]
        tenant_slug="clinica-teste",
    )
    assert params == [
        "https://major.test/checkin/clinica-teste/token-checkin",
        "Maria",
        "Corte",
        "29/12/2026",
        "10:00",
    ]
    assert render_meta_template_parameters(
        None,
        client=client,  # type: ignore[arg-type]
        appointment=appointment,  # type: ignore[arg-type]
    ) == []
    with pytest.raises(ValueError):
        render_meta_template_parameters(
            "first_name,segredo",
            client=client,  # type: ignore[arg-type]
            appointment=appointment,  # type: ignore[arg-type]
        )
