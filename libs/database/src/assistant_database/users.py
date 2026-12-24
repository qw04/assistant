"""The database's users: one that owns the tables, and one for each service (ADR 0016).

python -m assistant_database.users   # uses DATABASE_URL and PASSWORDS_FOLDER

This makes the users and their passwords, or puts them right. It can be repeated, and it moves
a database that had one user for everything. DATABASE_URL has to lead to that first user, who
may do anything and gets no password: afterwards only a program on the database's own computer
gets in as them. Each password is made once and kept in PASSWORDS_FOLDER/<user>/password.
"""

import asyncio
import os
import secrets
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from assistant_database.engine import make_engine

SCHEMA_OWNER = "assistant_owner"
"""Runs the migrations and owns every schema. No service uses it."""


@dataclass(frozen=True)
class Rights:
    """What a service may do, in schemas and in single tables."""

    changes: tuple[str, ...] = ()
    """Schemas in which it reads and writes rows."""
    reads: tuple[str, ...] = ()
    """Tables outside those that it only reads, as schema.table."""


SERVICES: Mapping[str, Rights] = {
    "assistant_gateway": Rights(changes=("accounts", "journal", "planner", "reminders")),
    "assistant_planner": Rights(changes=("planner", "reminders"), reads=("accounts.accounts",)),
    "assistant_scheduler": Rights(changes=("reminders",)),
}
USERS = (SCHEMA_OWNER, *SERVICES)

_SCHEMAS = sorted({schema for rights in SERVICES.values() for schema in rights.changes})
_SERVICE_LIMITS = {
    "statement_timeout": "30s",
    "lock_timeout": "5s",
    "idle_in_transaction_session_timeout": "60s",
}
# A migration may work for long, but the app must not wait for it to get a lock.
_MIGRATION_LIMITS = {"lock_timeout": "10s", "idle_in_transaction_session_timeout": "60s"}


async def make_users(conn: AsyncConnection) -> None:
    """Make the users that are missing. They can't sign in before they have a password."""
    for user in USERS:
        await conn.execute(
            text(
                f"DO $$ BEGIN CREATE ROLE {user} LOGIN;"
                " EXCEPTION WHEN duplicate_object OR unique_violation THEN NULL; END $$"
            )
        )


async def set_up_users(first_user: AsyncEngine, passwords: Mapping[str, str]) -> None:
    """Do all of it or nothing, as the user that the database was made with."""
    async with first_user.begin() as conn:
        # A statement that fails is written to the database's log, and some hold a password.
        await conn.execute(text("SET LOCAL log_min_error_statement = panic"))
        await conn.execute(text("SET LOCAL lock_timeout = '10s'"))
        await make_users(conn)
        for user in USERS:
            await _put_right(conn, user, passwords[user])
        await _hand_over_tables(conn)
        await _allow_connecting(conn, USERS)
        await conn.execute(text("ALTER ROLE CURRENT_USER PASSWORD NULL"))


async def _put_right(conn: AsyncConnection, user: str, password: str) -> None:
    await conn.execute(
        text(
            f"ALTER ROLE {user} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS"
        )
    )
    with_password = await conn.scalar(
        text(f"SELECT format('ALTER ROLE {user} PASSWORD %L', CAST(:password AS text))"),
        {"password": password},
    )
    await conn.exec_driver_sql(with_password)
    for limit, value in (_MIGRATION_LIMITS if user == SCHEMA_OWNER else _SERVICE_LIMITS).items():
        await conn.execute(text(f"ALTER ROLE {user} SET {limit} = '{value}'"))


async def _hand_over_tables(conn: AsyncConnection) -> None:
    """Give the schemas' owner what the first user made. Indexes and counters go with their table.

    What is already right isn't touched, because changing it would lock tables in use.
    """
    statements = await conn.scalars(
        text("""
            SELECT format('ALTER SCHEMA %I OWNER TO %I', nspname, CAST(:owner AS text))
            FROM pg_namespace WHERE nspname = ANY(:schemas)
                AND nspowner <> CAST(:owner AS regrole)
            UNION ALL
            SELECT format('ALTER TABLE %I.%I OWNER TO %I', nspname, relname, CAST(:owner AS text))
            FROM pg_class JOIN pg_namespace ON pg_namespace.oid = relnamespace
            WHERE nspname = ANY(:schemas) AND relkind IN ('r', 'p')
                AND relowner <> CAST(:owner AS regrole)
        """),
        {"owner": SCHEMA_OWNER, "schemas": _SCHEMAS},
    )
    for statement in statements.all():
        await conn.exec_driver_sql(statement)


async def _allow_connecting(conn: AsyncConnection, users: Iterable[str]) -> None:
    """Without this, every user of the server may connect to the database."""
    name = await conn.scalar(text("SELECT quote_ident(current_database())"))
    await conn.exec_driver_sql(f"REVOKE ALL ON DATABASE {name} FROM PUBLIC")
    await conn.exec_driver_sql(f"GRANT CONNECT ON DATABASE {name} TO {', '.join(users)}")
    await conn.exec_driver_sql(f"GRANT CREATE ON DATABASE {name} TO {SCHEMA_OWNER}")


async def allow_services(schema_owner: AsyncEngine) -> None:
    """Give each service its rights and no others, new tables included. After migrations."""
    async with schema_owner.begin() as conn:
        found = await conn.scalars(
            text("SELECT nspname FROM pg_namespace WHERE nspname = ANY(:schemas)"),
            {"schemas": _SCHEMAS},
        )
        schemas = set(found.all())  # a test may have only some
        for user, rights in SERVICES.items():
            for schema in sorted(schemas):
                for things in ("TABLES IN SCHEMA", "SEQUENCES IN SCHEMA"):
                    await conn.execute(text(f"REVOKE ALL ON ALL {things} {schema} FROM {user}"))
                await conn.execute(text(f"REVOKE ALL ON SCHEMA {schema} FROM {user}"))
            for schema in sorted(schemas.intersection(rights.changes)):
                await conn.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {user}"))
                await conn.execute(
                    text(
                        "GRANT SELECT, INSERT, UPDATE, DELETE"
                        f" ON ALL TABLES IN SCHEMA {schema} TO {user}"
                    )
                )
                # Which migrations have run is for the schemas' owner to say.
                await conn.execute(text(f"REVOKE ALL ON {schema}.alembic_version FROM {user}"))
            for table in rights.reads:
                schema = table.partition(".")[0]
                if schema in schemas:
                    await conn.execute(text(f"GRANT USAGE ON SCHEMA {schema} TO {user}"))
                    await conn.execute(text(f"GRANT SELECT ON {table} TO {user}"))


def kept_passwords(folder: Path) -> dict[str, str]:
    """Every user's password, made now if they have none. Each has a folder of its own, so
    that a service can be given only its own."""
    passwords = {}
    for user in USERS:
        file = folder / user / "password"
        password = file.read_text().strip() if file.exists() else ""
        if not password:
            password = secrets.token_urlsafe(32)
            file.parent.mkdir(parents=True, exist_ok=True)
            new = file.with_name("password.new")  # renamed when whole, in case this is cut short
            new.write_text(password)
            new.chmod(0o444)  # the services don't run as the user that writes this
            new.replace(file)
        passwords[user] = password
    return passwords


async def main(database_url: str, passwords_folder: Path) -> None:
    engine = make_engine(database_url)
    try:
        await set_up_users(engine, kept_passwords(passwords_folder))
    finally:
        await engine.dispose()
    print("The database's users are set up.")


if __name__ == "__main__":
    asyncio.run(main(os.environ["DATABASE_URL"], Path(os.environ["PASSWORDS_FOLDER"])))
