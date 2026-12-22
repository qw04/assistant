"""Recording check-ins, and reading back what they say."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner.check_ins import Answer, CheckIn, RealTime
from assistant_planner.models import BlockRow, ChangeCounterRow, CheckInRow, TaskRow
from assistant_planner.rules import Span
from assistant_planner.store import (
    BlockNotFoundError,
    BlockNotPlannedError,
    check_in_from,
    latest_check_ins,
)


class BlockNotStartedError(Exception):
    pass


class CheckInStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def record(self, user_id: str, block_id: UUID, answer: Answer, now: datetime) -> CheckIn:
        """Record what happened to a block, or correct what was recorded before.

        Every different answer is kept, and the latest one counts. Repeating it
        changes nothing. No plan changes either, but its day may now be out of date.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            block = await _find_block(session, user_id, block_id)
            if block.deleted_at is not None:
                raise BlockNotPlannedError(block_id)
            if block.starts_at >= now:  # a plan made at this very moment could still drop it
                raise BlockNotStartedError(block_id)
            latest = latest_check_ins()
            current = await session.scalar(select(latest).where(latest.block_id == block_id))
            if current is not None and answer == Answer(current.outcome, current.actual_minutes):
                return check_in_from(current)
            row = CheckInRow(
                block_id=block_id,
                outcome=answer.outcome,
                actual_minutes=answer.actual_minutes,
                recorded_at=now,
                change_number=change,
            )
            session.add(row)
            block.change_number = change
            return check_in_from(row)

    async def history(self, user_id: str, block_id: UUID) -> Sequence[CheckIn]:
        """Every answer given for a block, oldest first. The last one counts."""
        async with self._sessions() as session:
            await _find_block(session, user_id, block_id)
            rows = await session.scalars(
                select(CheckInRow).where(CheckInRow.block_id == block_id).order_by(CheckInRow.id)
            )
            return [check_in_from(row) for row in rows]

    async def real_times(self, user_id: str, activity: str) -> Sequence[RealTime]:
        """How long each block of an activity's tasks took, oldest first.

        Upper and lower case count as the same. A task's times follow it when its
        activity is changed.
        """
        latest = latest_check_ins()
        async with self._sessions() as session:
            rows = await session.execute(
                select(BlockRow, TaskRow.title, latest.actual_minutes, latest.outcome)
                .join(TaskRow, TaskRow.id == BlockRow.task_id)
                .join(latest, latest.block_id == BlockRow.id)
                .where(
                    TaskRow.user_id == user_id,
                    func.lower(TaskRow.activity) == func.lower(activity),
                )
                .order_by(BlockRow.starts_at, BlockRow.id)
            )
            return [
                RealTime(
                    block_id=block.id,
                    task_id=block.task_id,
                    title=title,
                    starts_at=block.starts_at,
                    planned_minutes=Span(block.starts_at, block.ends_at).minutes,
                    actual_minutes=minutes,
                    outcome=outcome,
                )
                for block, title, minutes, outcome in rows
                if minutes is not None
            ]


async def _find_block(session: AsyncSession, user_id: str, block_id: UUID) -> BlockRow:
    block = await session.scalar(
        select(BlockRow).where(BlockRow.id == block_id, BlockRow.user_id == user_id)
    )
    if block is None:
        raise BlockNotFoundError(block_id)
    return block
