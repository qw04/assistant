"""Keeping commitments, and finding the ones in a stretch of time."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner.commitments import (
    Commitment,
    NewCommitment,
    Occurrence,
    Repeat,
    occurrences,
)
from assistant_planner.models import ChangeCounterRow, CommitmentRow
from assistant_planner.rules import Span


class CommitmentIdConflictError(Exception):
    """The id already belongs to a different commitment."""


class CommitmentStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewCommitment) -> tuple[Commitment, bool]:
        """Add a commitment. Returns it and whether it is new.

        Plans already made stay as they are, even if it clashes with one.
        """
        async with self._sessions.begin() as session:
            # Also takes the owner's lock, so no plan is being checked meanwhile.
            change = await next_change(session, ChangeCounterRow, user_id)
            added = await session.scalar(
                insert(CommitmentRow)
                .values(
                    id=new.id,
                    user_id=user_id,
                    title=new.title,
                    starts_at=new.span.start,
                    ends_at=new.span.end,
                    timezone=new.timezone,
                    repeats=new.repeats,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(CommitmentRow.id)
            )
            row = await _find(session, user_id, new.id)
            if row is None or not (commitment := _commitment(row)).matches(new):
                raise CommitmentIdConflictError(new.id)
            return commitment, added is not None

    async def get(self, user_id: str, commitment_id: UUID) -> Commitment | None:
        """The commitment, even if it was removed: then `deleted_at` is set."""
        async with self._sessions() as session:
            row = await _find(session, user_id, commitment_id)
            return None if row is None else _commitment(row)

    async def list(self, user_id: str) -> Sequence[Commitment]:
        """Every commitment that wasn't removed, by when it first happens."""
        async with self._sessions() as session:
            rows = await session.scalars(
                select(CommitmentRow)
                .where(CommitmentRow.user_id == user_id, CommitmentRow.deleted_at.is_(None))
                .order_by(CommitmentRow.starts_at, CommitmentRow.id)
            )
            return [_commitment(row) for row in rows]

    async def remove(self, user_id: str, commitment_id: UUID, now: datetime) -> bool:
        """Mark a commitment as removed. False if there is none; repeating changes nothing."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _find(session, user_id, commitment_id)
            if row is not None and row.deleted_at is None:
                row.deleted_at = now
                row.change_number = change
            return row is not None

    async def during(self, user_id: str, within: Span) -> Sequence[Occurrence]:
        """Each time a commitment happens in `within`, in order."""
        async with self._sessions() as session:
            return await commitments_during(session, user_id, within)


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
    return sorted(found, key=lambda o: (o.span.start, o.span.end, o.commitment_id))


async def _find(session: AsyncSession, user_id: str, commitment_id: UUID) -> CommitmentRow | None:
    return await session.scalar(
        select(CommitmentRow).where(
            CommitmentRow.id == commitment_id, CommitmentRow.user_id == user_id
        )
    )


def _commitment(row: CommitmentRow) -> Commitment:
    return Commitment(
        id=row.id,
        title=row.title,
        span=Span(row.starts_at, row.ends_at),
        timezone=row.timezone,
        repeats=None if row.repeats is None else Repeat(row.repeats),
        created_at=row.created_at,
        change_number=row.change_number,
        deleted_at=row.deleted_at,
    )
