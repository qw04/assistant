"""Reading back check-ins. `PlannerStore.check_in` records them."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_planner.check_ins import CheckIn, RealTime
from assistant_planner.models import BlockRow, CheckInRow, TaskRow
from assistant_planner.rules import Span
from assistant_planner.store import (
    BlockNotFoundError,
    check_in_from,
    latest_check_ins,
)


class CheckInStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def answers(self, user_id: str, block_id: UUID) -> Sequence[CheckIn]:
        """Every answer given for a block, oldest first. The last one counts."""
        async with self._sessions() as session:
            block = select(BlockRow.id).where(BlockRow.id == block_id, BlockRow.user_id == user_id)
            if await session.scalar(block) is None:
                raise BlockNotFoundError(block_id)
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
