from typing import Literal
from uuid import UUID, uuid5

from pydantic import AwareDatetime, Field

from assistant_events.base import Event

# Fixed namespace so firing the same schedule of a reminder always gives the same event id.
_REMINDER_DUE_NAMESPACE = UUID("6f1f6c1e-9a52-4f61-9b0b-5d1d1f0e7a21")


class ReminderDueV1(Event):
    """What `ReminderDue` was while each reminder had a time zone. No longer published."""

    type: Literal["reminder.due"] = "reminder.due"
    version: Literal[1] = 1
    reminder_id: UUID
    user_id: str = Field(min_length=1)
    title: str
    due_at: AwareDatetime
    timezone: str


class ReminderDue(Event):
    """A reminder reached its due time and was claimed by the scheduler.

    `due_at` is an instant. It is shown in the time zone the owner has set.
    """

    type: Literal["reminder.due"] = "reminder.due"
    version: Literal[2] = 2
    reminder_id: UUID
    user_id: str = Field(min_length=1)
    title: str
    due_at: AwareDatetime

    @staticmethod
    def id_for(reminder_id: UUID, schedule_version: int) -> UUID:
        """One id per (reminder, schedule version): each snooze starts a new version."""
        return uuid5(_REMINDER_DUE_NAMESPACE, f"{reminder_id}:{schedule_version}")
