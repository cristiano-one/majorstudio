"""Engine e sessões assíncronas do SQLAlchemy (asyncpg)."""

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings


def create_engine(url: str, *, echo: bool = False) -> AsyncEngine:
    """Cria um engine assíncrono a partir de uma URL de conexão."""
    return create_async_engine(url, echo=echo, pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    """Cria a fábrica de sessões assíncronas para um engine."""
    return async_sessionmaker(engine, expire_on_commit=False, autoflush=False)


engine = create_engine(settings.database_url)
session_factory = create_session_factory(engine)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dependência FastAPI que fornece uma sessão por requisição."""
    async with session_factory() as session:
        yield session


async def get_system_session() -> AsyncIterator[AsyncSession]:
    """Sessão cross-tenant exclusiva do console master/workers.

    O console do provedor precisa listar todos os tenants e os workers
    precisam descobrir quais tenants processar. A credencial de runtime
    (`major_app`) continua sujeita à RLS; esta sessão usa a role dedicada
    `major_system` (sem DDL/superuser, com BYPASSRLS e grants restritos às
    tabelas de billing/tenants/audit) e só é exposta atrás da senha master.
    """
    system_engine = create_engine(settings.runtime_system_database_url)
    system_factory = create_session_factory(system_engine)
    try:
        async with system_factory() as session:
            yield session
    finally:
        await system_engine.dispose()
