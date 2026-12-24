"""Helpers for tests that need a real, migrated Postgres."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, MetaData, make_url, text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from assistant_database.engine import make_engine
from assistant_database.migrations import only_schema, upgrade
from assistant_database.users import allow_services, make_users

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://postgres@localhost:5433/assistant_test"


def database_url_for_tests() -> str:
    """Tests empty this database, so anything not named as one for tests is refused."""
    url = os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)
    _refuse_real_data(make_url(url).database)
    return url


def _refuse_real_data(database: str | None) -> None:
    if not (database or "").endswith("_test"):
        raise RuntimeError(f"tests empty their database, and {database!r} doesn't end in _test")


def engine_for_tests(user: str | None = None) -> AsyncEngine:
    """An engine that may do only what `user` may, or anything if none is named."""
    as_user = {"server_settings": {"role": user}} if user else {}
    return create_async_engine(database_url_for_tests(), hide_parameters=True, connect_args=as_user)


@asynccontextmanager
async def migrated_engine(
    libraries: dict[str, MetaData], user: str | None = None
) -> AsyncIterator[AsyncEngine]:
    """Fresh schemas, migrated from zero, so tests also prove the migrations work.

    `libraries` maps each library's import name to its tables. With `user`, what the tests do
    is held to the rights of that service.
    """
    superuser = make_engine(database_url_for_tests())
    async with superuser.begin() as conn:
        await make_users(conn)
        for metadata in libraries.values():
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {metadata.schema} CASCADE"))
    for library in libraries:
        await upgrade(superuser, library)
    await allow_services(superuser)
    await superuser.dispose()
    engine = engine_for_tests(user)
    try:
        yield engine
    finally:
        await engine.dispose()


async def truncate(engine: AsyncEngine, *metadatas: MetaData) -> None:
    """Empty every table of these libraries, whatever the engine's user may do."""
    _refuse_real_data(engine.url.database)
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE NONE"))
        for metadata in metadatas:
            tables = ", ".join(table.fullname for table in metadata.sorted_tables)
            await conn.execute(text(f"TRUNCATE {tables}"))


def schema_differences(connection: Connection, metadata: MetaData) -> list[object]:
    """What the migrated schema has that the models don't, or the other way round."""
    schema = metadata.schema
    ctx = MigrationContext.configure(
        connection,
        opts={
            "include_schemas": True,
            "include_name": only_schema(schema),
            "version_table_schema": schema,
        },
    )
    return list(compare_metadata(ctx, metadata))
