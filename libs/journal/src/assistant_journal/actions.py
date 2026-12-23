"""Possible actions found in entries, which wait for the owner's answer.

The gateway makes the task or reminder of a confirmed one, because those belong to
other libraries (ADR 0001, 0002).
"""

from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid5

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal import lifecycle
from assistant_journal.lifecycle import ActionStatus
from assistant_journal.models import (
    ActionKind,
    ActionRow,
    ChangeCounterRow,
    EntryRow,
    Importance,
)
from assistant_journal.store import editable_row

# Fixed namespace so retrying a confirmation finds what was made the first time.
_MADE_NAMESPACE = UUID("5d0a4c1e-8a3e-4f0b-9f57-2f6f0c1b7d42")


@dataclass(frozen=True)
class TaskDetails:
    title: str
    duration_minutes: int | None = None
    deadline: datetime | None = None
    importance: Importance | None = None
    activity: str | None = None


@dataclass(frozen=True)
class ReminderDetails:
    """For a quick reminder, at an exact time."""

    title: str
    due_at: datetime
    notes: str | None = None


type ActionDetails = TaskDetails | ReminderDetails


@dataclass(frozen=True)
class NewAction:
    """`id` is chosen by the caller, so adding the same action again is safe."""

    id: UUID
    entry_id: UUID
    sentence: str
    details: ActionDetails


@dataclass(frozen=True)
class Action:
    """`details` are the suggested ones until it is confirmed, and then the confirmed ones."""

    id: UUID
    entry_id: UUID
    sentence: str
    details: ActionDetails
    status: ActionStatus
    added_without_asking: bool
    created_at: datetime
    change_number: int

    @classmethod
    def from_row(cls, row: ActionRow) -> Action:
        return cls(
            id=row.id,
            entry_id=row.entry_id,
            sentence=row.sentence,
            details=details_of(row),
            status=row.status,
            added_without_asking=row.added_without_asking,
            created_at=row.created_at,
            change_number=row.change_number,
        )

    @property
    def made_id(self) -> UUID:
        """The id its task or reminder has, or will have once it is made."""
        return uuid5(_MADE_NAMESPACE, str(self.id))

    def matches(self, new: NewAction) -> bool:
        """Whether adding `new` would be a repeat of adding this action.

        Its details can only tell until it is answered.
        """
        return (self.entry_id, self.sentence) == (new.entry_id, new.sentence) and (
            self.status is not ActionStatus.WAITING or self.details == new.details
        )


class ActionIdConflictError(Exception):
    """The id already belongs to a different action."""


class ActionNotFoundError(Exception):
    pass


class SentenceNotInEntryError(Exception):
    pass


class ConfirmedDifferentlyError(Exception):
    """It was already confirmed with other details."""


class ActionStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewAction, now: datetime) -> tuple[Action, bool]:
        """Add a possible action, for the owner to answer. Returns it and whether it is new."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            existing = await session.get(ActionRow, new.id)
            if existing is not None:
                action = Action.from_row(existing)
                if existing.user_id != user_id or not action.matches(new):
                    raise ActionIdConflictError(new.id)
                return action, False
            entry = await editable_row(session, user_id, new.entry_id)
            if new.sentence not in entry.text:
                raise SentenceNotInEntryError
            row = ActionRow(
                id=new.id,
                user_id=user_id,
                entry_id=new.entry_id,
                sentence=new.sentence,
                status=ActionStatus.WAITING,
                created_at=now,
                from_reading=False,
                added_without_asking=False,
                change_number=change,
                **detail_columns(new.details),
            )
            session.add(row)
            return Action.from_row(row), True

    async def get(self, user_id: str, action_id: UUID) -> Action:
        async with self._sessions() as session:
            return Action.from_row(await _row(session, user_id, action_id))

    async def unfinished(self, user_id: str) -> Sequence[Action]:
        """Actions the owner still has to answer, oldest first.

        Those of a deleted entry are left out. One whose confirmation or undo was cut
        short is there too, whatever happened to its entry, because it must be repeated.
        """
        stmt = (
            select(ActionRow)
            .join(EntryRow, EntryRow.id == ActionRow.entry_id)
            .where(
                ActionRow.user_id == user_id,
                ActionRow.status.in_(lifecycle.UNFINISHED_STATUSES),
                or_(
                    EntryRow.deleted_at.is_(None),
                    ActionRow.status.in_(lifecycle.CUT_SHORT_STATUSES),
                ),
            )
            .order_by(ActionRow.created_at, ActionRow.id)
        )
        async with self._sessions() as session:
            return [Action.from_row(row) for row in await session.scalars(stmt)]

    async def confirm(
        self, user_id: str, action_id: UUID, details: ActionDetails | None = None
    ) -> Action:
        """Save that the owner wants it, with `details` if they changed any.

        Without `details` it confirms what is saved, so it can finish one that was cut short.
        With them, it is refused if other details were confirmed before.
        If it comes back as `confirming`, make its task or reminder and then call `finish`.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, action_id)
            before = row.status
            row.status = lifecycle.confirm(before)
            if before is ActionStatus.WAITING:
                await editable_row(session, user_id, row.entry_id)
                for name, value in detail_columns(details or details_of(row)).items():
                    setattr(row, name, value)
                row.change_number = change
            elif details is not None and details != details_of(row):
                raise ConfirmedDifferentlyError
            return Action.from_row(row)

    async def finish(self, user_id: str, action_id: UUID) -> Action:
        """Note that the task or reminder of a confirmed action exists."""
        return await self._step(user_id, action_id, lifecycle.finish)

    async def dismiss(self, user_id: str, action_id: UUID) -> Action:
        return await self._step(user_id, action_id, lifecycle.dismiss)

    async def undo(self, user_id: str, action_id: UUID) -> Action:
        """Save that the owner doesn't want what a confirmed action made.

        If it comes back as `undoing`, remove its task or reminder and then call
        `finish_undo`.
        """
        return await self._step(user_id, action_id, lifecycle.undo)

    async def finish_undo(self, user_id: str, action_id: UUID) -> Action:
        """Note that the task or reminder is gone. The action then counts as dismissed."""
        return await self._step(user_id, action_id, lifecycle.finish_undo)

    async def _step(self, user_id: str, action_id: UUID, rule: lifecycle.Step) -> Action:
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, action_id)
            before = row.status
            row.status = rule(before)
            if row.status is not before:
                row.change_number = change
            return Action.from_row(row)


async def _row(session: AsyncSession, user_id: str, action_id: UUID) -> ActionRow:
    row = await session.get(ActionRow, action_id)
    if row is None or row.user_id != user_id:
        raise ActionNotFoundError(action_id)
    return row


def details_of(row: ActionRow) -> ActionDetails:
    if row.due_at is not None:  # only a reminder has one, and it always does
        return ReminderDetails(title=row.title, due_at=row.due_at, notes=row.notes)
    return TaskDetails(
        title=row.title,
        duration_minutes=row.duration_minutes,
        deadline=row.deadline,
        importance=row.importance,
        activity=row.activity,
    )


def detail_columns(details: ActionDetails) -> dict[str, Any]:
    """Every column that holds details, so that none is left from the other kind."""
    empty = dict.fromkeys(
        ("duration_minutes", "deadline", "importance", "activity", "due_at", "notes")
    )
    kind = ActionKind.TASK if isinstance(details, TaskDetails) else ActionKind.REMINDER
    return empty | asdict(details) | {"kind": kind}
