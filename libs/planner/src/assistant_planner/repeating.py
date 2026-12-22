"""Tasks that repeat, and which days they are for."""

from collections.abc import Iterator
from dataclasses import dataclass, fields
from datetime import UTC, date, datetime, time, timedelta
from enum import StrEnum
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from assistant_planner.lifecycle import Importance

# Tasks are added this many days ahead, today included, so that a day can be planned or
# skipped before it comes.
DAYS_AHEAD = 7


class TaskRepeat(StrEnum):
    DAILY = "daily"
    WEEKLY = "weekly"

    @property
    def step(self) -> timedelta:
        match self:  # no fallback, so mypy asks for a case when a repeat is added
            case TaskRepeat.DAILY:
                return timedelta(days=1)
            case TaskRepeat.WEEKLY:
                return timedelta(weeks=1)


@dataclass(frozen=True)
class NewRepeatingTask:
    """`id` is chosen by the caller, so adding the same one again is safe.

    `deadline_time` is read on the owner's clock, on the day each task is for.
    """

    id: UUID
    entry_id: UUID
    title: str
    repeats: TaskRepeat
    first_day: date
    duration_minutes: int | None
    deadline_time: time | None
    importance: Importance | None
    activity: str | None

    def days_from(self, today: date) -> Iterator[date]:
        """The days it has a task for, out of today and the days after that."""
        step = self.repeats.step
        # Rounded up, so it is never a day before today.
        steps_passed = max(0, -((self.first_day - today) // step))
        day = self.first_day + steps_passed * step
        while day < today + timedelta(days=DAYS_AHEAD):
            yield day
            day += step

    def task_id(self, day: date) -> UUID:
        """The same every time, so the task for a day is never added twice."""
        return uuid5(self.id, day.isoformat())

    def deadline(self, day: date, zone: ZoneInfo) -> datetime | None:
        """20:30 stays 20:30 when the clocks change."""
        if self.deadline_time is None:
            return None
        return datetime.combine(day, self.deadline_time, zone).astimezone(UTC)


@dataclass(frozen=True)
class RepeatingTask(NewRepeatingTask):
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    def matches(self, new: NewRepeatingTask) -> bool:
        """Whether adding `new` would be a repeat of adding this one."""
        return all(getattr(self, field.name) == getattr(new, field.name) for field in fields(new))
