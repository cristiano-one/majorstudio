"""Testes das configurações centralizadas."""

from typing import Any

import pytest
from app.core.config import (
    DEFAULT_DATABASE_URL,
    DEFAULT_ENCRYPTION_KEY,
    DEFAULT_INTERNAL_API_TOKEN,
    DEFAULT_JWT_SECRET_KEY,
    DEFAULT_REDIS_URL,
    DEFAULT_STORAGE_ACCESS_KEY_ID,
    DEFAULT_STORAGE_SECRET_ACCESS_KEY,
    DEFAULT_SYSTEM_STEP_UP_SECRET,
    Settings,
    get_settings,
    is_system_step_up_secret_acceptable,
    settings,
    validate_api_production_step_up_secret,
)
from pydantic import ValidationError


def _production_kwargs() -> dict[str, Any]:
    return {
        "app_env": "production",
        "jwt_secret_key": "j" * 48,
        "encryption_key": "e" * 48,
        "internal_api_token": "t" * 32,
        "database_url": (
            "postgresql+asyncpg://major_app:db-pass-prod@postgres:5432/major"
        ),
        "system_step_up_secret": "step-up-secret-prod-42f8a1c9e7b3d650",
        "redis_url": "redis://:redis-pass-prod@redis:6379/0",
        "storage_provider": "s3",
        "storage_access_key_id": "prodstoragekey",
        "storage_secret_access_key": "prod-storage-secret-123",
        "payment_provider": "pix",
    }


def test_settings_have_expected_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """Valida os defaults da classe, independentemente do ambiente do CI."""
    for variable in ("APP_NAME", "APP_ENV", "DATABASE_URL", "REDIS_URL"):
        monkeypatch.delenv(variable, raising=False)

    fresh = Settings(_env_file=None)

    assert fresh.app_name == "Major Studio API"
    assert fresh.app_env == "development"
    assert fresh.database_url.startswith("postgresql+asyncpg://")
    assert fresh.redis_url.startswith("redis://")


def test_get_settings_returns_cached_instance() -> None:
    assert get_settings() is settings


def test_production_rejects_default_secrets() -> None:
    with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key=DEFAULT_JWT_SECRET_KEY,
            encryption_key=DEFAULT_ENCRYPTION_KEY,
            internal_api_token=DEFAULT_INTERNAL_API_TOKEN,
        )


def test_production_rejects_placeholder_secrets() -> None:
    kwargs = _production_kwargs()
    kwargs["internal_api_token"] = "CHANGE_ME"
    with pytest.raises(ValidationError, match="INTERNAL_API_TOKEN"):
        Settings(_env_file=None, **kwargs)


def test_production_accepts_strong_secrets() -> None:
    fresh = Settings(_env_file=None, **_production_kwargs())

    assert fresh.app_env == "production"
    assert fresh.jwt_secret_key == "j" * 48


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("database_url", DEFAULT_DATABASE_URL),
        ("database_url", "postgresql+asyncpg://major_app:major_app_dev_only@db/major"),
        ("redis_url", DEFAULT_REDIS_URL),
        ("redis_url", "redis://:major_dev_only@redis:6379/0"),
        ("redis_url", "redis://:CHANGE_ME@redis:6379/0"),
    ],
)
def test_production_rejects_dev_or_placeholder_infra_urls(
    field: str,
    value: str,
) -> None:
    kwargs = _production_kwargs()
    kwargs[field] = value
    with pytest.raises(ValidationError, match=field.upper()):
        Settings(_env_file=None, **kwargs)


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("storage_access_key_id", DEFAULT_STORAGE_ACCESS_KEY_ID),
        ("storage_access_key_id", ""),
        ("storage_secret_access_key", DEFAULT_STORAGE_SECRET_ACCESS_KEY),
        ("storage_secret_access_key", "CHANGE_ME"),
    ],
)
def test_production_rejects_default_s3_credentials(
    field: str,
    value: str,
) -> None:
    kwargs = _production_kwargs()
    kwargs[field] = value
    with pytest.raises(ValidationError, match=field.upper()):
        Settings(_env_file=None, **kwargs)


def test_production_rejects_mock_payment_provider() -> None:
    kwargs = _production_kwargs()
    kwargs["payment_provider"] = "mock"
    with pytest.raises(ValidationError, match="PAYMENT_PROVIDER"):
        Settings(_env_file=None, **kwargs)


@pytest.mark.parametrize(
    "secret",
    [
        "",
        "   ",
        "curto-demais",
        DEFAULT_SYSTEM_STEP_UP_SECRET,
        "CHANGE_ME-" + "x" * 40,
        "stepup-changeme-" + "x" * 40,
        "change-me-" + "x" * 40,
    ],
)
def test_production_rejects_weak_system_step_up_secret_on_api_startup(
    secret: str,
) -> None:
    with pytest.raises(ValueError, match="SYSTEM_STEP_UP_SECRET"):
        validate_api_production_step_up_secret(
            secret=secret,
            app_env="production",
        )
    assert not is_system_step_up_secret_acceptable(
        secret=secret,
        app_env="production",
    )


def test_production_accepts_strong_system_step_up_secret() -> None:
    kwargs = _production_kwargs()
    fresh = Settings(_env_file=None, **kwargs)
    assert fresh.system_step_up_secret == kwargs["system_step_up_secret"]
    validate_api_production_step_up_secret(
        secret=fresh.system_step_up_secret,
        app_env=fresh.app_env,
    )
    assert is_system_step_up_secret_acceptable(
        secret=fresh.system_step_up_secret,
        app_env=fresh.app_env,
    )
    assert len(DEFAULT_SYSTEM_STEP_UP_SECRET) >= 32


def test_production_settings_do_not_require_step_up_secret_for_workers() -> None:
    """Worker/scheduler/migrate instanciam Settings sem receber o segredo."""
    kwargs = _production_kwargs()
    kwargs.pop("system_step_up_secret")
    fresh = Settings(_env_file=None, **kwargs)
    assert fresh.system_step_up_secret == DEFAULT_SYSTEM_STEP_UP_SECRET


def test_default_step_up_secret_is_only_accepted_in_dev_test() -> None:
    for env in ("development", "dev", "test", "testing", "local"):
        assert is_system_step_up_secret_acceptable(
            secret=DEFAULT_SYSTEM_STEP_UP_SECRET,
            app_env=env,
        )
    for env in ("production", "prod", "staging", "homologation"):
        assert not is_system_step_up_secret_acceptable(
            secret=DEFAULT_SYSTEM_STEP_UP_SECRET,
            app_env=env,
        )


async def test_api_lifespan_rejects_weak_step_up_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main as main_module

    class _DummyRedis:
        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(main_module, "create_redis", lambda _url: _DummyRedis())
    monkeypatch.setattr(main_module.settings, "app_env", "production")
    monkeypatch.setattr(
        main_module.settings,
        "system_step_up_secret",
        DEFAULT_SYSTEM_STEP_UP_SECRET,
    )
    with pytest.raises(ValueError, match="SYSTEM_STEP_UP_SECRET"):
        async with main_module.lifespan(main_module.app):
            pass


def test_development_accepts_default_infra_and_mock_payment() -> None:
    fresh = Settings(_env_file=None, app_env="development")
    assert fresh.database_url == DEFAULT_DATABASE_URL
    assert fresh.redis_url == DEFAULT_REDIS_URL
    assert fresh.payment_provider == "mock"
    assert fresh.storage_access_key_id == DEFAULT_STORAGE_ACCESS_KEY_ID
    assert fresh.system_step_up_secret == DEFAULT_SYSTEM_STEP_UP_SECRET
    assert len(DEFAULT_SYSTEM_STEP_UP_SECRET) >= 32


def _mercadopago_prod_kwargs() -> dict[str, Any]:
    kwargs = _production_kwargs()
    kwargs.update(
        {
            "payment_provider": "mercadopago",
            "mercado_pago_client_id": "client-id-123",
            "mercado_pago_client_secret": "client-secret-1234567890",
            "mercado_pago_webhook_secret": "webhook-secret-1234567890",
            "mercado_pago_platform_access_token": "APP_USR-token-1234567890",
        }
    )
    return kwargs


def test_production_accepts_mercadopago_with_credentials() -> None:
    fresh = Settings(_env_file=None, **_mercadopago_prod_kwargs())
    assert fresh.payment_provider == "mercadopago"


@pytest.mark.parametrize(
    "field",
    [
        "mercado_pago_client_id",
        "mercado_pago_client_secret",
        "mercado_pago_webhook_secret",
        "mercado_pago_platform_access_token",
    ],
)
def test_production_requires_mercadopago_credentials(field: str) -> None:
    kwargs = _mercadopago_prod_kwargs()
    kwargs[field] = ""
    with pytest.raises(ValidationError, match=field.upper()):
        Settings(_env_file=None, **kwargs)
