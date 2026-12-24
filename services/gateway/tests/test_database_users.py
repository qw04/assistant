"""The database's users as `docker compose up` sets them up, on a database of their own."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_engine
from assistant_database.migrations import upgrade
from assistant_database.testing import database_url_for_tests, truncate
from assistant_database.users import SCHEMA_OWNER, SERVICES, main
from gateway.migrate import LIBRARIES, migrate

DATABASE = "assistant_users_test"
FIRST_USER = "assistant_first_test"
OLD_PASSWORD = "the-old-one"
LET_ADA_IN = "INSERT INTO accounts.accounts VALUES ('me', 'ada@example.com', 'Ada', now())"


def address(user: str, password: str | None = None) -> str:
    url = make_url(database_url_for_tests())
    url = url.set(username=user, password=password, database=DATABASE)
    return url.render_as_string(hide_password=False)


@pytest.fixture
async def old() -> AsyncIterator[AsyncEngine]:
    """A database as it was before: one user for everything, with a password."""
    server = make_engine(database_url_for_tests())
    async with server.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        for statement in (
            f"DROP DATABASE IF EXISTS {DATABASE} WITH (FORCE)",
            f"DROP ROLE IF EXISTS {FIRST_USER}",
            f"CREATE ROLE {FIRST_USER} LOGIN SUPERUSER PASSWORD '{OLD_PASSWORD}'",
            f"CREATE DATABASE {DATABASE} OWNER {FIRST_USER}",
        ):
            await conn.execute(text(statement))
        engine = make_engine(address(FIRST_USER, OLD_PASSWORD))
        yield engine
        await engine.dispose()
        await conn.execute(text(f"DROP DATABASE {DATABASE} WITH (FORCE)"))
        await conn.execute(text(f"DROP ROLE {FIRST_USER}"))
    await server.dispose()


async def set_up(passwords: Path) -> None:
    """What `docker compose up` runs before the services start."""
    await main(address(FIRST_USER, OLD_PASSWORD), passwords)
    await migrate(address(SCHEMA_OWNER), passwords / SCHEMA_OWNER / "password")


def read(passwords: Path) -> dict[Path, str]:
    return {file: file.read_text() for file in passwords.glob("*/password")}


async def run_as(user: str, passwords: Path, statement: str) -> list[object]:
    """One statement from a new connection of this user, with their own password."""
    engine = make_engine(address(user), passwords / user / "password")
    try:
        async with engine.begin() as conn:
            result = await conn.execute(text(statement))
            return list(result.scalars()) if result.returns_rows else []
    finally:
        await engine.dispose()


async def test_an_existing_database_moves_to_the_new_users_and_keeps_its_data(
    old: AsyncEngine, tmp_path: Path
) -> None:
    for library in LIBRARIES:
        await upgrade(old, library)
    async with old.begin() as conn:
        await conn.execute(text(LET_ADA_IN))

    await set_up(tmp_path)

    for user in ("assistant_gateway", "assistant_planner", SCHEMA_OWNER):
        assert await run_as(user, tmp_path, "SELECT name FROM accounts.accounts") == ["Ada"]
    async with old.connect() as conn:
        first = {"user": FIRST_USER}
        password = "SELECT rolpassword FROM pg_authid WHERE rolname = :user"
        assert await conn.scalar(text(password), first) is None
        owned = "SELECT relname FROM pg_class WHERE relowner = CAST(:user AS regrole)"
        assert (await conn.scalars(text(owned), first)).all() == []


async def test_the_commands_compose_runs_set_up_a_new_database(
    old: AsyncEngine, tmp_path: Path
) -> None:
    for module, settings in (
        (
            "assistant_database.users",
            {"DATABASE_URL": address(FIRST_USER, OLD_PASSWORD), "PASSWORDS_FOLDER": str(tmp_path)},
        ),
        (
            "gateway.migrate",
            {
                "DATABASE_URL": address(SCHEMA_OWNER),
                "DATABASE_PASSWORD_FILE": str(tmp_path / SCHEMA_OWNER / "password"),
            },
        ),
    ):
        command = await asyncio.create_subprocess_exec(
            sys.executable, "-m", module, env={**os.environ, **settings}
        )
        assert await command.wait() == 0

    assert await run_as("assistant_gateway", tmp_path, "SELECT id FROM planner.tasks") == []


async def test_setting_up_again_keeps_the_passwords_and_the_data(
    old: AsyncEngine, tmp_path: Path
) -> None:
    await set_up(tmp_path)
    await run_as("assistant_gateway", tmp_path, LET_ADA_IN)
    before = read(tmp_path)
    assert len(set(before.values())) == 1 + len(SERVICES)

    async with old.begin() as someone_reading:  # it must not wait for a table in use
        await someone_reading.execute(text("SELECT 1 FROM accounts.accounts"))
        await asyncio.wait_for(set_up(tmp_path), timeout=5)

    assert read(tmp_path) == before
    names = await run_as("assistant_gateway", tmp_path, "SELECT name FROM accounts.accounts")
    assert names == ["Ada"]


async def test_each_service_can_do_only_what_it_needs(old: AsyncEngine, tmp_path: Path) -> None:
    await set_up(tmp_path)

    refused = {
        "assistant_gateway": ["SELECT 1 FROM accounts.alembic_version"],
        "assistant_planner": [
            "SELECT 1 FROM journal.entries",
            "SELECT 1 FROM accounts.sign_ins",
            "DELETE FROM accounts.accounts",
        ],
        "assistant_scheduler": [
            "SELECT 1 FROM accounts.accounts",
            "SELECT 1 FROM journal.entries",
            "SELECT 1 FROM planner.tasks",
        ],
    }
    for user, statements in refused.items():
        nobody_may = (
            "DROP TABLE reminders.reminders",
            "TRUNCATE reminders.reminders",
            "CREATE SCHEMA mine",
            "CREATE TEMPORARY TABLE mine (id int)",
            "SELECT pg_read_file('/etc/hostname')",
        )
        await run_as(user, tmp_path, "SELECT 1 FROM reminders.reminders")
        for statement in (*statements, *nobody_may):
            with pytest.raises(DBAPIError, match=r"permission denied|must be owner"):
                await run_as(user, tmp_path, statement)
    async with old.connect() as conn:
        powerful = """SELECT rolname FROM pg_roles WHERE rolname = ANY(:users)
            AND (rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication OR rolbypassrls)"""
        assert (
            await conn.scalars(text(powerful), {"users": [SCHEMA_OWNER, *SERVICES]})
        ).all() == []


async def test_what_a_service_does_has_time_limits(old: AsyncEngine, tmp_path: Path) -> None:
    await set_up(tmp_path)

    for user in SERVICES:
        for limit, value in (
            ("statement_timeout", "30s"),
            ("lock_timeout", "5s"),
            ("idle_in_transaction_session_timeout", "1min"),
        ):
            assert await run_as(user, tmp_path, f"SHOW {limit}") == [value]


async def test_a_database_not_named_as_one_for_tests_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real = make_url(database_url_for_tests()).set(database="assistant")
    monkeypatch.setenv("TEST_DATABASE_URL", real.render_as_string(hide_password=False))

    with pytest.raises(RuntimeError, match="_test"):
        database_url_for_tests()
    with pytest.raises(RuntimeError, match="_test"):
        await truncate(make_engine(real.render_as_string(hide_password=False)))
