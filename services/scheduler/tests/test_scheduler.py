import asyncio
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_events import ReminderDue
from assistant_reminders.lifecycle import ReminderStatus
from assistant_reminders.store import NewReminder, ReminderStore
from assistant_reminders.testing import database_url_for_tests
from scheduler.app import create_app
from scheduler.loop import Scheduler
from scheduler.settings import Settings

NOW = datetime(2027, 1, 9, 9, 0, tzinfo=UTC)


class Collect:
    def __init__(self) -> None:
        self.events: list[ReminderDue] = []

    async def __call__(self, event: ReminderDue) -> None:
        self.events.append(event)


async def add(store: ReminderStore, title: str, due_in: timedelta) -> None:
    new = NewReminder(title=title, notes=None, due_at=NOW + due_in, timezone="Europe/London")
    await store.create("me", new, idempotency_key=None)


async def test_a_tick_fires_due_reminders_in_batches(store: ReminderStore) -> None:
    for i in range(5):
        await add(store, f"due {i}", timedelta(minutes=-i))
    await add(store, "future", timedelta(minutes=1))
    out = Collect()
    scheduler = Scheduler(store, publish=out, clock=lambda: NOW, batch_size=2)

    assert await scheduler.tick() == 5
    assert sorted(e.title for e in out.events) == [f"due {i}" for i in range(5)]
    assert await scheduler.tick() == 0
    assert [r.title for r in await store.list("me", ReminderStatus.SCHEDULED)] == ["future"]


async def test_two_schedulers_running_together_fire_each_reminder_once(
    store: ReminderStore,
) -> None:
    for i in range(30):
        await add(store, f"r{i}", timedelta(minutes=-1))
    out = Collect()
    a = Scheduler(store, publish=out, clock=lambda: NOW, batch_size=4)
    b = Scheduler(store, publish=out, clock=lambda: NOW, batch_size=4)
    await asyncio.gather(a.tick(), b.tick())
    assert len(out.events) == 30
    assert len({e.reminder_id for e in out.events}) == 30


async def test_run_keeps_ticking_and_survives_a_failing_tick(store: ReminderStore) -> None:
    await add(store, "due", timedelta(minutes=-1))
    calls = 0
    out = Collect()

    async def flaky(event: ReminderDue) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("publisher down")
        await out(event)

    scheduler = Scheduler(store, publish=flaky, clock=lambda: NOW, interval_seconds=0.01)
    stop = asyncio.Event()
    task = asyncio.create_task(scheduler.run(stop))
    for _ in range(100):
        if out.events:
            break
        await asyncio.sleep(0.01)
    stop.set()
    await task
    assert [e.title for e in out.events] == ["due"]


async def test_health_endpoints(engine: AsyncEngine) -> None:
    settings = Settings(database_url=database_url_for_tests())
    app = create_app(settings, engine=engine, start_loop=False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/healthz")).json() == {"status": "ok"}
        assert (await client.get("/readyz")).json() == {"status": "ready"}
