from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from assistant_reminders.lifecycle import ReminderStatus
from assistant_reminders.store import Reminder


def _known_timezone(name: str) -> str:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"unknown time zone {name!r}") from exc
    return name


def _in_future(value: datetime) -> datetime:
    if value <= datetime.now(UTC):
        raise ValueError("must be in the future")
    return value


TimeZoneName = Annotated[str, AfterValidator(_known_timezone)]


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
