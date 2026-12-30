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


# O console master/workers não usam mais credencial cross-tenant: a role de
# sistema é NOLOGIN/sem senha (migration 0057). As leituras globais passam por
# funções SECURITY DEFINER estreitas (app.modules.billing.system_queries)
# executadas na mesma sessão major_app (NOBYPASSRLS). O alias mantém o
# `Depends(get_system_session)` das rotas do console e faz o override de
# `get_session` nos testes cobri-las automaticamente.
get_system_session = get_session
