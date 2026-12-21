"""Apply this package's migrations.

    python -m assistant_reminders.migrate   # uses DATABASE_URL

Migrations share the caller's connection (the Alembic cookbook's
"connection sharing" recipe), so tests and services can run them from async code.
"""

import asyncio
import os
from importlib.resources import files

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_reminders.db import make_engine


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(files("assistant_reminders") / "migrations"))
    return cfg


def _upgrade(connection: Connection) -> None:
    cfg = alembic_config()
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


async def upgrade(engine: AsyncEngine) -> None:
    async with engine.begin() as connection:
        await connection.run_sync(_upgrade)


async def _main() -> None:
    engine = make_engine(os.environ["DATABASE_URL"])
    try:
        await upgrade(engine)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(_main())
