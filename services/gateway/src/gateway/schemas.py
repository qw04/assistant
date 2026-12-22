from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from assistant_reminders.lifecycle import HistoryAction, ReminderStatus
from assistant_reminders.store import HistoryRecord, Reminder
from assistant_reminders.timezones import TimeZoneName


def _in_future(value: datetime) -> datetime:
    if value <= datetime.now(UTC):
        raise ValueError("must be in the future")
    return value


class ReminderIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=4000)
    due_at: AwareDatetime
    timezone: TimeZoneName | None = Field(
        default=None, description="IANA name for showing the time; defaults to the owner's"
    )


class SnoozeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    until: Annotated[AwareDatetime, AfterValidator(_in_future)]


class ReminderOut(BaseModel):
    id: UUID
    title: str
    notes: str | None
    due_at: datetime
    timezone: str
    status: ReminderStatus
    fired_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, reminder: Reminder) -> ReminderOut:
        return cls(
            id=reminder.id,
            title=reminder.title,
            notes=reminder.notes,
            due_at=reminder.due_at,
            timezone=reminder.timezone,
            status=reminder.status,
            fired_at=reminder.fired_at,
            created_at=reminder.created_at,
        )


class HistoryRecordOut(BaseModel):
    action: HistoryAction
    occurred_at: datetime
    due_at: datetime = Field(
        description="The due time once the action was done; for a snooze, the new one"
    )

    @classmethod
    def of(cls, record: HistoryRecord) -> HistoryRecordOut:
        return cls(action=record.action, occurred_at=record.occurred_at, due_at=record.due_at)
