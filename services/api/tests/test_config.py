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
    DEFAULT_SYSTEM_DATABASE_URL,
    Settings,
    get_settings,
    settings,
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
        "system_database_url": (
            "postgresql+asyncpg://major_system:sys-pass-prod@postgres:5432/major"
        ),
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
        ("system_database_url", ""),
        ("system_database_url", DEFAULT_SYSTEM_DATABASE_URL),
        ("system_database_url", "postgresql+asyncpg://major_system:CHANGE_ME_SYSTEM@postgres:5432/major"),
        ("system_database_url", "postgresql+asyncpg://major_system:major_system_dev_only@postgres:5432/major"),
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


def test_production_rejects_system_url_equal_to_app_url() -> None:
    kwargs = _production_kwargs()
    kwargs["system_database_url"] = kwargs["database_url"]
    with pytest.raises(ValidationError, match="SYSTEM_DATABASE_URL"):
        Settings(_env_file=None, **kwargs)


def test_development_accepts_default_infra_and_mock_payment() -> None:
    fresh = Settings(_env_file=None, app_env="development")
    assert fresh.database_url == DEFAULT_DATABASE_URL
    assert fresh.redis_url == DEFAULT_REDIS_URL
    assert fresh.payment_provider == "mock"
    assert fresh.storage_access_key_id == DEFAULT_STORAGE_ACCESS_KEY_ID
