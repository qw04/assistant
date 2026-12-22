import asyncio
import contextlib
from collections.abc import Callable
from datetime import UTC, datetime

import structlog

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
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:
                log.exception("planner.tick_failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=self._interval)
