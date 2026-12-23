"""Tables in the `reminders` schema. Only this package reads or writes them."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    BigInteger,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from assistant_database.columns import text_enum
from assistant_reminders.lifecycle import HistoryAction, ReminderStatus

SCHEMA = "reminders"


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class ReminderRow(Base):
    __tablename__ = "reminders"
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_reminders_user_idempotency_key"),
        UniqueConstraint("user_id", "block_id", name="uq_reminders_user_block"),
        Index(
            "ix_reminders_scheduled_due_at",
            "due_at",
            postgresql_where=text("status = 'scheduled'"),
        ),
        Index("ix_reminders_user_due_at", "user_id", "due_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[ReminderStatus] = mapped_column(
        text_enum(ReminderStatus, "reminder_status"), default=ReminderStatus.SCHEDULED
    )
    schedule_version: Mapped[int] = mapped_column(Integer, default=0)
    fired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    idempotency_key: Mapped[str | None] = mapped_column(String(200))
    # The planner's block this reminder announces; none for a quick reminder. The
    # block is in the planner's schema, so this is not a foreign key (ADR 0002).
    block_id: Mapped[UUID | None]
    # The journal entry a quick reminder comes from, if any. No foreign key here either.
    entry_id: Mapped[UUID | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class HistoryRow(Base):
    """One thing that happened to a reminder. Rows are only ever added."""

    __tablename__ = "history"
    __table_args__ = (Index("ix_history_reminder_id", "reminder_id", "id"),)

    # Writers hold the reminder's row lock, so ids follow the order things happened to it.
    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    reminder_id: Mapped[UUID] = mapped_column(ForeignKey(ReminderRow.id))
    action: Mapped[HistoryAction] = mapped_column(text_enum(HistoryAction, "history_action"))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
