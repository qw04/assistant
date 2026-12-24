"""Keeping commitments, and finding the ones in a stretch of time, imported ones included."""

from collections.abc import Callable, Sequence
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner.commitments import (
    AllDayEvent,
    Commitment,
    CommitmentEdit,
    NewCommitment,
    Occurrence,
    check_commitment,
    edited,
    not_skipping,
    occurrences,
    skipping,
)
from assistant_planner.models import CalendarEventRow, ChangeCounterRow, CommitmentRow
from assistant_planner.rules import Span
from assistant_planner.settings import current_settings

_ROWS_AT_ONCE = 1000


class CommitmentIdConflictError(Exception):
    """The id already belongs to a different commitment."""


class CommitmentNotFoundError(Exception):
    pass


class CommitmentDeletedError(Exception):
    pass


class ImportedCommitmentError(Exception):
    """It comes from an imported calendar, so it can only be changed there."""


class CommitmentStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewCommitment) -> tuple[Commitment, bool]:
        """Add a commitment. Returns it and whether it is new.

        Plans already made stay as they are, even if it clashes with one. Raises
        InvalidCommitmentError if it makes no sense.
        """
        async with self._sessions.begin() as session:
            # Also takes the owner's lock, so no plan is being checked meanwhile.
            change = await next_change(session, ChangeCounterRow, user_id)
            if (row := await _find(session, user_id, new.id)) is not None:
                if not (commitment := _commitment(row)).matches(new):
                    raise CommitmentIdConflictError(new.id)
                return commitment, False
            timezone = (await current_settings(session, user_id)).timezone
            check_commitment(new, timezone)
            added = await session.scalar(
                insert(CommitmentRow)
                .values(
                    id=new.id,
                    user_id=user_id,
                    title=new.title,
                    starts_at=new.span.start,
                    ends_at=new.span.end,
                    timezone=timezone,
                    repeats=new.repeats,
                    last_day=new.last_day,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(CommitmentRow)
            )
            if added is None:  # another owner has the id
                raise CommitmentIdConflictError(new.id)
            return _commitment(added), True

    async def get(self, user_id: str, commitment_id: UUID) -> Commitment | None:
        """The commitment, even if it was deleted."""
        async with self._sessions() as session:
            row = await _find(session, user_id, commitment_id)
            return None if row is None else _commitment(row)

    async def list(self, user_id: str) -> Sequence[Commitment]:
        """Every commitment that isn't deleted, by when it first happens."""
        async with self._sessions() as session:
            rows = await session.scalars(
                select(CommitmentRow)
                .where(CommitmentRow.user_id == user_id, CommitmentRow.deleted_at.is_(None))
                .order_by(CommitmentRow.starts_at, CommitmentRow.id)
            )
            return [_commitment(row) for row in rows]

    async def delete(self, user_id: str, commitment_id: UUID, now: datetime) -> Commitment | None:
        """Mark a commitment as deleted. None if there is none; repeating changes nothing."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _find(session, user_id, commitment_id)
            if row is None:
                return None
            if row.deleted_at is None:
                row.deleted_at = now
                row.change_number = change
            return _commitment(row)

    async def edit(
        self, user_id: str, commitment_id: UUID, edit: CommitmentEdit, now: datetime
    ) -> Commitment:
        """Change what `edit` holds, in every week. No block moves.

        Raises InvalidCommitmentError, and saves nothing, if the result makes no sense.
        """
        return await self._change(
            user_id, commitment_id, lambda before, timezone: edited(before, edit, timezone), now
        )

    async def skip(self, user_id: str, commitment_id: UUID, day: date) -> Commitment:
        """Leave out the week in which it starts on `day`. The others stay as they are.

        Raises InvalidCommitmentError if it doesn't happen then.
        """
        return await self._change(user_id, commitment_id, lambda before, _: skipping(before, day))

    async def undo_skip(self, user_id: str, commitment_id: UUID, day: date) -> Commitment:
        """Bring a skipped week back. If it isn't skipped, nothing changes."""
        return await self._change(
            user_id, commitment_id, lambda before, _: not_skipping(before, day)
        )

    async def _change(
        self,
        user_id: str,
        commitment_id: UUID,
        apply: Callable[[Commitment, str], Commitment],
        edited_at: datetime | None = None,
    ) -> Commitment:
        """Save what `apply` makes of the commitment, given the owner's time zone now."""
        async with self._sessions.begin() as session:
            # Also takes the owner's lock, so no plan is being checked meanwhile.
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _changeable(session, user_id, commitment_id)
            before = _commitment(row)
            after = apply(before, (await current_settings(session, user_id)).timezone)
            if after == before:
                return before
            row.title = after.title
            row.starts_at, row.ends_at = after.span.start, after.span.end
            row.repeats = after.repeats
            row.timezone = after.timezone
            row.last_day = after.last_day
            row.skipped_days = list(after.skipped_days)
            row.edited_at = edited_at or row.edited_at
            row.change_number = change
            return _commitment(row)

    async def during(self, user_id: str, within: Span) -> Sequence[Occurrence]:
        """Each time a commitment happens in `within`, in order."""
        async with self._sessions() as session:
            return await commitments_during(session, user_id, within)

    async def all_day_events(
        self, user_id: str, first_day: date, last_day: date
    ) -> Sequence[AllDayEvent]:
        """Imported events that last the whole of one of these days. They block no time."""
        async with self._sessions() as session:
            rows = await session.stream(
                select(
                    CalendarEventRow.id,
                    CalendarEventRow.calendar_id,
                    CalendarEventRow.title,
                    CalendarEventRow.first_day,
                    CalendarEventRow.last_day,
                )
                .where(
                    CalendarEventRow.user_id == user_id,
                    CalendarEventRow.deleted_at.is_(None),
                    CalendarEventRow.first_day <= last_day,
                    CalendarEventRow.last_day >= first_day,
                )
                .order_by(CalendarEventRow.first_day, CalendarEventRow.title, CalendarEventRow.id),
                execution_options={"yield_per": _ROWS_AT_ONCE},
            )
            return [
                AllDayEvent(id_, calendar_id, title, first, last)
                async for id_, calendar_id, title, first, last in rows
                if first is not None and last is not None
            ]


async def commitments_during(
    session: AsyncSession, user_id: str, within: Span
) -> Sequence[Occurrence]:
    """As `CommitmentStore.during`, inside a transaction the caller already has."""
    rows = await session.scalars(
        select(CommitmentRow).where(
            CommitmentRow.user_id == user_id,
            CommitmentRow.deleted_at.is_(None),
            CommitmentRow.starts_at < within.end,
            or_(CommitmentRow.repeats.is_not(None), CommitmentRow.ends_at > within.start),
        )
    )
    found = [happening for row in rows for happening in occurrences(_commitment(row), within)]
    found += await _imported_during(session, user_id, within)
    return sorted(found, key=lambda o: (o.span.start, o.span.end, o.commitment_id))


async def _imported_during(
    session: AsyncSession, user_id: str, within: Span
) -> Sequence[Occurrence]:
    # Only these columns, and some at a time: there can be thousands of rows, and others are
    # answered between the parts.
    rows = await session.stream(
        select(
            CalendarEventRow.id,
            CalendarEventRow.title,
            CalendarEventRow.starts_at,
            CalendarEventRow.ends_at,
            CalendarEventRow.calendar_id,
        ).where(
            CalendarEventRow.user_id == user_id,
            CalendarEventRow.deleted_at.is_(None),
            CalendarEventRow.starts_at < within.end,
            # One with no length at the very start is in `within` too.
            or_(
                CalendarEventRow.ends_at > within.start,
                CalendarEventRow.starts_at == within.start,
            ),
        ),
        execution_options={"yield_per": _ROWS_AT_ONCE},
    )
    return [
        Occurrence(id_, title, Span(starts_at, ends_at), calendar_id)
        async for id_, title, starts_at, ends_at, calendar_id in rows
        if starts_at is not None and ends_at is not None
    ]


async def _find(session: AsyncSession, user_id: str, commitment_id: UUID) -> CommitmentRow | None:
    return await session.scalar(
        select(CommitmentRow).where(
            CommitmentRow.id == commitment_id, CommitmentRow.user_id == user_id
        )
    )


async def _changeable(session: AsyncSession, user_id: str, commitment_id: UUID) -> CommitmentRow:
    row = await _find(session, user_id, commitment_id)
    if row is None:
        imported = select(CalendarEventRow.id).where(
            CalendarEventRow.id == commitment_id, CalendarEventRow.user_id == user_id
        )
        if await session.scalar(imported) is not None:
            raise ImportedCommitmentError(commitment_id)
        raise CommitmentNotFoundError(commitment_id)
    if row.deleted_at is not None:
        raise CommitmentDeletedError(commitment_id)
    return row


def _commitment(row: CommitmentRow) -> Commitment:
    return Commitment(
        id=row.id,
        title=row.title,
        span=Span(row.starts_at, row.ends_at),
        timezone=row.timezone,
        repeats=row.repeats,
        last_day=row.last_day,
        skipped_days=row.skipped_days,
        edited_at=row.edited_at,
        created_at=row.created_at,
        change_number=row.change_number,
        deleted_at=row.deleted_at,
    )
