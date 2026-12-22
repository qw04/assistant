from datetime import UTC, date, datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field

from assistant_journal.store import Entry
from assistant_planner.store import Block, DayPlan, PlanReason, Task
from assistant_reminders.lifecycle import HistoryAction, ReminderStatus
from assistant_reminders.store import HistoryRecord, Reminder
from assistant_reminders.timezones import TimeZoneName


def _in_future(value: datetime) -> datetime:
    if value <= datetime.now(UTC):
        raise ValueError("must be in the future")
    return value


def _storable(value: str) -> str:
    if "\x00" in value:
        raise ValueError("must not contain a NUL character")  # Postgres can't store one
    return value


Storable = Annotated[str, AfterValidator(_storable)]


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


class EntryIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    text: Storable = Field(min_length=1, max_length=20_000)


class EntryOut(BaseModel):
    id: UUID
    text: str
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, entry: Entry) -> EntryOut:
        return cls(
            id=entry.id,
            text=entry.text,
            created_at=entry.created_at,
            change_number=entry.change_number,
            deleted_at=entry.deleted_at,
        )


class TaskIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: UUID | None = Field(default=None, description="Send your own id to make retries safe")
    title: Storable = Field(min_length=1, max_length=200)
    duration_minutes: int = Field(ge=1, le=6000)
    entry_id: UUID | None = Field(
        default=None, description="The entry it comes from; left out, a one-line entry is made"
    )


class TaskOut(BaseModel):
    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int
    unplanned_minutes: int = Field(description="Time that didn't fit in the days planned so far")
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, task: Task) -> TaskOut:
        return cls(
            id=task.id,
            entry_id=task.entry_id,
            title=task.title,
            duration_minutes=task.duration_minutes,
            unplanned_minutes=task.unplanned_minutes,
            created_at=task.created_at,
            change_number=task.change_number,
            deleted_at=task.deleted_at,
        )


class BlockOut(BaseModel):
    id: UUID
    task_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def of(cls, block: Block) -> BlockOut:
        return cls(
            id=block.id,
            task_id=block.task_id,
            title=block.title,
            starts_at=block.starts_at,
            ends_at=block.ends_at,
            change_number=block.change_number,
            deleted_at=block.deleted_at,
        )


class DayPlanOut(BaseModel):
    day: date
    timezone: str = Field(description="The owner's time zone, which decides when the day starts")
    version: int = Field(description="Goes up by one each time the day is planned again")
    reason: PlanReason | None
    change_number: int | None
    blocks: list[BlockOut]

    @classmethod
    def of(cls, day: date, timezone: str, plan: DayPlan | None) -> DayPlanOut:
        return cls(
            day=day,
            timezone=timezone,
            version=plan.version if plan else 0,
            reason=plan.reason if plan else None,
            change_number=plan.change_number if plan else None,
            blocks=[BlockOut.of(block) for block in plan.blocks] if plan else [],
        )
