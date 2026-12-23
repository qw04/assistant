"""Reading and changing reminders.

Every write goes through a lifecycle rule and adds a history record in the same
transaction. A repeated request that changes nothing adds no record.
"""

from collections.abc import Awaitable, Callable, Collection, Sequence, Set
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, Select, Uuid, any_, cast, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_events import ReminderDue
from assistant_reminders import lifecycle
from assistant_reminders.lifecycle import HistoryAction, ReminderStatus
from assistant_reminders.models import HistoryRow, ReminderRow

Publish = Callable[[ReminderDue], Awaitable[None]]


@dataclass(frozen=True)
class NewReminder:
    title: str
    notes: str | None
    due_at: datetime
    entry_id: UUID | None = None


@dataclass(frozen=True)
class BlockReminder:
    """The reminder a block in the day plan should have."""

    block_id: UUID
    title: str
    due_at: datetime


@dataclass(frozen=True)
class MatchResult:
    created: int
    cancelled: int


@dataclass(frozen=True)
class Reminder:
    id: UUID
    user_id: str
    title: str
    notes: str | None
    due_at: datetime
    status: ReminderStatus
    schedule_version: int
    fired_at: datetime | None
    created_at: datetime
    block_id: UUID | None
    entry_id: UUID | None

    @classmethod
    def from_row(cls, row: ReminderRow) -> Reminder:
        return cls(
            id=row.id,
            user_id=row.user_id,
            title=row.title,
            notes=row.notes,
            due_at=row.due_at,
            status=row.status,
            schedule_version=row.schedule_version,
            fired_at=row.fired_at,
            created_at=row.created_at,
            block_id=row.block_id,
            entry_id=row.entry_id,
        )

    def matches(self, new: NewReminder) -> bool:
        return (self.title, self.notes, self.due_at, self.entry_id) == (
            new.title,
            new.notes,
            new.due_at,
            new.entry_id,
        )


@dataclass(frozen=True)
class HistoryRecord:
    action: HistoryAction
    occurred_at: datetime
    due_at: datetime  # the due time once the action was done: for a snooze, the new one


class ReminderNotFoundError(Exception):
    pass


class SnoozeInPastError(ValueError):
    """A reminder can only be snoozed to a time after now."""


class IdempotencyConflictError(Exception):
    """The idempotency key was already used for a different reminder."""


class ReminderStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(
        self, user_id: str, new: NewReminder, idempotency_key: str | None
    ) -> tuple[Reminder, bool]:
        """Create a reminder. Returns it and whether it is new.

        Repeating a create with the same idempotency key returns the first
        reminder instead of making a second one.
        """
        async with self._sessions.begin() as session:
            stmt = (
                insert(ReminderRow)
                .values(
                    user_id=user_id,
                    title=new.title,
                    notes=new.notes,
                    due_at=new.due_at,
                    entry_id=new.entry_id,
                    idempotency_key=idempotency_key,
                )
                .on_conflict_do_nothing(constraint="uq_reminders_user_idempotency_key")
                .returning(ReminderRow)
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is not None:
                session.add(_history_row(row, HistoryAction.CREATED, row.created_at))
                return Reminder.from_row(row), True
            existing = Reminder.from_row(
                (await session.scalars(_with_key(user_id, idempotency_key))).one()
            )
            if not existing.matches(new):
                raise IdempotencyConflictError(idempotency_key)
            return existing, False

    async def make(self, user_id: str, reminder_id: UUID, new: NewReminder) -> Reminder:
        """Create a reminder with an id the caller worked out, unless it exists already.

        One that exists is left as it is, because the owner may have snoozed or
        finished it since.
        """
        async with self._sessions.begin() as session:
            row = await session.scalar(
                insert(ReminderRow)
                .values(
                    id=reminder_id,
                    user_id=user_id,
                    title=new.title,
                    notes=new.notes,
                    due_at=new.due_at,
                    entry_id=new.entry_id,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(ReminderRow)
            )
            if row is None:
                return Reminder.from_row(await session.get_one(ReminderRow, reminder_id))
            session.add(_history_row(row, HistoryAction.CREATED, row.created_at))
            return Reminder.from_row(row)

    async def created_with(self, user_id: str, idempotency_key: str) -> Reminder | None:
        """The reminder an earlier create with this key made, if there was one."""
        async with self._sessions() as session:
            row = await session.scalar(_with_key(user_id, idempotency_key))
            return None if row is None else Reminder.from_row(row)

    async def get(self, user_id: str, reminder_id: UUID) -> Reminder | None:
        async with self._sessions() as session:
            row = await session.get(ReminderRow, reminder_id)
            if row is None or row.user_id != user_id:
                return None
            return Reminder.from_row(row)

    async def list(self, user_id: str, status: ReminderStatus | None = None) -> Sequence[Reminder]:
        stmt = select(ReminderRow).where(ReminderRow.user_id == user_id)
        if status is not None:
            stmt = stmt.where(ReminderRow.status == status)
        stmt = stmt.order_by(ReminderRow.due_at, ReminderRow.id)
        async with self._sessions() as session:
            return [Reminder.from_row(r) for r in (await session.scalars(stmt)).all()]

    async def quick_reminders(
        self, user_id: str, start: datetime, end: datetime
    ) -> Sequence[Reminder]:
        """Reminders no block made, due from `start` up to `end`, except cancelled ones."""
        stmt = (
            select(ReminderRow)
            .where(
                ReminderRow.user_id == user_id,
                ReminderRow.block_id.is_(None),
                ReminderRow.status != ReminderStatus.CANCELLED,
                ReminderRow.due_at >= start,
                ReminderRow.due_at < end,
            )
            .order_by(ReminderRow.due_at, ReminderRow.id)
        )
        async with self._sessions() as session:
            return [Reminder.from_row(r) for r in (await session.scalars(stmt)).all()]

    async def entries_with_open_reminders(self, user_id: str) -> Set[UUID]:
        """The entries that a scheduled or fired quick reminder comes from."""
        return await self._entries_with(user_id, lifecycle.OPEN_STATUSES)

    async def entries_with_completed_reminders(self, user_id: str) -> Set[UUID]:
        return await self._entries_with(user_id, {ReminderStatus.COMPLETED})

    async def _entries_with(self, user_id: str, statuses: Collection[ReminderStatus]) -> Set[UUID]:
        stmt = select(ReminderRow.entry_id).where(
            ReminderRow.user_id == user_id,
            ReminderRow.entry_id.is_not(None),
            ReminderRow.status.in_(statuses),
        )
        async with self._sessions() as session:
            return {entry_id for entry_id in await session.scalars(stmt) if entry_id is not None}

    async def match_blocks(
        self,
        user_id: str,
        wanted: Sequence[BlockReminder],
        dropped: Collection[UUID],
        now: datetime,
    ) -> MatchResult:
        """Bring block reminders into line with the plan.

        Safe to repeat: a block that ever had a reminder keeps that one, even if
        the owner has snoozed, completed or cancelled it. An open one takes the
        block's new title. Open reminders of `dropped` blocks are cancelled.
        """
        async with self._sessions.begin() as session:
            created = 0
            for block in wanted:
                row = await session.scalar(
                    insert(ReminderRow)
                    .values(
                        user_id=user_id,
                        title=block.title,
                        due_at=block.due_at,
                        block_id=block.block_id,
                    )
                    .on_conflict_do_nothing(constraint="uq_reminders_user_block")
                    .returning(ReminderRow)
                )
                if row is not None:
                    session.add(_history_row(row, HistoryAction.CREATED, row.created_at))
                    created += 1
                    continue
                await session.execute(
                    update(ReminderRow)
                    .where(
                        ReminderRow.user_id == user_id,
                        ReminderRow.block_id == block.block_id,
                        ReminderRow.title != block.title,
                        ReminderRow.status.in_(lifecycle.OPEN_STATUSES),
                    )
                    .values(title=block.title)
                )
            stale = (
                await session.scalars(
                    select(ReminderRow)
                    .where(
                        ReminderRow.user_id == user_id,
                        ReminderRow.block_id == any_(cast([*dropped], ARRAY(Uuid))),
                        ReminderRow.status.in_(lifecycle.OPEN_STATUSES),
                    )
                    .order_by(ReminderRow.id)
                    .with_for_update()
                )
            ).all()
            for row in stale:
                row.status = lifecycle.cancel(row.status)
                session.add(_history_row(row, HistoryAction.CANCELLED, now))
            return MatchResult(created=created, cancelled=len(stale))

    async def history(self, user_id: str, reminder_id: UUID) -> Sequence[HistoryRecord]:
        """Everything that happened to a reminder, oldest first."""
        if await self.get(user_id, reminder_id) is None:
            raise ReminderNotFoundError(reminder_id)
        stmt = (
            select(HistoryRow).where(HistoryRow.reminder_id == reminder_id).order_by(HistoryRow.id)
        )
        async with self._sessions() as session:
            return [
                HistoryRecord(action=r.action, occurred_at=r.occurred_at, due_at=r.due_at)
                for r in (await session.scalars(stmt)).all()
            ]

    async def complete(self, user_id: str, reminder_id: UUID, now: datetime) -> Reminder:
        return await self._change(
            user_id,
            reminder_id,
            HistoryAction.COMPLETED,
            now,
            lambda row: _set_status(row, lifecycle.complete),
        )

    async def cancel(self, user_id: str, reminder_id: UUID, now: datetime) -> Reminder:
        return await self._change(
            user_id,
            reminder_id,
            HistoryAction.CANCELLED,
            now,
            lambda row: _set_status(row, lifecycle.cancel),
        )

    async def snooze(
        self, user_id: str, reminder_id: UUID, until: datetime, now: datetime
    ) -> Reminder:
        """Move an open reminder to `until`. Repeating the same snooze changes nothing."""
        if until <= now:
            raise SnoozeInPastError(until)

        def apply(row: ReminderRow) -> bool:
            if row.status is ReminderStatus.SCHEDULED and row.due_at == until:
                return False
            row.status = lifecycle.snooze(row.status)
            row.due_at = until
            row.fired_at = None
            row.schedule_version += 1
            return True

        return await self._change(user_id, reminder_id, HistoryAction.SNOOZED, now, apply)

    async def fire_due(self, now: datetime, limit: int, publish: Publish, trace_id: str) -> int:
        """Fire up to `limit` reminders that are due at `now`. Returns how many fired.

        Rows are claimed with FOR UPDATE SKIP LOCKED, so concurrent schedulers
        never claim the same reminder. Events are published before the commit:
        if the commit then fails, the reminder fires again with the same
        event_id, which consumers use to drop the duplicate.
        """
        async with self._sessions.begin() as session:
            rows = (
                await session.scalars(
                    select(ReminderRow)
                    .where(
                        ReminderRow.status == ReminderStatus.SCHEDULED, ReminderRow.due_at <= now
                    )
                    .order_by(ReminderRow.due_at)
                    .limit(limit)
                    .with_for_update(skip_locked=True)
                )
            ).all()
            for row in rows:
                row.status = lifecycle.fire(row.status)
                row.fired_at = now
                session.add(_history_row(row, HistoryAction.FIRED, now))
                await publish(
                    ReminderDue(
                        event_id=ReminderDue.id_for(row.id, row.schedule_version),
                        occurred_at=now,
                        trace_id=trace_id,
                        reminder_id=row.id,
                        user_id=row.user_id,
                        title=row.title,
                        due_at=row.due_at,
                    )
                )
            return len(rows)

    async def _change(
        self,
        user_id: str,
        reminder_id: UUID,
        action: HistoryAction,
        now: datetime,
        apply: Callable[[ReminderRow], bool],
    ) -> Reminder:
        """Run `apply` on the locked row, and record `action` if it says it changed it."""
        async with self._sessions.begin() as session:
            row = (
                await session.execute(
                    select(ReminderRow)
                    .where(ReminderRow.id == reminder_id, ReminderRow.user_id == user_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is None:
                raise ReminderNotFoundError(reminder_id)
            if apply(row):
                session.add(_history_row(row, action, now))
            await session.flush()
            await session.refresh(row)
            return Reminder.from_row(row)


def _with_key(user_id: str, idempotency_key: str | None) -> Select[ReminderRow]:
    return select(ReminderRow).where(
        ReminderRow.user_id == user_id, ReminderRow.idempotency_key == idempotency_key
    )


def _set_status(row: ReminderRow, rule: Callable[[ReminderStatus], ReminderStatus]) -> bool:
    before = row.status
    row.status = rule(before)
    return row.status is not before


def _history_row(row: ReminderRow, action: HistoryAction, occurred_at: datetime) -> HistoryRow:
    return HistoryRow(reminder_id=row.id, action=action, occurred_at=occurred_at, due_at=row.due_at)
