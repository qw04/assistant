"""Apply a domain library's Alembic migrations to its own schema (ADR 0002).

Each library keeps its migrations in a `migrations` folder and is named here by
its import name, such as "assistant_reminders". Migrations share the caller's
connection (the Alembic cookbook's "connection sharing" recipe), so tests and
services can run them from async code.
"""

from collections.abc import Callable
from importlib.resources import files

from alembic import command, context
from alembic.config import Config
from sqlalchemy import Connection, MetaData, text
from sqlalchemy.ext.asyncio import AsyncEngine


def alembic_config(library: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(files(library) / "migrations"))
    return cfg


async def upgrade(engine: AsyncEngine, library: str, revision: str = "head") -> None:
    """Bring the library's schema up to `revision`. Repeating it changes nothing."""

    def run(connection: Connection) -> None:
        cfg = alembic_config(library)
        cfg.attributes["connection"] = connection
        command.upgrade(cfg, revision)

    async with engine.begin() as connection:
        await connection.run_sync(run)


def only_schema(schema: str | None) -> Callable[..., bool]:
    """An Alembic `include_name` filter: compare this schema and ignore the others."""
    return lambda name, type_, _parent: type_ != "schema" or name == schema


def run_env(metadata: MetaData) -> None:
    """The whole body of a library's Alembic `env.py`."""
    schema = metadata.schema
    connection = context.config.attributes.get("connection")
    if connection is None or schema is None:
        raise RuntimeError("run migrations with `python -m gateway.migrate`")
    connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
    context.configure(
        connection=connection,
        target_metadata=metadata,
        version_table_schema=schema,
        include_schemas=True,
        include_name=only_schema(schema),
    )
    with context.begin_transaction():
        context.run_migrations()
