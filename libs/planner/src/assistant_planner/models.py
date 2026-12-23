"""Tables in the `planner` schema. Only this package reads or writes them."""

from datetime import date, datetime, time
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Text,
    Time,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from assistant_database.changes import ChangeCounter, Tracked
from assistant_database.columns import text_enum
from assistant_planner.check_ins import Outcome
from assistant_planner.commitments import CalendarSource, Repeat
from assistant_planner.lifecycle import Importance, TaskStatus
from assistant_planner.repeating import TaskRepeat


class Base(DeclarativeBase):
    metadata = MetaData(schema="planner")


class ChangeCounterRow(ChangeCounter, Base):
    pass


class RepeatingTaskRow(Tracked, Base):
    __tablename__ = "repeating_tasks"
    __table_args__ = (
        CheckConstraint("duration_minutes > 0", name="ck_repeating_tasks_duration_positive"),
        Index("ix_repeating_tasks_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    # Shared by every task it adds.
    entry_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(String(200))
    activity: Mapped[str | None] = mapped_column(String(100))
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    importance: Mapped[Importance | None] = mapped_column(
        text_enum(Importance, "repeating_task_importance")
    )
    repeats: Mapped[TaskRepeat] = mapped_column(text_enum(TaskRepeat, "repeating_task_repeats"))
    first_day: Mapped[date] = mapped_column(Date)
    deadline_time: Mapped[time | None] = mapped_column(Time)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SettingsRow(Base):
    """What an owner has set. There is no row until they first change something."""

    __tablename__ = "settings"
    __table_args__ = (
        CheckConstraint("break_minutes >= 0", name="ck_settings_break_not_negative"),
        CheckConstraint(
            "min_block_minutes > 0 AND min_block_minutes <= max_block_minutes",
            name="ck_settings_block_lengths",
        ),
    )

    user_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    timezone: Mapped[str] = mapped_column(String(64))
    # Every weekday's name, with its start and end on the owner's clock, or null for none.
    planning_hours: Mapped[dict[str, dict[str, str] | None]] = mapped_column(JSONB)
    break_minutes: Mapped[int] = mapped_column(Integer)
    min_block_minutes: Mapped[int] = mapped_column(Integer)
    max_block_minutes: Mapped[int] = mapped_column(Integer)
    change_number: Mapped[int] = mapped_column(BigInteger)


class TaskRow(Tracked, Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(
            "num_nonnulls(repeating_task_id, occurs_on, next_on) = 0"
            " OR (num_nonnulls(repeating_task_id, occurs_on) = 2"
            " AND (next_on IS NULL OR next_on > occurs_on))",
            name="ck_tasks_repeating",
        ),
        UniqueConstraint("repeating_task_id", "occurs_on", name="uq_tasks_repeating_task_day"),
        CheckConstraint("duration_minutes > 0", name="ck_tasks_duration_positive"),
        Index("ix_tasks_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    # An entry in the journal's schema, so not a foreign key (ADR 0002).
    entry_id: Mapped[UUID]
    title: Mapped[str] = mapped_column(String(200))
    activity: Mapped[str | None] = mapped_column(String(100))
    # Unknown until the owner says; once given it can change but not go back to unknown.
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    importance: Mapped[Importance | None] = mapped_column(text_enum(Importance, "task_importance"))
    status: Mapped[TaskStatus] = mapped_column(
        text_enum(TaskStatus, "task_status"), default=TaskStatus.OPEN
    )
    # Only for a task that a repeating one added: the day it is for, and the day of the one
    # after it, when it lapses if it still needs time. Stopping the repeating task clears that.
    repeating_task_id: Mapped[UUID | None] = mapped_column(ForeignKey(RepeatingTaskRow.id))
    occurs_on: Mapped[date | None] = mapped_column(Date)
    next_on: Mapped[date | None] = mapped_column(Date)
    # Set by the first edit: a retried create can then no longer be compared with the row.
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BlockRow(Tracked, Base):
    """A block never changes its time: a moved block is a new block (ADR 0005)."""

    __tablename__ = "blocks"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_blocks_ends_after_start"),
        Index("ix_blocks_task", "task_id"),
        Index("ix_blocks_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(String(64))
    task_id: Mapped[UUID] = mapped_column(ForeignKey(TaskRow.id))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    pinned: Mapped[bool] = mapped_column(default=False)


class CheckInRow(Base):
    """One answer about a block. Rows are only ever added; the latest one counts."""

    __tablename__ = "check_ins"
    __table_args__ = (
        CheckConstraint("actual_minutes > 0", name="ck_check_ins_minutes_positive"),
        CheckConstraint(
            "(outcome = 'didnt_start') = (actual_minutes IS NULL)",
            name="ck_check_ins_minutes_if_started",
        ),
        Index("ix_check_ins_block_id", "block_id", "id"),
    )

    # Writers hold the owner's lock, so ids follow the order the answers were given.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    block_id: Mapped[UUID] = mapped_column(ForeignKey(BlockRow.id))
    outcome: Mapped[Outcome] = mapped_column(text_enum(Outcome, "check_in_outcome"))
    actual_minutes: Mapped[int | None] = mapped_column(Integer)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    change_number: Mapped[int] = mapped_column(BigInteger)


class DayPlanRow(Base):
    """One version of one day. Versions are only ever added; the highest is current."""

    __tablename__ = "day_plans"
    __table_args__ = (
        UniqueConstraint("user_id", "day", "version", name="uq_day_plans_user_day_version"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(String(64))
    day: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(String(64))
    change_number: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DayPlanBlockRow(Base):
    """Which blocks a version holds. A block that stays put is shared by several versions."""

    __tablename__ = "day_plan_blocks"

    day_plan_id: Mapped[UUID] = mapped_column(ForeignKey(DayPlanRow.id), primary_key=True)
    block_id: Mapped[UUID] = mapped_column(ForeignKey(BlockRow.id), primary_key=True)


class CommitmentRow(Tracked, Base):
    """`starts_at` and `ends_at` are the first time it happens; repeats are worked out."""

    __tablename__ = "commitments"
    __table_args__ = (
        CheckConstraint("ends_at > starts_at", name="ck_commitments_ends_after_start"),
        CheckConstraint(
            "repeats IS NOT NULL OR (last_day IS NULL AND skipped_days = '{}')",
            name="ck_commitments_days_if_repeats",
        ),
        Index("ix_commitments_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64))
    repeats: Mapped[Repeat | None] = mapped_column(text_enum(Repeat, "commitment_repeats"))
    # Days on the clock of `timezone`, like the weeks themselves.
    last_day: Mapped[date | None] = mapped_column(Date)
    skipped_days: Mapped[list[date]] = mapped_column(ARRAY(Date), server_default="{}")
    # Set by the first edit: a retried create can then no longer be compared with the row.
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CalendarRow(Tracked, Base):
    """An imported calendar. Its link works like a password: never log it or return it."""

    __tablename__ = "calendars"
    __table_args__ = (
        CheckConstraint(
            "(link IS NOT NULL) = (source = 'link' AND deleted_at IS NULL)"
            " AND (content IS NOT NULL) = (source = 'file' AND deleted_at IS NULL)",
            name="ck_calendars_one_source",
        ),
        Index("ix_calendars_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    name: Mapped[str] = mapped_column(String(200))
    source: Mapped[CalendarSource] = mapped_column(text_enum(CalendarSource, "calendar_source"))
    link: Mapped[str | None] = mapped_column(Text, deferred=True)
    content: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The owner's when it was last read or tried: if that has changed, it is due again.
    timezone: Mapped[str] = mapped_column(String(64))
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    read_until: Mapped[date] = mapped_column(Date)
    failure: Mapped[str | None] = mapped_column(Text)
    unreadable: Mapped[list[dict[str, str]]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CalendarEventRow(Tracked, Base):
    """One date of an event in an imported calendar.

    It has either times or, if it lasts all day, days: those are the same dates in
    every time zone. An event can start and end at the same moment.
    """

    __tablename__ = "calendar_events"
    __table_args__ = (
        CheckConstraint(
            "(num_nonnulls(starts_at, ends_at) = 2 AND num_nonnulls(first_day, last_day) = 0"
            " AND ends_at >= starts_at)"
            " OR (num_nonnulls(first_day, last_day) = 2 AND num_nonnulls(starts_at, ends_at) = 0"
            " AND last_day >= first_day)",
            name="ck_calendar_events_times_or_days",
        ),
        Index("ix_calendar_events_calendar", "calendar_id"),
        Index("ix_calendar_events_user_change_number", "user_id", "change_number"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    user_id: Mapped[str] = mapped_column(String(64))
    calendar_id: Mapped[UUID] = mapped_column(ForeignKey(CalendarRow.id))
    uid: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(String(200))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_day: Mapped[date | None] = mapped_column(Date)
    last_day: Mapped[date | None] = mapped_column(Date)
