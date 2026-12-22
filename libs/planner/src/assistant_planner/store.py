"""Adding and changing tasks, and submitting and reading day plans."""

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import TypedDict
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Integer, ScalarSelect, Select, and_, cast, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner import lifecycle
from assistant_planner.attention import AttentionReason, reasons_for
from assistant_planner.checking import PlannedBlock, Problem, TaskNeeds, check
from assistant_planner.commitment_store import commitments_during
from assistant_planner.commitments import Occurrence, overlapping
from assistant_planner.lifecycle import Importance, TaskState, TaskStatus
from assistant_planner.models import (
    BlockRow,
    ChangeCounterRow,
    DayPlanBlockRow,
    DayPlanRow,
    TaskRow,
)
from assistant_planner.rules import PlanningRules, Span, planning_hours, whole_day


class PlanReason(StrEnum):
    """Why a version of a day plan was made."""

    TASK_ADDED = "task_added"  # only in plans made before tasks waited for a submitted plan
    SUBMITTED = "submitted"
    TASK_COMPLETED = "task_completed"
    TASK_CANCELLED = "task_cancelled"
    TASK_DELETED = "task_deleted"


@dataclass(frozen=True)
class NewTask:
    """`id` is chosen by the caller, so adding the same task again is safe."""

    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int | None = None
    deadline: datetime | None = None
    importance: Importance | None = None


class TaskEdit(TypedDict, total=False):
    """What to change about a task. A key that is left out stays as it is."""

    title: str
    duration_minutes: int
    deadline: datetime | None
    importance: Importance | None


@dataclass(frozen=True)
class Task:
    """`unplanned_minutes` and `extra_minutes` compare the day plans with the duration.

    Both are None while an open task has no duration.
    """

    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int | None
    deadline: datetime | None
    importance: Importance | None
    status: TaskStatus
    unplanned_minutes: int | None
    extra_minutes: int | None
    edited_at: datetime | None
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: TaskRow, planned_minutes: int) -> Task:
        # A closed task needs no more time, so for it the difference is always 0.
        needed = row.duration_minutes if _state(row) is TaskStatus.OPEN else planned_minutes
        return cls(
            id=row.id,
            entry_id=row.entry_id,
            title=row.title,
            duration_minutes=row.duration_minutes,
            deadline=row.deadline,
            importance=row.importance,
            status=row.status,
            unplanned_minutes=None if needed is None else max(0, needed - planned_minutes),
            extra_minutes=None if needed is None else max(0, planned_minutes - needed),
            edited_at=row.edited_at,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )

    def matches(self, new: NewTask) -> bool:
        """Whether adding `new` would be a repeat of adding this task.

        Its entry never changes. The rest can only tell until it is edited.
        """
        if (self.id, self.entry_id) != (new.id, new.entry_id):
            return False
        return self.edited_at is not None or (
            (self.title, self.duration_minutes, self.deadline, self.importance)
            == (new.title, new.duration_minutes, new.deadline, new.importance)
        )


@dataclass(frozen=True)
class NeedsAttention:
    task: Task
    reasons: Sequence[AttentionReason]


@dataclass(frozen=True)
class Block:
    id: UUID
    task_id: UUID
    title: str
    starts_at: datetime
    ends_at: datetime
    pinned: bool
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: BlockRow, title: str) -> Block:
        return cls(
            id=row.id,
            task_id=row.task_id,
            title=title,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            pinned=row.pinned,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )


@dataclass(frozen=True)
class DayPlan:
    """The current version of one day."""

    day: date
    version: int
    reason: PlanReason
    change_number: int
    blocks: Sequence[Block]

    def clashes(
        self, commitments: Sequence[Occurrence], now: datetime
    ) -> Sequence[tuple[Block, Occurrence]]:
        """Each block that a commitment overlaps, unless the block is already over."""
        return [
            (block, commitment)
            for block in self.blocks
            if block.ends_at > now
            for commitment in overlapping(Span(block.starts_at, block.ends_at), commitments)
        ]


class TaskIdConflictError(Exception):
    """The id already belongs to a different task."""


class TaskNotFoundError(Exception):
    pass


class BlockNotFoundError(Exception):
    pass


class BlockNotPlannedError(Exception):
    """The block has left the day plan, so there is nothing to pin."""


class StalePlanError(Exception):
    """The day was planned again since the version the caller worked from."""

    def __init__(self, current_version: int) -> None:
        super().__init__(f"the day plan is now at version {current_version}")
        self.current_version = current_version


class PlanRefusedError(Exception):
    """The submitted plan breaks a rule. Nothing was saved."""

    def __init__(self, problems: Sequence[Problem]) -> None:
        super().__init__(f"{len(problems)} problems with the submitted plan")
        self.problems = problems


class PlannerStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions
        self.rules = PlanningRules()

    async def add_task(self, user_id: str, new: NewTask) -> tuple[Task, bool]:
        """Add a task. Returns it and whether it is new.

        It gets no time by itself: it waits until a submitted day plan includes it.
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
                    deadline=new.deadline,
                    importance=new.importance,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(TaskRow.id)
            )
            task = await self._task(session, user_id, new.id)
            if task is None or not task.matches(new):
                raise TaskIdConflictError(new.id)
            return task, added is not None

    async def get_task(self, user_id: str, task_id: UUID) -> Task | None:
        async with self._sessions() as session:
            return await self._task(session, user_id, task_id)

    async def list_tasks(self, user_id: str) -> Sequence[Task]:
        """Every task that isn't deleted, oldest first."""
        async with self._sessions() as session:
            rows = await session.execute(
                _tasks(user_id)
                .where(TaskRow.deleted_at.is_(None))
                .order_by(TaskRow.created_at, TaskRow.id)
            )
            return [Task.from_row(row, planned) for row, planned in rows]

    async def needs_attention(self, user_id: str, now: datetime) -> Sequence[NeedsAttention]:
        """The open tasks that the day plans don't cover, and why, oldest first."""
        async with self._sessions() as session:
            rows = await session.execute(
                _tasks(user_id)
                .add_columns(_planned_by_deadline(user_id))
                .where(TaskRow.deleted_at.is_(None), TaskRow.status == TaskStatus.OPEN)
                .order_by(TaskRow.created_at, TaskRow.id)
            )
            return [
                NeedsAttention(Task.from_row(row, planned), reasons)
                for row, planned, by_deadline in rows
                if (
                    reasons := reasons_for(
                        duration_minutes=row.duration_minutes,
                        deadline=row.deadline,
                        planned=timedelta(minutes=planned),
                        planned_by_deadline=by_deadline,
                        now=now,
                    )
                )
            ]

    async def edit_task(self, user_id: str, task_id: UUID, edit: TaskEdit, now: datetime) -> Task:
        """Change what `edit` holds.

        Blocks stay where they are, so no day gets a new version. Its blocks
        show the new title.
        """

        def apply(row: TaskRow) -> bool:
            row.status = lifecycle.edit(_state(row))
            if all(getattr(row, name) == value for name, value in edit.items()):
                return False
            for name, value in edit.items():
                setattr(row, name, value)
            row.edited_at = now
            return True

        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            await self._change_task(session, user_id, task_id, change, apply)
            return await self._changed_task(session, user_id, task_id)

    async def complete_task(self, user_id: str, task_id: UUID, now: datetime) -> Task:
        return await self._close_task(
            user_id,
            task_id,
            now,
            PlanReason.TASK_COMPLETED,
            lambda row: _set_status(row, lifecycle.complete),
        )

    async def cancel_task(self, user_id: str, task_id: UUID, now: datetime) -> Task:
        return await self._close_task(
            user_id,
            task_id,
            now,
            PlanReason.TASK_CANCELLED,
            lambda row: _set_status(row, lifecycle.cancel),
        )

    async def delete_task(self, user_id: str, task_id: UUID, now: datetime) -> Task:
        """Mark a task as deleted, whatever its status."""

        def apply(row: TaskRow) -> bool:
            if row.deleted_at is not None:
                return False
            row.deleted_at = now
            return True

        return await self._close_task(user_id, task_id, now, PlanReason.TASK_DELETED, apply)

    async def day_plan(self, user_id: str, day: date) -> DayPlan | None:
        """The current plan for a day, or None if nothing was ever planned."""
        async with self._sessions() as session:
            return await self._day_plan(session, user_id, day)

    async def submit_day_plan(
        self,
        user_id: str,
        day: date,
        base_version: int,
        proposed: Sequence[PlannedBlock],
        zone: ZoneInfo,
        now: datetime,
    ) -> DayPlan | None:
        """Make `proposed` the whole plan for a day, if it passes every check.

        Returns the day's plan, or None if it never had one and still has none.

        `base_version` is the version the caller worked from, so a plan made
        from an old view can't undo a newer one. Submitting the current plan
        again changes nothing, but it is refused if it now breaks a rule. A retry,
        which still has the older `base_version`, gets the saved plan back. A
        block that keeps its task and time keeps its id.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            plan = await self._current_version(session, user_id, day)
            version = plan.version if plan else 0
            rows: Iterable[BlockRow] = (
                await session.scalars(
                    select(BlockRow)
                    .join(DayPlanBlockRow, DayPlanBlockRow.block_id == BlockRow.id)
                    .where(DayPlanBlockRow.day_plan_id == plan.id)
                )
                if plan
                else []
            )
            current = {
                PlannedBlock(row.task_id, Span(row.starts_at, row.ends_at)): row for row in rows
            }
            unchanged = len(proposed) == len(current) and set(proposed) == current.keys()
            if base_version != version:
                if unchanged:
                    return await self._day_plan(session, user_id, day)
                raise StalePlanError(version)

            here: Counter[UUID] = Counter()  # this day's own blocks are being replaced
            for block in current:
                here[block.task_id] += block.span.minutes
            tasks = {
                row.id: TaskNeeds(
                    minutes=row.duration_minutes,
                    unplanned_minutes=None
                    if row.duration_minutes is None
                    else max(0, row.duration_minutes - planned + here[row.id]),
                    state=_state(row),
                )
                for row, planned in await session.execute(_tasks(user_id))
            }
            started = [block for block in current if block.span.start < now]
            pinned = [block for block, row in current.items() if row.pinned]
            hours = planning_hours(day, self.rules, zone)
            commitments = await commitments_during(session, user_id, whole_day(day, zone))
            problems = check(proposed, started, pinned, tasks, commitments, hours, self.rules, now)
            if problems:
                raise PlanRefusedError(problems)
            if unchanged:
                return await self._day_plan(session, user_id, day)

            kept = [row.id for block, row in current.items() if block in proposed]
            dropped = [row.id for block, row in current.items() if block not in proposed]
            added = [block for block in proposed if block not in current]
            await self._add_version(
                session, user_id, day, version + 1, PlanReason.SUBMITTED, kept, added, change
            )
            await _drop_blocks(session, dropped, now, change)
            return await self._day_plan(session, user_id, day)

    async def pin_block(self, user_id: str, block_id: UUID, pinned: bool) -> Block:
        """Pin a block so that no submitted plan can move or drop it, or unpin it.

        The day keeps its version, because its blocks and times stay the same.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            rows = await session.execute(
                select(BlockRow, TaskRow.title)
                .join(TaskRow, TaskRow.id == BlockRow.task_id)
                .where(BlockRow.id == block_id, BlockRow.user_id == user_id)
            )
            found = rows.one_or_none()
            if found is None:
                raise BlockNotFoundError(block_id)
            row, title = found
            if row.deleted_at is not None:
                raise BlockNotPlannedError(block_id)
            if row.pinned is not pinned:
                row.pinned = pinned
                row.change_number = change
            return Block.from_row(row, title)

    async def last_change(self, user_id: str) -> int:
        """The owner's latest change number. While it stays the same, so do the plans."""
        async with self._sessions() as session:
            return (
                await session.scalar(
                    select(ChangeCounterRow.last_change).where(ChangeCounterRow.user_id == user_id)
                )
                or 0
            )

    async def blocks_for_reminders(
        self, user_id: str, now: datetime, after_change: int
    ) -> Sequence[Block]:
        """Blocks in a plan that haven't ended, and those dropped since `after_change`.

        A dropped block has `deleted_at` set.
        """
        async with self._sessions() as session:
            rows = await session.execute(
                select(BlockRow, TaskRow.title)
                .join(TaskRow, TaskRow.id == BlockRow.task_id)
                .where(
                    BlockRow.user_id == user_id,
                    or_(
                        and_(BlockRow.deleted_at.is_(None), BlockRow.ends_at > now),
                        and_(
                            BlockRow.deleted_at.is_not(None),
                            BlockRow.change_number > after_change,
                        ),
                    ),
                )
                .order_by(BlockRow.starts_at, BlockRow.id)
            )
            return [Block.from_row(block, title) for block, title in rows]

    async def _close_task(
        self,
        user_id: str,
        task_id: UUID,
        now: datetime,
        reason: PlanReason,
        apply: Callable[[TaskRow], bool],
    ) -> Task:
        """Run `apply` on the task and, if it says it changed it, free its later blocks."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            if await self._change_task(session, user_id, task_id, change, apply):
                await self._free_blocks(session, user_id, task_id, now, reason, change)
            return await self._changed_task(session, user_id, task_id)

    async def _change_task(
        self,
        session: AsyncSession,
        user_id: str,
        task_id: UUID,
        change: int,
        apply: Callable[[TaskRow], bool],
    ) -> bool:
        """Run `apply` on the task, and number the change if it says it made one."""
        row = await session.scalar(
            select(TaskRow).where(TaskRow.id == task_id, TaskRow.user_id == user_id)
        )
        if row is None:
            raise TaskNotFoundError(task_id)
        changed = apply(row)
        if changed:
            row.change_number = change
        await session.flush()
        return changed

    async def _changed_task(self, session: AsyncSession, user_id: str, task_id: UUID) -> Task:
        rows = await session.execute(_tasks(user_id).where(TaskRow.id == task_id))
        return Task.from_row(*rows.one())

    async def _free_blocks(
        self,
        session: AsyncSession,
        user_id: str,
        task_id: UUID,
        now: datetime,
        reason: PlanReason,
        change: int,
    ) -> None:
        """Take the task's blocks that haven't started out of each day they are in."""
        freed = list(
            await session.scalars(
                select(BlockRow.id).where(
                    BlockRow.task_id == task_id,
                    BlockRow.starts_at >= now,
                    BlockRow.deleted_at.is_(None),
                )
            )
        )
        holding = select(DayPlanBlockRow.day_plan_id).where(DayPlanBlockRow.block_id.in_(freed))
        # The latest version to hold a block that isn't deleted is the day's current one.
        plans = await session.scalars(
            select(DayPlanRow)
            .where(DayPlanRow.id.in_(holding))
            .ext(distinct_on(DayPlanRow.day))
            .order_by(DayPlanRow.day, DayPlanRow.version.desc())
        )
        for plan in plans.all():
            kept = await session.scalars(
                select(DayPlanBlockRow.block_id).where(
                    DayPlanBlockRow.day_plan_id == plan.id, DayPlanBlockRow.block_id.not_in(freed)
                )
            )
            await self._add_version(
                session, user_id, plan.day, plan.version + 1, reason, kept.all(), [], change
            )
        await _drop_blocks(session, freed, now, change)

    async def _day_plan(self, session: AsyncSession, user_id: str, day: date) -> DayPlan | None:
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
            blocks=[Block.from_row(block, title) for block, title in rows],
        )

    async def _add_version(
        self,
        session: AsyncSession,
        user_id: str,
        day: date,
        version: int,
        reason: PlanReason,
        kept: Sequence[UUID],
        added: Sequence[PlannedBlock],
        change: int,
    ) -> None:
        """Write a version of the day that holds the `kept` blocks and new ones for `added`."""
        plan = DayPlanRow(
            id=uuid4(),
            user_id=user_id,
            day=day,
            version=version,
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
        session.add_all([plan, *blocks])
        await session.flush()
        block_ids = [*kept, *(block.id for block in blocks)]
        session.add_all(DayPlanBlockRow(day_plan_id=plan.id, block_id=b) for b in block_ids)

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


def _state(row: TaskRow) -> TaskState:
    return lifecycle.state_of(row.status, row.deleted_at is not None)


def _set_status(row: TaskRow, rule: Callable[[TaskState], TaskStatus]) -> bool:
    before = row.status
    row.status = rule(_state(row))
    return row.status is not before


async def _drop_blocks(
    session: AsyncSession, block_ids: Sequence[UUID], now: datetime, change: int
) -> None:
    """Mark blocks that left the current plan, which also gets their reminders cancelled."""
    await session.execute(
        update(BlockRow)
        .where(BlockRow.id.in_(block_ids))
        .values(deleted_at=now, change_number=change)
    )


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


def _planned_by_deadline(user_id: str) -> ScalarSelect[timedelta]:
    """For a task in the same query: its time in current day plans before its deadline."""
    before = func.least(BlockRow.ends_at, TaskRow.deadline) - BlockRow.starts_at
    return (
        select(func.coalesce(func.sum(before), timedelta()))
        .where(
            BlockRow.task_id == TaskRow.id,
            BlockRow.starts_at < TaskRow.deadline,
            BlockRow.id.in_(_current_block_ids(user_id)),
        )
        .correlate(TaskRow)
        .scalar_subquery()
    )
