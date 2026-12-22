import asyncio
import contextlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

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
        timezone: str,
        clock: Callable[[], datetime] = _utc_now,
        interval_seconds: float = 5.0,
    ) -> None:
        self._planner = planner
        self._reminders = reminders
        self._owner = owner
        self._timezone = timezone
        self._clock = clock
        self._interval = interval_seconds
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
                BlockReminder(b.id, b.title, b.starts_at, self._timezone)
                for b in blocks
                if b.deleted_at is None
            ],
            dropped=[b.id for b in blocks if b.deleted_at is not None],
            now=now,
        )
        self._synced_change = change
        if result.created or result.cancelled:
            log.info("planner.reminders_synced", created=result.created, cancelled=result.cancelled)

    async def run(self, stop: asyncio.Event) -> None:
        """Tick every interval until `stop` is set. A failed tick is logged and retried."""
        await _run_every(self._interval, self.tick, stop)


class CalendarRefresh:
    """Reads imported calendars again once an hour has passed since the last time.

    Whether a calendar is due is kept with it, so a restart doesn't read them all
    again, and any number of copies can run.
    """

    def __init__(
        self,
        calendars: CalendarStore,
        owner: str,
        timezone: str,
        clock: Callable[[], datetime] = _utc_now,
        interval_seconds: float = 60.0,
    ) -> None:
        self._calendars = calendars
        self._owner = owner
        self._zone = ZoneInfo(timezone)
        self._clock = clock
        self._interval = interval_seconds

    async def tick(self) -> None:
        """Read each calendar that is due. One that fails doesn't hold up the others."""
        for due in await self._calendars.due(self._owner, self._clock()):
            try:
                failure = await self._calendars.read_again(due, self._zone, self._clock())
            except Exception as error:
                # Only its type: the message could hold the link, which is secret.
                log.error(
                    "planner.calendar_crashed", calendar_id=str(due.id), error=type(error).__name__
                )
            else:
                if failure is not None:
                    log.warning("planner.calendar_failed", calendar_id=str(due.id), reason=failure)

    async def run(self, stop: asyncio.Event) -> None:
        """Tick every interval until `stop` is set. A failed tick is logged and retried."""
        await _run_every(self._interval, self.tick, stop)


class RepeatingTasks:
    """Adds the coming week's tasks of each repeating one, and lapses those left behind.

    Every step is safe to repeat, so any number of copies can run.
    """

    def __init__(
        self,
        repeating: RepeatingTaskStore,
        owner: str,
        timezone: str,
        clock: Callable[[], datetime] = _utc_now,
        interval_seconds: float = 60.0,
    ) -> None:
        self._repeating = repeating
        self._owner = owner
        self._zone = ZoneInfo(timezone)
        self._clock = clock
        self._interval = interval_seconds

    async def tick(self) -> None:
        kept_up = await self._repeating.keep_up(self._owner, self._zone, self._clock())
        if kept_up.added or kept_up.lapsed:
            log.info("planner.repeating_tasks_kept_up", added=kept_up.added, lapsed=kept_up.lapsed)

    async def run(self, stop: asyncio.Event) -> None:
        """Tick every interval until `stop` is set. A failed tick is logged and retried."""
        await _run_every(self._interval, self.tick, stop)


async def _run_every(
    seconds: float, tick: Callable[[], Awaitable[None]], stop: asyncio.Event
) -> None:
    while not stop.is_set():
        try:
            await tick()
        except Exception:
            log.exception("planner.tick_failed")
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(stop.wait(), timeout=seconds)
