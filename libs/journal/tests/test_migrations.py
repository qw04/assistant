from uuid import UUID, uuid4, uuid5

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.migrations import upgrade
from assistant_database.testing import schema_differences
from assistant_journal.models import Base


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        assert await conn.run_sync(schema_differences, Base.metadata) == []


async def test_existing_entries_of_quick_tasks_are_told_apart(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA journal CASCADE"))
    await upgrade(engine, "assistant_journal", "0001")
    quick, written = uuid5(UUID(int=0), "a task"), uuid4()
    async with engine.begin() as conn:
        for entry_id in (quick, written):
            await conn.execute(
                text(
                    "INSERT INTO journal.entries (id, user_id, text, change_number)"
                    " VALUES (:id, 'owner', 'Practise scales', 1)"
                ),
                {"id": entry_id},
            )
    await upgrade(engine, "assistant_journal")
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT id, kind, text_version FROM journal.entries"))
        assert {tuple(row) for row in rows} == {(quick, "quick", 1), (written, "written", 1)}


async def test_categories_set_before_readings_existed_are_the_owners(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA journal CASCADE"))
    await upgrade(engine, "assistant_journal", "0005")
    filed, unfiled, category = uuid4(), uuid4(), uuid4()
    async with engine.begin() as conn:
        for entry_id in (filed, unfiled):
            await conn.execute(
                text(
                    "INSERT INTO journal.entries"
                    " (id, user_id, kind, text, text_version, created_at, change_number)"
                    " VALUES (:id, 'owner', 'written', 'Practise scales', 1, now(), 1)"
                ),
                {"id": entry_id},
            )
        await conn.execute(
            text(
                "INSERT INTO journal.categories (id, user_id, name, created_at, change_number)"
                " VALUES (:id, 'owner', 'Piano', now(), 1)"
            ),
            {"id": category},
        )
        await conn.execute(
            text("INSERT INTO journal.entry_categories VALUES (:entry, :category)"),
            {"entry": filed, "category": category},
        )
    await upgrade(engine, "assistant_journal")
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT id, filed_by_owner FROM journal.entries"))
        assert {tuple(row) for row in rows} == {(filed, True), (unfiled, False)}
