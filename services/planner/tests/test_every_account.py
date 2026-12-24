"""The planner service working for every account, as their owners would see it."""

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime, time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from assistant_accounts.google import GooglePerson
from assistant_accounts.store import AccountStore
from assistant_database.testing import database_url_for_tests
from assistant_planner.calendars import CalendarFile, CalendarStore, NewCalendar
from assistant_planner.checking import PlannedBlock
from assistant_planner.repeating import NewRepeatingTask, TaskRepeat
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.rules import Span
from assistant_planner.store import NewTask, PlannerStore
from assistant_reminders.store import ReminderStore
from planner.app import create_app
from planner.settings import Settings

LONDON = ZoneInfo("Europe/London")
EMPTY_CALENDAR = b"BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"

type LetPersonIn = Callable[[str], Awaitable[Owner]]


class Owner:
    """Someone whose data it is, with work waiting for the planner service."""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], account_id: str) -> None:
        self.id = account_id
        self._plans = PlannerStore(sessions)
        self._reminders = ReminderStore(sessions)
        self._repeating = RepeatingTaskStore(sessions)
        self._calendars = CalendarStore(sessions)

    async def leave_work(self) -> None:
        """A block to come, a daily task from yesterday and a calendar read two hours ago."""
        now = datetime.now(UTC)  # the service reads the real clock
        task = NewTask(id=uuid4(), entry_id=uuid4(), title=f"Of {self.id}", duration_minutes=60)
        await self._plans.add_task(self.id, task)
        day = now.astimezone(LONDON).date() + timedelta(days=2)
        start = datetime.combine(day, time(12), LONDON).astimezone(UTC)
        block = PlannedBlock(task.id, Span(start, start + timedelta(hours=1)))
        await self._plans.submit_day_plan(self.id, day, 0, [block], now)

        yesterday = now - timedelta(days=1)
        daily = NewRepeatingTask(
            id=uuid4(),
            entry_id=uuid4(),
            title="Practise scales",
            repeats=TaskRepeat.DAILY,
            first_day=yesterday.astimezone(LONDON).date(),
            duration_minutes=60,
            deadline_time=None,
            importance=None,
            activity=None,
        )
        await self._repeating.add(self.id, daily, yesterday)

        self._calendar_read_at = now - timedelta(hours=2)
        calendar = NewCalendar(uuid4(), "Work", CalendarFile(EMPTY_CALENDAR))
        await self._calendars.add(self.id, calendar, self._calendar_read_at)

    async def reminders(self) -> list[str]:
        return [reminder.title for reminder in await self._reminders.list(self.id)]

    async def has_reminder(self) -> bool:
        return await self.reminders() == [f"Of {self.id}"]

    async def has_repeating_tasks(self) -> bool:
        # The block's task, yesterday's occurrence, and today's with the six after it.
        # One more is right too, if midnight passes during the test. Two for a day never are.
        days = [task.occurs_on for task in await self._plans.list_tasks(self.id)]
        return len(days) == len(set(days)) >= 9

    async def has_fresh_calendar(self) -> bool:
        [calendar] = await self._calendars.list(self.id)
        return calendar.read_at > self._calendar_read_at

    async def has_everything(self) -> bool:
        return (
            await self.has_reminder()
            and await self.has_repeating_tasks()
            and await self.has_fresh_calendar()
        )


@pytest.fixture
def let_in(accounts: AccountStore, sessions: async_sessionmaker[AsyncSession]) -> LetPersonIn:
    async def let_in(name: str) -> Owner:
        email, now = f"{name}@example.com", datetime.now(UTC)
        await accounts.let_in(email, now)
        person = GooglePerson(subject=name, email=email, email_confirmed=True, name=name)
        return Owner(sessions, await accounts.account_of(person, now))

    return let_in


@asynccontextmanager
async def service(engine: AsyncEngine) -> AsyncIterator[None]:
    settings = Settings(database_url=database_url_for_tests(), poll_interval_seconds=0.02)
    app = create_app(settings, engine=engine)
    async with app.router.lifespan_context(app):
        yield


async def happens(check: Callable[[], Awaitable[bool]]) -> bool:
    for _ in range(500):
        if await check():
            return True
        await asyncio.sleep(0.01)
    return False


async def test_each_account_gets_its_own_work_done(
    engine: AsyncEngine, let_in: LetPersonIn
) -> None:
    owners = [await let_in("ada"), await let_in("grace")]
    for owner in owners:
        await owner.leave_work()
    async with service(engine):
        for owner in owners:
            assert await happens(owner.has_everything)


async def test_work_goes_on_for_the_owner_of_the_api_token_before_anyone_is_let_in(
    engine: AsyncEngine, sessions: async_sessionmaker[AsyncSession]
) -> None:
    owner = Owner(sessions, "me")
    await owner.leave_work()
    async with service(engine):
        assert await happens(owner.has_everything)


async def test_someone_let_in_while_the_service_runs_is_picked_up(
    engine: AsyncEngine, let_in: LetPersonIn
) -> None:
    ada = await let_in("ada")
    await ada.leave_work()
    async with service(engine):
        assert await happens(ada.has_reminder)
        grace = await let_in("grace")
        await grace.leave_work()
        assert await happens(grace.has_reminder)


@pytest.mark.parametrize("trouble", ["fails", "never ends"])
async def test_trouble_with_one_account_does_not_hold_up_another(
    engine: AsyncEngine,
    let_in: LetPersonIn,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
    trouble: str,
) -> None:
    ada, grace = await let_in("ada"), await let_in("grace")
    released, in_trouble = asyncio.Event(), set[str]()

    def trouble_for_ada(store: type, method: str) -> None:
        real = getattr(store, method)

        async def troubled(self: object, user_id: str, *rest: object) -> object:
            if user_id == ada.id and not released.is_set():
                in_trouble.add(method)
                if trouble == "fails":
                    raise ConnectionError
                await released.wait()
            return await real(self, user_id, *rest)

        monkeypatch.setattr(store, method, troubled)

    trouble_for_ada(PlannerStore, "last_change")
    trouble_for_ada(CalendarStore, "due")
    trouble_for_ada(RepeatingTaskStore, "keep_up")
    await ada.leave_work()
    await grace.leave_work()
    async with service(engine):
        assert await happens(grace.has_everything)
        assert in_trouble == {"last_change", "due", "keep_up"}
        assert await ada.reminders() == []
        # Later rounds go on too, not only the one in which the trouble began.
        later = await let_in("later")
        await later.leave_work()
        assert await happens(later.has_reminder)
        released.set()
        assert await happens(ada.has_reminder)
    failures = [line for line in capfd.readouterr().out.splitlines() if "tick_failed" in line]
    assert bool(failures) is (trouble == "fails")
    assert all(f'"account_id": "{ada.id}"' in line for line in failures)


async def test_not_being_able_to_read_the_accounts_is_tried_again(
    engine: AsyncEngine, let_in: LetPersonIn, monkeypatch: pytest.MonkeyPatch
) -> None:
    ada = await let_in("ada")
    await ada.leave_work()
    real, failed = AccountStore.ids, asyncio.Event()

    async def flaky(self: AccountStore) -> Sequence[str]:
        if not failed.is_set():
            failed.set()
            raise ConnectionError
        return await real(self)

    monkeypatch.setattr(AccountStore, "ids", flaky)
    async with service(engine):
        assert await happens(ada.has_reminder)
    assert failed.is_set()


async def test_copies_of_the_service_running_together_make_no_duplicates(
    engine: AsyncEngine, let_in: LetPersonIn
) -> None:
    owners = [await let_in("ada"), await let_in("grace")]
    for owner in owners:
        await owner.leave_work()
    async with service(engine), service(engine), service(engine):
        for owner in owners:
            assert await happens(owner.has_everything)
    for owner in owners:  # and still, once every copy has finished what it began
        assert await owner.has_everything()
