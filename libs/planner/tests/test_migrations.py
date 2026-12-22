from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_database.migrations import upgrade
from assistant_database.testing import schema_differences
from assistant_planner.lifecycle import TaskStatus
from assistant_planner.models import Base
from assistant_planner.store import PlannerStore


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        assert await conn.run_sync(schema_differences, Base.metadata) == []


async def test_tasks_from_before_statuses_are_open(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA planner CASCADE"))
    await upgrade(engine, "assistant_planner", "0001")
    async with engine.begin() as conn:
        await conn.execute(
            text("""
                INSERT INTO planner.tasks
                    (id, user_id, entry_id, title, duration_minutes, change_number)
                VALUES (:id, 'me', :id, 'Practise scales', 60, 1)
            """),
            {"id": UUID(int=1)},
        )
    await upgrade(engine, "assistant_planner")

    [task] = await PlannerStore(make_sessions(engine)).list_tasks("me")
    assert (task.title, task.status) == ("Practise scales", TaskStatus.OPEN)
