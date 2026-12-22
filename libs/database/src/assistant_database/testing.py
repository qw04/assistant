"""Helpers for tests that need a real, migrated Postgres."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import Connection, MetaData, text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_engine
from assistant_database.migrations import upgrade

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://assistant:assistant@localhost:5432/assistant_test"


def database_url_for_tests() -> str:
    return os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)


@asynccontextmanager
async def migrated_engine(libraries: dict[str, MetaData]) -> AsyncIterator[AsyncEngine]:
    """Fresh schemas, migrated from zero, so tests also prove the migrations work.

    `libraries` maps each library's import name to its tables.
    """
    engine = make_engine(database_url_for_tests())
    async with engine.begin() as conn:
        for metadata in libraries.values():
            await conn.execute(text(f"DROP SCHEMA IF EXISTS {metadata.schema} CASCADE"))
    for library in libraries:
        await upgrade(engine, library)
    try:
        yield engine
    finally:
        await engine.dispose()


async def truncate(engine: AsyncEngine, *metadatas: MetaData) -> None:
    """Empty every table of these libraries."""
    async with engine.begin() as conn:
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
            "include_name": lambda name, type_, _parent: type_ != "schema" or name == schema,
            "version_table_schema": schema,
        },
    )
    return list(compare_metadata(ctx, metadata))
