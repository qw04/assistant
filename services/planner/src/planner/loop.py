import asyncio
import contextlib
from collections.abc import Awaitable, Callable, Collection
from datetime import UTC, datetime
from typing import Protocol

import structlog

from assistant_planner.calendars import CalendarStore
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import BlockReminder, ReminderStore

log = structlog.get_logger()


def _utc_now() -> datetime:
    return datetime.now(UTC)


class ReminderSync:
    """Gives each block a reminder at its start, and cancels those of dropped blocks.

    Plans and reminders are not saved together (ADR 0005). Every step is safe to
    repeat, so a crash between them is repaired by the next tick, and any number
    of copies can run.
    """

    def __init__(
        self,
        planner: PlannerStore,
        reminders: ReminderStore,
        owner: str,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._planner = planner
        self._reminders = reminders
        self._owner = owner
        self._clock = clock
        self._synced_change = 0  # no change has this number, so a new start checks everything

    async def tick(self) -> None:
        """Bring reminders into line, unless no plan has changed since last time."""
        # Read before the blocks: a change made meanwhile is picked up next tick.
        change = await self._planner.last_change(self._owner)
        if change == self._synced_change:
            return
        now = self._clock()
        blocks = await self._planner.blocks_for_reminders(
            self._owner, now, after_change=self._synced_change
        )
        result = await self._reminders.match_blocks(
            self._owner,
            wanted=[
                BlockReminder(b.id, b.title, b.starts_at) for b in blocks if b.deleted_at is None
            ],
            dropped=[b.id for b in blocks if b.deleted_at is not None],
            now=now,
        )
        self._synced_change = change
        if result.created or result.cancelled:
            log.info("planner.reminders_synced", created=result.created, cancelled=result.cancelled)


class CalendarRefresh:
    """Reads imported calendars again after an hour, or a change of the owner's time zone.

    Whether a calendar is due is kept with it, so a restart doesn't read them all
    again, and any number of copies can run.
    """

    def __init__(
        self,
        calendars: CalendarStore,
        owner: str,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._calendars = calendars
        self._owner = owner
        self._clock = clock

    async def tick(self) -> None:
        """Read each calendar that is due. One that fails doesn't hold up the others."""
        for due in await self._calendars.due(self._owner, self._clock()):
            try:
                failure = await self._calendars.read_again(due, self._clock())
            except Exception as error:
                # Only its type: the message could hold the link, which is secret.
                log.error(
                    "planner.calendar_crashed", calendar_id=str(due.id), error=type(error).__name__
                )
            else:
                if failure is not None:
                    log.warning("planner.calendar_failed", calendar_id=str(due.id), reason=failure)


class RepeatingTasks:
    """Adds the coming week's tasks of each repeating one, and lapses those left behind.

    Every step is safe to repeat, so any number of copies can run.
    """

    def __init__(
        self,
        repeating: RepeatingTaskStore,
        owner: str,
        clock: Callable[[], datetime] = _utc_now,
    ) -> None:
        self._repeating = repeating
        self._owner = owner
        self._clock = clock

    async def tick(self) -> None:
        kept_up = await self._repeating.keep_up(self._owner, self._clock())
        if kept_up.added or kept_up.lapsed:
            log.info("planner.repeating_tasks_kept_up", added=kept_up.added, lapsed=kept_up.lapsed)


class Work(Protocol):
    """One kind of work for one owner, such as `ReminderSync`."""

    async def tick(self) -> None: ...


class EveryAccount:
    """Does one kind of work for every account, again and again.

    The accounts are looked up each time, so a new one needs no restart. Each has a task
    of its own: one that fails is logged and tried again, and one that takes long misses
    turns itself, but neither holds up the others.
    """

    def __init__(
        self,
        accounts: Callable[[], Awaitable[Collection[str]]],
        work_for: Callable[[str], Work],
        interval_seconds: float,
    ) -> None:
        self._accounts = accounts
        self._work_for = work_for
        self._interval = interval_seconds
        self._work: dict[str, Work] = {}
        self._busy: set[str] = set()

    async def run(self, stop: asyncio.Event) -> None:
        """Start a round every interval until `stop` is set, then let what has begun finish."""
        async with asyncio.TaskGroup() as tasks:
            while not stop.is_set():
                try:
                    await self._start_round(tasks)
                except Exception:
                    log.exception("planner.accounts_unreadable")
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), timeout=self._interval)

    async def _start_round(self, tasks: asyncio.TaskGroup) -> None:
        accounts = await self._accounts()
        # Work is kept between rounds because it remembers what it has already done.
        self._work = {id_: self._work.get(id_) or self._work_for(id_) for id_ in accounts}
        for account_id in self._work.keys() - self._busy:
            self._busy.add(account_id)
            tasks.create_task(self._do(account_id, self._work[account_id]))

    async def _do(self, account_id: str, work: Work) -> None:
        with structlog.contextvars.bound_contextvars(account_id=account_id):
            try:
                await work.tick()
            except Exception:
                log.exception("planner.tick_failed")
            finally:
                self._busy.discard(account_id)
