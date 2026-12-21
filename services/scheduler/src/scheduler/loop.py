import asyncio
import contextlib
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

import structlog

from assistant_reminders.store import Publish, ReminderStore

log = structlog.get_logger()


def _utc_now() -> datetime:
    return datetime.now(UTC)


class Scheduler:
    """Fires due reminders. Any number of copies can run: each row is claimed once."""

    def __init__(
        self,
        store: ReminderStore,
        publish: Publish,
        clock: Callable[[], datetime] = _utc_now,
        batch_size: int = 100,
        interval_seconds: float = 5.0,
    ) -> None:
        self._store = store
        self._publish = publish
        self._clock = clock
        self._batch_size = batch_size
        self._interval = interval_seconds

    async def tick(self) -> int:
        """Fire everything due now, a batch per transaction. Returns how many fired."""
        trace_id = uuid.uuid4().hex
        total = 0
        while True:
            fired = await self._store.fire_due(
                now=self._clock(), limit=self._batch_size, publish=self._publish, trace_id=trace_id
            )
            total += fired
            if fired < self._batch_size:
                break
        if total:
            log.info("scheduler.fired", count=total, trace_id=trace_id)
        return total

    async def run(self, stop: asyncio.Event) -> None:
        """Tick every interval until `stop` is set. A failed tick is logged and retried."""
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:
                log.exception("scheduler.tick_failed")
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=self._interval)
