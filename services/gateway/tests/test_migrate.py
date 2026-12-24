from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import database_url_for_tests
from gateway.migrate import migrate


async def test_one_command_migrates_every_schema_and_can_be_repeated(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("SET LOCAL ROLE NONE"))  # the gateway may not do this
        await conn.execute(text("DROP SCHEMA accounts, reminders, journal, planner CASCADE"))
    await migrate(database_url_for_tests())
    await migrate(database_url_for_tests())
    async with engine.connect() as conn:
        for table in (
            "accounts.accounts",
            "reminders.reminders",
            "journal.entries",
            "planner.tasks",
        ):
            assert await conn.scalar(text("SELECT to_regclass(:table)"), {"table": table})
