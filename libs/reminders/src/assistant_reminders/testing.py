"""Helpers for tests that need a real, migrated Postgres."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_reminders.db import make_engine
from assistant_reminders.migrate import upgrade
from assistant_reminders.models import SCHEMA

DEFAULT_TEST_DATABASE_URL = "postgresql+asyncpg://assistant:assistant@localhost:5432/assistant_test"


def database_url_for_tests() -> str:
    return os.environ.get("TEST_DATABASE_URL", DEFAULT_TEST_DATABASE_URL)


@asynccontextmanager
async def migrated_engine() -> AsyncIterator[AsyncEngine]:
    """A fresh schema, migrated from zero, so tests also prove the migrations work."""
    engine = make_engine(database_url_for_tests())
    async with engine.begin() as conn:
        await conn.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
    await upgrade(engine)
    try:
        yield engine
    finally:
        await engine.dispose()


async def truncate(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text(f"TRUNCATE {SCHEMA}.reminders, {SCHEMA}.history"))
