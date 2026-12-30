"""Ambiente de execução do Alembic (assíncrono, com asyncpg)."""

import asyncio
from logging.config import fileConfig

from alembic import context
from app.core.config import DEFAULT_MIGRATION_DATABASE_URL, settings
from app.db.base import Base
from app.models import Tenant, User  # noqa: F401
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def _database_url() -> str:
    """Prioriza a URL definida no Config (testes) e cai para o owner/migrations."""
    url = config.get_main_option("sqlalchemy.url")
    if url:
        return url
    migration_url = settings.migration_database_url.strip()
    if settings.app_env.strip().lower() in {"production", "prod"}:
        upper = migration_url.upper()
        if (
            not migration_url
            or migration_url == DEFAULT_MIGRATION_DATABASE_URL
            or "CHANGE_ME" in upper
            or "DEV_ONLY" in upper
        ):
            raise RuntimeError(
                "MIGRATION_DATABASE_URL (owner/DDL) obrigatória em produção"
            )
    return migration_url


def _run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def _run_async_migrations() -> None:
    engine = create_async_engine(_database_url())
    async with engine.connect() as connection:
        await connection.run_sync(_run_migrations)
    await engine.dispose()


def run_migrations_online() -> None:
    asyncio.run(_run_async_migrations())


if context.is_offline_mode():
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()
else:
    run_migrations_online()
