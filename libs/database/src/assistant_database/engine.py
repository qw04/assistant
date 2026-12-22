from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(database_url: str) -> AsyncEngine:
    """`database_url` uses the asyncpg driver: postgresql+asyncpg://user:pass@host/db.

    A database error leaves out the values that were sent, because errors are
    logged and some values are secret, such as calendar links.
    """
    return create_async_engine(database_url, pool_pre_ping=True, hide_parameters=True)


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
