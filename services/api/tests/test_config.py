"""Testes das configurações centralizadas."""

import pytest
from app.core.config import (
    DEFAULT_ENCRYPTION_KEY,
    DEFAULT_INTERNAL_API_TOKEN,
    DEFAULT_JWT_SECRET_KEY,
    Settings,
    get_settings,
    settings,
)
from pydantic import ValidationError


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
    with pytest.raises(ValidationError, match="INTERNAL_API_TOKEN"):
        Settings(
            _env_file=None,
            app_env="production",
            jwt_secret_key="j" * 40,
            encryption_key="e" * 44,
            internal_api_token="CHANGE_ME",
        )


def test_production_accepts_strong_secrets() -> None:
    fresh = Settings(
        _env_file=None,
        app_env="production",
        jwt_secret_key="j" * 48,
        encryption_key="e" * 48,
        internal_api_token="t" * 32,
    )

    assert fresh.app_env == "production"
    assert fresh.jwt_secret_key == "j" * 48
