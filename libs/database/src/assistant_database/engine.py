from pathlib import Path

from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def make_engine(database_url: str, password_file: Path | None = None) -> AsyncEngine:
    """`database_url` uses the asyncpg driver: postgresql+asyncpg://user@host/db.

    The password comes from `password_file` when there is one.

    A database error leaves out the values that were sent, because errors are
    logged and some values are secret, such as calendar links.
    """
    url = make_url(database_url)
    if password_file is not None:
        url = url.set(password=password_file.read_text().strip())
    return create_async_engine(url, pool_pre_ping=True, hide_parameters=True)


def make_sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)
