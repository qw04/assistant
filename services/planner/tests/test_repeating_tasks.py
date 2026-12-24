"""The planner service keeps the tasks of repeating ones coming."""

import asyncio
from datetime import UTC, date, datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import database_url_for_tests
from assistant_planner.repeating import NewRepeatingTask, TaskRepeat
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.store import PlannerStore
from planner.app import create_app
from planner.loop import RepeatingTasks
from planner.settings import Settings

ME = "me"
LONDON = ZoneInfo("Europe/London")
NOW = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)


async def add_daily(repeating: RepeatingTaskStore, now: datetime) -> None:
    new = NewRepeatingTask(
        id=uuid4(),
        entry_id=uuid4(),
        title="Practise scales",
        repeats=TaskRepeat.DAILY,
        first_day=now.astimezone(LONDON).date(),
        duration_minutes=60,
        deadline_time=None,
        importance=None,
        activity=None,
    )
    await repeating.add(ME, new, now)


def runner(repeating: RepeatingTaskStore, now: datetime) -> RepeatingTasks:
    return RepeatingTasks(repeating, ME, clock=lambda: now)


async def seen(plans: PlannerStore) -> dict[date | None, str]:
    return {task.occurs_on: task.status.value for task in await plans.list_tasks(ME)}


async def test_a_new_day_adds_a_task_and_lapses_the_last_one(
    plans: PlannerStore, repeating: RepeatingTaskStore
) -> None:
    await add_daily(repeating, NOW)
    await runner(repeating, NOW + timedelta(days=1)).tick()
    assert await seen(plans) == {
        date(2027, 1, 9): "lapsed",
        **{date(2027, 1, day): "open" for day in range(10, 17)},
    }


async def test_looking_when_nothing_is_due_changes_nothing(
    plans: PlannerStore, repeating: RepeatingTaskStore
) -> None:
    await add_daily(repeating, NOW)
    before = await plans.last_change(ME)
    await runner(repeating, NOW + timedelta(hours=12)).tick()
    # A new change number would make the service go through every block's reminder again.
    assert await plans.last_change(ME) == before


async def test_two_copies_running_together_make_no_duplicates(
    plans: PlannerStore, repeating: RepeatingTaskStore
) -> None:
    await add_daily(repeating, NOW)
    tomorrow = NOW + timedelta(days=1)
    await asyncio.gather(*(runner(repeating, tomorrow).tick() for _ in range(3)))
    assert len(await plans.list_tasks(ME)) == 8


@pytest.mark.usefixtures("let_me_in")
async def test_the_service_keeps_them_coming(
    engine: AsyncEngine, plans: PlannerStore, repeating: RepeatingTaskStore
) -> None:
    # The service reads the real clock, so add the repeating task as if it was yesterday.
    await add_daily(repeating, datetime.now(UTC) - timedelta(days=1))
    app = create_app(Settings(database_url=database_url_for_tests()), engine=engine)
    async with app.router.lifespan_context(app):
        for _ in range(200):
            if len(await plans.list_tasks(ME)) == 8:
                break
            await asyncio.sleep(0.01)
    assert len(await plans.list_tasks(ME)) == 8
