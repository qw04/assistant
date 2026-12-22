"""Adding tasks and reading day plans."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, Select, cast, func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner.models import (
    BlockRow,
    ChangeCounterRow,
    DayPlanBlockRow,
    DayPlanRow,
    TaskRow,
)
from assistant_planner.placing import PlacedBlock, PlanningRules, Span, TaskToPlace, place


class PlanReason(StrEnum):
    """Why a version of a day plan was made."""

    TASK_ADDED = "task_added"


@dataclass(frozen=True)
class NewTask:
    """`id` is chosen by the caller, so adding the same task again is safe."""

    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int


@dataclass(frozen=True)
class Task:
    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int
    unplanned_minutes: int
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: TaskRow, planned_minutes: int) -> Task:
        return cls(
            id=row.id,
            entry_id=row.entry_id,
            title=row.title,
            duration_minutes=row.duration_minutes,
            unplanned_minutes=row.duration_minutes - planned_minutes,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )

    def matches(self, new: NewTask) -> bool:
        return (self.id, self.entry_id, self.title, self.duration_minutes) == (
            new.id,
            new.entry_id,
            new.title,
            new.duration_minutes,
        )


@dataclass(frozen=True)
class Block:
    id: UUID
    task_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    change_number: int
    deleted_at: datetime | None


@dataclass(frozen=True)
class DayPlan:
    """The current version of one day."""

    day: date
    version: int
    reason: PlanReason
    change_number: int
    blocks: Sequence[Block]


class TaskIdConflictError(Exception):
    """The id already belongs to a different task."""


class PlannerStore:
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], rules: PlanningRules | None = None
    ) -> None:
        self._sessions = sessions
        self._rules = rules or PlanningRules()

    async def add_task(
        self, user_id: str, new: NewTask, zone: ZoneInfo, now: datetime
    ) -> tuple[Task, bool]:
        """Add a task and give it time. Returns it and whether it is new.

        Blocks already planned stay where they are. The owner's change lock is
        held throughout, so two tasks added at once can't take the same time.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            added = await session.scalar(
                insert(TaskRow)
                .values(
                    id=new.id,
                    user_id=user_id,
                    entry_id=new.entry_id,
                    title=new.title,
                    duration_minutes=new.duration_minutes,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(TaskRow.id)
            )
            if added is not None:
                await self._plan_unplanned(
                    session, user_id, zone, now, PlanReason.TASK_ADDED, change
                )
            task = await self._task(session, user_id, new.id)
            if task is None or not task.matches(new):
                raise TaskIdConflictError(new.id)
            return task, added is not None

    async def get_task(self, user_id: str, task_id: UUID) -> Task | None:
        async with self._sessions() as session:
            return await self._task(session, user_id, task_id)

    async def list_tasks(self, user_id: str) -> Sequence[Task]:
        """Every task, oldest first."""
        async with self._sessions() as session:
            rows = await session.execute(_tasks(user_id).order_by(TaskRow.change_number))
            return [Task.from_row(row, planned) for row, planned in rows]

    async def day_plan(self, user_id: str, day: date) -> DayPlan | None:
        """The current plan for a day, or None if nothing was ever planned."""
        async with self._sessions() as session:
            plan = await self._current_version(session, user_id, day)
            if plan is None:
                return None
            rows = await session.execute(
                select(BlockRow, TaskRow.title)
                .join(DayPlanBlockRow, DayPlanBlockRow.block_id == BlockRow.id)
                .join(TaskRow, TaskRow.id == BlockRow.task_id)
                .where(DayPlanBlockRow.day_plan_id == plan.id)
                .order_by(BlockRow.starts_at)
            )
            return DayPlan(
                day=plan.day,
                version=plan.version,
                reason=PlanReason(plan.reason),
                change_number=plan.change_number,
                blocks=[
                    Block(
                        id=block.id,
                        task_id=block.task_id,
                        title=title,
                        starts_at=block.starts_at,
                        ends_at=block.ends_at,
                        change_number=block.change_number,
                        deleted_at=block.deleted_at,
                    )
                    for block, title in rows
                ],
            )

    async def _plan_unplanned(
        self,
        session: AsyncSession,
        user_id: str,
        zone: ZoneInfo,
        now: datetime,
        reason: PlanReason,
        change: int,
    ) -> None:
        """Place every minute that has no block yet, oldest task first.

        That includes time an earlier task couldn't fit in the days ahead.
        """
        tasks = await session.execute(_tasks(user_id).order_by(TaskRow.change_number))
        waiting = [
            TaskToPlace(id=row.id, minutes=row.duration_minutes - planned)
            for row, planned in tasks
            if planned < row.duration_minutes
        ]
        # A block that has just ended still needs its break.
        since = now - timedelta(minutes=self._rules.break_minutes)
        kept = await session.execute(
            select(BlockRow.starts_at, BlockRow.ends_at).where(
                BlockRow.id.in_(_current_block_ids(user_id)), BlockRow.ends_at > since
            )
        )
        placed = place(waiting, [Span(s, e) for s, e in kept], self._rules, zone, now)
        for day in sorted({block.day for block in placed}):
            blocks = [block for block in placed if block.day == day]
            await self._add_version(session, user_id, day, blocks, reason, change)

    async def _add_version(
        self,
        session: AsyncSession,
        user_id: str,
        day: date,
        added: Sequence[PlacedBlock],
        reason: PlanReason,
        change: int,
    ) -> None:
        """Write the day's next version: the current blocks plus `added`."""
        current = await self._current_version(session, user_id, day)
        block_ids: list[UUID] = []
        if current is not None:
            block_ids += await session.scalars(
                select(DayPlanBlockRow.block_id).where(DayPlanBlockRow.day_plan_id == current.id)
            )
        version = DayPlanRow(
            id=uuid4(),
            user_id=user_id,
            day=day,
            version=current.version + 1 if current else 1,
            reason=reason,
            change_number=change,
        )
        blocks = [
            BlockRow(
                id=uuid4(),
                user_id=user_id,
                task_id=block.task_id,
                starts_at=block.span.start,
                ends_at=block.span.end,
                change_number=change,
            )
            for block in added
        ]
        session.add_all([version, *blocks])
        await session.flush()
        block_ids += [block.id for block in blocks]
        session.add_all(DayPlanBlockRow(day_plan_id=version.id, block_id=b) for b in block_ids)
        await session.flush()

    async def _current_version(
        self, session: AsyncSession, user_id: str, day: date
    ) -> DayPlanRow | None:
        return await session.scalar(
            select(DayPlanRow)
            .where(DayPlanRow.user_id == user_id, DayPlanRow.day == day)
            .order_by(DayPlanRow.version.desc())
            .limit(1)
        )

    async def _task(self, session: AsyncSession, user_id: str, task_id: UUID) -> Task | None:
        rows = await session.execute(_tasks(user_id).where(TaskRow.id == task_id))
        found = rows.one_or_none()
        return None if found is None else Task.from_row(*found)


def _current_block_ids(user_id: str) -> Select[UUID]:
    """Ids of the blocks in the current version of each of the owner's days."""
    current = (
        select(DayPlanRow.id)
        .where(DayPlanRow.user_id == user_id)
        .ext(distinct_on(DayPlanRow.day))
        .order_by(DayPlanRow.day, DayPlanRow.version.desc())
        .subquery()
    )
    return select(DayPlanBlockRow.block_id).join(
        current, current.c.id == DayPlanBlockRow.day_plan_id
    )


def _tasks(user_id: str) -> Select[TaskRow, int]:
    """The owner's tasks, each with how many of its minutes are in current day plans."""
    seconds = func.sum(func.extract("epoch", BlockRow.ends_at - BlockRow.starts_at))
    planned = (
        select(BlockRow.task_id, cast(seconds / 60, Integer).label("minutes"))
        .where(BlockRow.id.in_(_current_block_ids(user_id)))
        .group_by(BlockRow.task_id)
        .subquery()
    )
    return (
        select(TaskRow, func.coalesce(planned.c.minutes, 0))
        .outerjoin(planned, planned.c.task_id == TaskRow.id)
        .where(TaskRow.user_id == user_id)
    )
