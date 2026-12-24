"""The reminders that blocks get, as the owner would see them."""

import asyncio
from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import AsyncMock
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import database_url_for_tests
from assistant_planner.checking import PlannedBlock
from assistant_planner.rules import Span
from assistant_planner.store import NewTask, PlannerStore
from assistant_reminders.lifecycle import ReminderStatus
from assistant_reminders.store import ReminderStore
from planner.app import create_app
from planner.loop import EveryAccount, ReminderSync
from planner.settings import Settings

ME = "me"
LONDON = ZoneInfo("Europe/London")
SATURDAY = date(2027, 1, 9)
NOW = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, 9, hour, minute, tzinfo=UTC)


async def add_task(plans: PlannerStore, title: str = "Practise scales") -> UUID:
    new = NewTask(id=uuid4(), entry_id=uuid4(), title=title, duration_minutes=60)
    await plans.add_task(ME, new)
    return new.id


async def submit(plans: PlannerStore, version: int, *blocks: tuple[UUID, datetime]) -> None:
    """Replace the day with hour-long blocks."""
    proposed = [PlannedBlock(task, Span(s, s + timedelta(hours=1))) for task, s in blocks]
    await plans.submit_day_plan(ME, SATURDAY, version, proposed, NOW)


async def plan_day(plans: PlannerStore, *titles: str) -> list[UUID]:
    """Plan the day with a new task at 09:00, another at 11:00 and so on."""
    tasks = [await add_task(plans, title) for title in titles]
    await submit(plans, 0, *((task, at(9 + 2 * n)) for n, task in enumerate(tasks)))
    return tasks


def make_sync(plans: PlannerStore, reminders: ReminderStore, now: datetime = NOW) -> ReminderSync:
    return ReminderSync(plans, reminders, ME, clock=lambda: now)


async def seen(reminders: ReminderStore) -> list[tuple[str, datetime, str]]:
    return [(r.title, r.due_at, r.status.value) for r in await reminders.list(ME)]


async def test_each_block_gets_one_reminder_at_its_start(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    await plan_day(plans, "Practise scales", "Tidy desk")
    sync = make_sync(plans, reminders)
    await sync.tick()
    await sync.tick()
    await make_sync(plans, reminders).tick()  # a restarted service starts from nothing
    assert await seen(reminders) == [
        ("Practise scales", at(9), "scheduled"),
        ("Tidy desk", at(11), "scheduled"),
    ]
    plan = await plans.day_plan(ME, SATURDAY)
    assert plan is not None
    assert [r.block_id for r in await reminders.list(ME)] == [b.id for b in plan.blocks]


async def test_moving_a_block_cancels_its_reminder_and_sets_a_new_one(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    task, stays = await plan_day(plans, "Practise scales", "Tidy desk")
    sync = make_sync(plans, reminders)
    await sync.tick()
    await submit(plans, 1, (task, at(15)), (stays, at(11)))
    await sync.tick()
    assert await seen(reminders) == [
        ("Practise scales", at(9), "cancelled"),
        ("Tidy desk", at(11), "scheduled"),
        ("Practise scales", at(15), "scheduled"),
    ]


async def test_a_crash_before_the_reminders_are_saved_is_repaired_on_the_next_run(
    plans: PlannerStore, reminders: ReminderStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    [task] = await plan_day(plans, "Practise scales")
    sync = make_sync(plans, reminders)
    await sync.tick()
    await submit(plans, 1, (task, at(15)))
    with monkeypatch.context() as patch:
        patch.setattr(ReminderStore, "match_blocks", AsyncMock(side_effect=ConnectionError))
        with pytest.raises(ConnectionError):
            await sync.tick()
    await sync.tick()
    assert await seen(reminders) == [
        ("Practise scales", at(9), "cancelled"),
        ("Practise scales", at(15), "scheduled"),
    ]


async def test_what_the_owner_did_to_a_reminder_is_left_alone(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    await plan_day(plans, "Practise scales", "Tidy desk")
    await make_sync(plans, reminders).tick()
    first, second = await reminders.list(ME)
    await reminders.snooze(ME, first.id, until=at(12), now=NOW)
    await reminders.cancel(ME, second.id, now=NOW)
    await make_sync(plans, reminders).tick()
    assert await seen(reminders) == [
        ("Tidy desk", at(11), "cancelled"),
        ("Practise scales", at(12), "scheduled"),
    ]


async def test_a_finished_reminder_of_a_dropped_block_stays_finished(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    await plan_day(plans, "Practise scales")
    await make_sync(plans, reminders).tick()
    [reminder] = await reminders.list(ME)
    await reminders.complete(ME, reminder.id, now=NOW)
    await submit(plans, 1)
    await make_sync(plans, reminders).tick()
    assert await seen(reminders) == [("Practise scales", at(9), "completed")]


async def test_only_blocks_that_have_not_ended_get_a_late_reminder(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    await plan_day(plans, "Over", "Under way")
    await make_sync(plans, reminders, now=at(11, 30)).tick()
    assert await seen(reminders) == [("Under way", at(11), "scheduled")]


async def test_two_copies_running_together_make_no_duplicates(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    await plan_day(plans, *(f"task {n}" for n in range(5)))
    await asyncio.gather(*(make_sync(plans, reminders).tick() for _ in range(3)))
    assert len(await reminders.list(ME, ReminderStatus.SCHEDULED)) == 5


async def test_run_survives_a_failing_tick(
    plans: PlannerStore, reminders: ReminderStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await plan_day(plans, "Practise scales")
    real, calls = PlannerStore.last_change, 0

    async def flaky(self: PlannerStore, user_id: str) -> int:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise ConnectionError
        return await real(self, user_id)

    monkeypatch.setattr(PlannerStore, "last_change", flaky)

    async def only_me() -> list[str]:
        return [ME]

    sync = EveryAccount(only_me, lambda _: make_sync(plans, reminders), interval_seconds=0.01)
    stop = asyncio.Event()
    running = asyncio.create_task(sync.run(stop))
    for _ in range(200):
        if calls >= 3:
            break
        await asyncio.sleep(0.01)
    stop.set()
    await running
    assert len(await reminders.list(ME)) == 1


@pytest.mark.usefixtures("let_me_in")
async def test_the_service_starts_syncs_and_reports_health(
    engine: AsyncEngine, plans: PlannerStore, reminders: ReminderStore
) -> None:
    # The service reads the real clock, so plan a day that is still to come.
    task = await add_task(plans)
    day = datetime.now(LONDON).date() + timedelta(days=2)
    start = datetime.combine(day, time(12), LONDON).astimezone(UTC)
    block = PlannedBlock(task, Span(start, start + timedelta(hours=1)))
    await plans.submit_day_plan(ME, day, 0, [block], datetime.now(UTC))
    app = create_app(Settings(database_url=database_url_for_tests()), engine=engine)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        assert (await client.get("/healthz")).json() == {"status": "ok"}
        assert (await client.get("/readyz")).json() == {"status": "ready"}
        for _ in range(200):
            if await reminders.list(ME):
                break
            await asyncio.sleep(0.01)
    assert [r.due_at for r in await reminders.list(ME)] == [start]


async def test_renaming_a_task_renames_its_waiting_reminders(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    task, _ = await plan_day(plans, "Practise scals", "Tidy desk")
    await submit(plans, 1, (task, at(9)), (task, at(13)))
    sync = make_sync(plans, reminders)
    await sync.tick()
    done, _ = await reminders.list(ME)
    await reminders.complete(ME, done.id, now=NOW)
    await plans.edit_task(ME, task, {"title": "Practise scales"}, now=NOW)
    await sync.tick()
    assert await seen(reminders) == [
        ("Practise scals", at(9), "completed"),  # finished reminders stay as they were
        ("Practise scales", at(13), "scheduled"),
    ]


async def test_closing_a_task_cancels_the_reminders_of_the_blocks_it_frees(
    plans: PlannerStore, reminders: ReminderStore
) -> None:
    [task] = await plan_day(plans, "Practise scales")
    sync = make_sync(plans, reminders)
    await sync.tick()
    await plans.complete_task(ME, task, NOW)
    await sync.tick()
    assert await seen(reminders) == [("Practise scales", at(9), "cancelled")]
