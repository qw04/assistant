"""Adding and changing tasks, and submitting and reading day plans."""

from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import TypedDict
from uuid import UUID, uuid4

from sqlalchemy import Integer, ScalarSelect, Select, and_, cast, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import aliased

from assistant_database.changes import next_change
from assistant_planner import lifecycle
from assistant_planner.attention import AttentionReason, reasons_for
from assistant_planner.check_ins import Answer, CheckIn, Outcome
from assistant_planner.checking import (
    OtherDayBlock,
    PlannedBlock,
    Problem,
    TaskNeeds,
    broken_rules,
    check,
)
from assistant_planner.commitment_store import commitments_during
from assistant_planner.commitments import Occurrence, clashes
from assistant_planner.lifecycle import Importance, TaskState, TaskStatus
from assistant_planner.models import (
    BlockRow,
    ChangeCounterRow,
    CheckInRow,
    DayPlanBlockRow,
    DayPlanRow,
    RepeatingTaskRow,
    TaskRow,
)
from assistant_planner.rules import Span, whole_day, whole_days
from assistant_planner.settings import PlannerSettings, current_settings


class PlanReason(StrEnum):
    """Why a version of a day plan was made."""

    TASK_ADDED = "task_added"  # only in plans made before tasks waited for a submitted plan
    SUBMITTED = "submitted"
    RESTORED = "restored"
    CHECKED_IN = "checked_in"  # same blocks, but a check-in changed whether the plan holds
    TASK_COMPLETED = "task_completed"
    TASK_CANCELLED = "task_cancelled"
    TASK_DELETED = "task_deleted"


# Reasons for a version that came from something else than planning the day again.
_NOT_PLANNED = (
    PlanReason.CHECKED_IN,
    PlanReason.TASK_COMPLETED,
    PlanReason.TASK_CANCELLED,
    PlanReason.TASK_DELETED,
)


# A repeating task adds several at the same moment, so those go by day.
_OLDEST_FIRST = (TaskRow.created_at, TaskRow.occurs_on, TaskRow.id)


@dataclass(frozen=True)
class NewTask:
    """`id` is chosen by the caller, so adding the same task again is safe."""

    id: UUID
    entry_id: UUID
    title: str
    duration_minutes: int | None = None
    deadline: datetime | None = None
    importance: Importance | None = None
    activity: str | None = None


class TaskEdit(TypedDict, total=False):
    """What to change about a task. A key that is left out stays as it is."""

    title: str
    duration_minutes: int
    deadline: datetime | None
    importance: Importance | None
    activity: str | None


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
    activity: str | None
    repeating_task_id: UUID | None
    occurs_on: date | None
    next_on: date | None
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
            activity=row.activity,
            repeating_task_id=row.repeating_task_id,
            occurs_on=row.occurs_on,
            next_on=row.next_on,
            status=row.status,
            unplanned_minutes=None if needed is None else max(0, needed - planned_minutes),
            extra_minutes=None if needed is None else max(0, planned_minutes - needed),
            edited_at=row.edited_at,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )

    def waits_on(self, day: date) -> bool:
        """Whether it needs more time that `day` could give.

        One added by a repeating task can use its own day and those before the next one's.
        """
        return (
            bool(self.unplanned_minutes)
            and (self.occurs_on is None or self.occurs_on <= day)
            and (self.next_on is None or day < self.next_on)
        )

    def matches(self, new: NewTask) -> bool:
        """Whether adding `new` would be a repeat of adding this task.

        Its entry never changes. The rest can only tell until it is edited.
        """
        if (self.id, self.entry_id) != (new.id, new.entry_id):
            return False
        return self.edited_at is not None or (
            (self.title, self.duration_minutes, self.deadline, self.importance, self.activity)
            == (new.title, new.duration_minutes, new.deadline, new.importance, new.activity)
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
    check_in: CheckIn | None
    change_number: int
    deleted_at: datetime | None

    @property
    def missed(self) -> bool:
        return self.check_in is not None and self.check_in.outcome is Outcome.DIDNT_START

    @property
    def span(self) -> Span:
        return Span(self.starts_at, self.ends_at)

    @property
    def minutes_over(self) -> int | None:
        """How much longer it really took than planned, or None if that isn't known."""
        if self.check_in is None or self.check_in.actual_minutes is None:
            return None
        return self.check_in.actual_minutes - self.span.minutes

    @property
    def planned(self) -> PlannedBlock:
        """What makes it the same block to a plan: its task and its time."""
        return PlannedBlock(self.task_id, self.span)

    @classmethod
    def from_row(cls, row: BlockRow, title: str, check_in: CheckInRow | None) -> Block:
        return cls(
            id=row.id,
            task_id=row.task_id,
            title=title,
            starts_at=row.starts_at,
            ends_at=row.ends_at,
            pinned=row.pinned,
            check_in=None if check_in is None else check_in_from(check_in),
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )


@dataclass(frozen=True)
class Overrun:
    """A block that took so long, counted from its planned start, that it ran into another."""

    block: Block
    actual_minutes: int
    into: Block


@dataclass(frozen=True)
class DayPlan:
    """The current version of one day.

    `planned_change` is the change that last planned the day, which closing a
    task or checking in doesn't. A check-in recorded since can mean that the plan no longer holds.
    """

    day: date
    version: int
    reason: PlanReason
    change_number: int
    planned_change: int
    blocks: Sequence[Block]

    def unsettled_misses(self) -> Sequence[Block]:
        """Each block that didn't start and that the day wasn't planned again for."""
        return [block for block in self._checked_in_since_planned() if block.missed]

    def unsettled_overruns(self) -> Sequence[Overrun]:
        """One for each block that another ran into, if the day wasn't planned again since."""
        return [
            Overrun(block, minutes, into)
            for block in self._checked_in_since_planned()
            if block.check_in and (minutes := block.check_in.actual_minutes) is not None
            for into in self.blocks
            if block.starts_at < into.starts_at < block.starts_at + timedelta(minutes=minutes)
        ]

    def broken_by_check_ins(self) -> Collection[tuple[UUID, UUID | None]]:
        """What those two say, without the details: each block, and which one it ran into."""
        return {
            *((block.id, None) for block in self.unsettled_misses()),
            *((overrun.block.id, overrun.into.id) for overrun in self.unsettled_overruns()),
        }

    def _checked_in_since_planned(self) -> Sequence[Block]:
        return [
            block
            for block in self.blocks
            if block.check_in is not None and block.check_in.change_number > self.planned_change
        ]

    def clashes(
        self, commitments: Sequence[Occurrence], now: datetime
    ) -> Sequence[tuple[Block, Occurrence]]:
        """Each block, not over yet, with a commitment that overlaps it, up to `MAX_CLASHES`."""
        ahead = [block for block in self.blocks if block.ends_at > now]
        return [
            (ahead[place], commitment)
            for place, commitment in clashes([block.span for block in ahead], commitments)
        ]


@dataclass(frozen=True)
class DayPlanVersion:
    """What a day's plan was at one version."""

    version: int
    reason: PlanReason
    created_at: datetime
    blocks: Sequence[Block]


class TaskIdConflictError(Exception):
    """The id already belongs to a different task."""


class TaskNotFoundError(Exception):
    pass


class BlockNotFoundError(Exception):
    pass


class BlockNotPlannedError(Exception):
    """The block has left the day plan, so it can't be pinned or checked in."""


class BlockNotStartedError(Exception):
    pass


class StalePlanError(Exception):
    """The day was planned again since the version the caller worked from."""

    def __init__(self, current_version: int) -> None:
        super().__init__(f"the day plan is now at version {current_version}")
        self.current_version = current_version


class VersionNotFoundError(Exception):
    def __init__(self, version: int) -> None:
        super().__init__(f"the day has no version {version}")


class PlanRefusedError(Exception):
    """The proposed plan breaks a rule. Nothing was saved.

    The index of a problem is a place in `proposed`.
    """

    def __init__(self, problems: Sequence[Problem], proposed: Sequence[PlannedBlock]) -> None:
        super().__init__(f"{len(problems)} problems with the proposed plan")
        self.problems = problems
        self.proposed = proposed


class PlannerStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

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
                    activity=new.activity,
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
                tasks_with_minutes(user_id)
                .where(TaskRow.deleted_at.is_(None))
                .order_by(*_OLDEST_FIRST)
            )
            return [Task.from_row(row, planned) for row, planned in rows]

    async def entries_with_open_tasks(self, user_id: str) -> Set[UUID]:
        """The entries of open tasks, and of repeating tasks that aren't stopped.

        A repeating one counts by itself, because it adds its tasks only a week ahead.
        """
        repeating = select(RepeatingTaskRow.entry_id).where(
            RepeatingTaskRow.user_id == user_id, RepeatingTaskRow.deleted_at.is_(None)
        )
        async with self._sessions() as session:
            rows = await session.scalars(
                _entries_of_tasks(user_id, TaskStatus.OPEN).union(repeating)
            )
            return set(rows)

    async def entries_with_completed_tasks(self, user_id: str) -> Set[UUID]:
        async with self._sessions() as session:
            return set(await session.scalars(_entries_of_tasks(user_id, TaskStatus.COMPLETED)))

    async def needs_attention(self, user_id: str, now: datetime) -> Sequence[NeedsAttention]:
        """The open tasks that the day plans don't cover, and why, oldest first.

        One added by a repeating task is there from its own day until the next one's.
        """
        async with self._sessions() as session:
            today = now.astimezone((await current_settings(session, user_id)).zone).date()
            rows = await session.execute(
                tasks_with_minutes(user_id)
                .add_columns(_planned_by_deadline(user_id))
                .where(
                    TaskRow.deleted_at.is_(None),
                    TaskRow.status == TaskStatus.OPEN,
                    or_(TaskRow.occurs_on.is_(None), TaskRow.occurs_on <= today),
                    or_(TaskRow.next_on.is_(None), TaskRow.next_on > today),
                )
                .order_by(*_OLDEST_FIRST)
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

    async def day_plans(
        self, user_id: str, first_day: date, last_day: date
    ) -> Mapping[date, DayPlan]:
        """The current plan of each of these days that was ever planned."""
        async with self._sessions() as session:
            return await self._day_plans(session, user_id, first_day, last_day)

    async def blocks_of_other_days(
        self, user_id: str, first_day: date, last_day: date
    ) -> Mapping[date, Sequence[OtherDayBlock]]:
        """For each day, blocks in other days' plans that take time in it, or too near it to use."""
        async with self._sessions() as session:
            settings = await current_settings(session, user_id)
            days = whole_days(first_day, last_day, settings.zone)
            return await _blocks_of_other_days(session, user_id, days, settings)

    async def broken_rules(
        self, user_id: str, plans: Iterable[DayPlan], now: datetime
    ) -> Mapping[date, Sequence[tuple[Block, str]]]:
        """For each day, the blocks of its current plan that break a rule changed since, and how.

        Blocks that have started or are pinned are left out: they stay whatever the rules.
        A day whose rules didn't change since is left out.
        """
        async with self._sessions() as session:
            settings = await current_settings(session, user_id)
            changed = settings.change_number
            outdated = [p for p in plans if changed is not None and changed >= p.planned_change]
            if not outdated:
                return {}
            near = {
                plan.day: whole_day(plan.day, settings.zone).stretched_over(
                    block.span for block in plan.blocks
                )
                for plan in outdated
            }
            other_days = await _blocks_of_other_days(session, user_id, near, settings)
            tasks = await self._tasks_with_minutes(session, user_id)
        return {
            plan.day: _broken_rules(plan, tasks, other_days[plan.day], settings, now)
            for plan in outdated
        }

    async def submit_day_plan(
        self,
        user_id: str,
        day: date,
        base_version: int,
        proposed: Sequence[PlannedBlock],
        now: datetime,
    ) -> DayPlan | None:
        """Make `proposed` the whole plan for a day, if it passes every check.

        Returns the day's plan, or None if it never had one and still has none.

        `base_version` is the version the caller worked from, so a plan made
        from an old view can't undo a newer one. Submitting the current plan
        again changes nothing, unless a check-in made it out of date: then it says
        that the plan still holds. It is refused if it now breaks a rule. A retry,
        which still has the older `base_version`, gets the saved plan back. A
        block that keeps its task and time keeps its id.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            return await self._replan(
                session,
                user_id,
                day,
                base_version=base_version,
                proposed=proposed,
                now=now,
                reason=PlanReason.SUBMITTED,
                change=change,
            )

    async def restore_day_plan(
        self,
        user_id: str,
        day: date,
        version: int,
        base_version: int,
        now: datetime,
    ) -> DayPlan | None:
        """Bring back the blocks of an earlier version, as a new version.

        Blocks of the current plan that have started stay, and those of the earlier one
        whose start has passed don't come back. The rest is checked and saved as if
        it was submitted, so everything about `base_version` and retries holds here.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            earlier = await session.scalar(
                select(DayPlanRow).where(
                    DayPlanRow.user_id == user_id,
                    DayPlanRow.day == day,
                    DayPlanRow.version == version,
                )
            )
            if earlier is None:
                raise VersionNotFoundError(version)
            current = await self._day_plan(session, user_id, day)
            restored = (await self._blocks_in(session, [earlier.id]))[earlier.id]
            proposed = [
                *(b.planned for b in (current.blocks if current else []) if b.starts_at < now),
                *(b.planned for b in restored if b.starts_at >= now),
            ]
            return await self._replan(
                session,
                user_id,
                day,
                base_version=base_version,
                proposed=proposed,
                now=now,
                reason=PlanReason.RESTORED,
                change=change,
            )

    async def day_plan_versions(self, user_id: str, day: date) -> Sequence[DayPlanVersion]:
        """Every version of a day, oldest first. The last one is current."""
        async with self._sessions() as session:
            plans = (
                await session.scalars(
                    select(DayPlanRow)
                    .where(DayPlanRow.user_id == user_id, DayPlanRow.day == day)
                    .order_by(DayPlanRow.version)
                )
            ).all()
            blocks = await self._blocks_in(session, [plan.id for plan in plans])
            return [
                DayPlanVersion(
                    version=plan.version,
                    reason=PlanReason(plan.reason),
                    created_at=plan.created_at,
                    blocks=blocks[plan.id],
                )
                for plan in plans
            ]

    async def pin_block(self, user_id: str, block_id: UUID, pinned: bool) -> Block:
        """Pin a block so that no submitted plan can move or drop it, or unpin it.

        The day keeps its version, because its blocks and times stay the same.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            rows = await session.execute(
                _blocks().where(BlockRow.id == block_id, BlockRow.user_id == user_id)
            )
            found = rows.one_or_none()
            if found is None:
                raise BlockNotFoundError(block_id)
            row, title, check_in = found
            if row.deleted_at is not None:
                raise BlockNotPlannedError(block_id)
            if row.pinned is not pinned:
                row.pinned = pinned
                row.change_number = change
            return Block.from_row(row, title, check_in)

    async def check_in(
        self, user_id: str, block_id: UUID, answer: Answer, now: datetime
    ) -> CheckIn:
        """Record what happened to a block, or correct what was recorded before.

        Every different answer is kept, and the latest one counts. Repeating it
        changes nothing. No block moves. If the answer changes whether the plan
        holds, the day gets a new version with the same blocks, so that a plan made
        without having seen it is refused.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            found = (
                await session.execute(
                    select(BlockRow, DayPlanRow.day)
                    .join(DayPlanBlockRow, DayPlanBlockRow.block_id == BlockRow.id)
                    .join(DayPlanRow, DayPlanRow.id == DayPlanBlockRow.day_plan_id)
                    .where(BlockRow.id == block_id, BlockRow.user_id == user_id)
                    .limit(1)  # several versions can hold it, all of the same day
                )
            ).one_or_none()
            if found is None:
                raise BlockNotFoundError(block_id)
            row, day = found
            before = await self._day_plan(session, user_id, day)
            block = next((b for b in before.blocks if b.id == block_id), None) if before else None
            if before is None or block is None:
                raise BlockNotPlannedError(block_id)
            if block.starts_at >= now:  # a plan made at this very moment could still drop it
                raise BlockNotStartedError(block_id)
            last = block.check_in
            if last and Answer(last.outcome, last.actual_minutes) == answer:
                return last

            recorded = CheckInRow(
                block_id=block_id,
                outcome=answer.outcome,
                actual_minutes=answer.actual_minutes,
                recorded_at=now,
                change_number=change,
            )
            session.add(recorded)
            row.change_number = change
            await session.flush()
            after = await self._day_plan(session, user_id, day)
            if after and after.broken_by_check_ins() != before.broken_by_check_ins():
                await _add_version(
                    session,
                    user_id,
                    day,
                    after.version + 1,
                    PlanReason.CHECKED_IN,
                    [b.id for b in after.blocks],
                    [],
                    change,
                )
            return check_in_from(recorded)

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
                _blocks()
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
            return [Block.from_row(*row) for row in rows]

    async def _replan(
        self,
        session: AsyncSession,
        user_id: str,
        day: date,
        *,
        base_version: int,
        proposed: Sequence[PlannedBlock],
        now: datetime,
        reason: PlanReason,
        change: int,
    ) -> DayPlan | None:
        """As `submit_day_plan`, for a caller that already took the owner's `change` number."""
        saved = await self._day_plan(session, user_id, day)
        version = saved.version if saved else 0
        current = {block.planned: block for block in (saved.blocks if saved else [])}
        unchanged = len(proposed) == len(current) and set(proposed) == current.keys()
        if base_version != version:
            if unchanged:
                return saved
            raise StalePlanError(version)

        settings = await current_settings(session, user_id)
        rules = settings.on(day)
        tasks = _needs(await self._tasks_with_minutes(session, user_id), current.values())
        started = [planned for planned in current if planned.span.start < now]
        pinned = [planned for planned, block in current.items() if block.pinned]
        # A change of time zone can have left a block outside its day.
        near = whole_day(day, rules.zone).stretched_over(planned.span for planned in current)
        commitments = await commitments_during(session, user_id, near)
        other_days = await _blocks_of_other_days(session, user_id, {day: near}, settings)
        problems = check(proposed, started, pinned, tasks, commitments, other_days[day], rules, now)
        if problems:
            raise PlanRefusedError(problems, proposed)
        if unchanged and not (saved and saved.broken_by_check_ins()):
            return saved

        kept = [block.id for planned, block in current.items() if planned in proposed]
        dropped = [block.id for planned, block in current.items() if planned not in proposed]
        added = [planned for planned in proposed if planned not in current]
        await _add_version(session, user_id, day, version + 1, reason, kept, added, change)
        await _drop_blocks(session, dropped, now, change)
        return await self._day_plan(session, user_id, day)

    async def _tasks_with_minutes(
        self, session: AsyncSession, user_id: str
    ) -> Sequence[tuple[TaskRow, int]]:
        rows = await session.execute(tasks_with_minutes(user_id))
        return [(row, planned) for row, planned in rows]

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
                await free_blocks(session, user_id, [task_id], now, reason, change)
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
        rows = await session.execute(tasks_with_minutes(user_id).where(TaskRow.id == task_id))
        return Task.from_row(*rows.one())

    async def _day_plan(self, session: AsyncSession, user_id: str, day: date) -> DayPlan | None:
        return (await self._day_plans(session, user_id, day, day)).get(day)

    async def _day_plans(
        self, session: AsyncSession, user_id: str, first_day: date, last_day: date
    ) -> Mapping[date, DayPlan]:
        in_range = DayPlanRow.user_id == user_id, DayPlanRow.day.between(first_day, last_day)
        plans = (
            await session.scalars(
                select(DayPlanRow)
                .where(*in_range)
                .ext(distinct_on(DayPlanRow.day))
                .order_by(DayPlanRow.day, DayPlanRow.version.desc())
            )
        ).all()
        if not plans:
            return {}
        blocks = await self._blocks_in(session, [plan.id for plan in plans])
        planned_changes = {
            day: change
            for day, change in await session.execute(
                select(DayPlanRow.day, func.max(DayPlanRow.change_number))
                .where(*in_range, DayPlanRow.reason.not_in(_NOT_PLANNED))
                .group_by(DayPlanRow.day)
            )
        }
        return {
            plan.day: DayPlan(
                day=plan.day,
                version=plan.version,
                reason=PlanReason(plan.reason),
                change_number=plan.change_number,
                planned_change=planned_changes.get(plan.day, 0),
                blocks=blocks[plan.id],
            )
            for plan in plans
        }

    async def _blocks_in(
        self, session: AsyncSession, plan_ids: Sequence[UUID]
    ) -> Mapping[UUID, Sequence[Block]]:
        """The blocks of each of these versions, in the order of the day."""
        rows = await session.execute(
            _blocks()
            .add_columns(DayPlanBlockRow.day_plan_id)
            .join(DayPlanBlockRow, DayPlanBlockRow.block_id == BlockRow.id)
            .where(DayPlanBlockRow.day_plan_id.in_(plan_ids))
            .order_by(BlockRow.starts_at)
        )
        blocks: dict[UUID, list[Block]] = {plan_id: [] for plan_id in plan_ids}
        for row, title, check_in, plan_id in rows:
            blocks[plan_id].append(Block.from_row(row, title, check_in))
        return blocks

    async def _task(self, session: AsyncSession, user_id: str, task_id: UUID) -> Task | None:
        rows = await session.execute(tasks_with_minutes(user_id).where(TaskRow.id == task_id))
        found = rows.one_or_none()
        return None if found is None else Task.from_row(*found)


def _entries_of_tasks(user_id: str, status: TaskStatus) -> Select[UUID]:
    """The entries that a task with this status, not a deleted one, comes from."""
    return select(TaskRow.entry_id).where(
        TaskRow.user_id == user_id, TaskRow.deleted_at.is_(None), TaskRow.status == status
    )


def _state(row: TaskRow) -> TaskState:
    return lifecycle.state_of(row.status, row.deleted_at is not None)


def _set_status(row: TaskRow, rule: Callable[[TaskState], TaskStatus]) -> bool:
    before = row.status
    row.status = rule(_state(row))
    return row.status is not before


def _needs(tasks: Iterable[tuple[TaskRow, int]], here: Iterable[Block]) -> Mapping[UUID, TaskNeeds]:
    """What each task needs, if a day's own blocks, `here`, are replaced.

    Each task comes with its minutes in current day plans.
    """
    planned_here: Counter[UUID] = Counter()
    for block in here:
        if not block.missed:  # a missed one isn't in the planned minutes either
            planned_here[block.task_id] += block.span.minutes
    return {
        row.id: TaskNeeds(
            minutes=row.duration_minutes,
            unplanned_minutes=None
            if row.duration_minutes is None
            else max(0, row.duration_minutes - planned + planned_here[row.id]),
            state=_state(row),
        )
        for row, planned in tasks
    }


def _broken_rules(
    plan: DayPlan,
    tasks: Iterable[tuple[TaskRow, int]],
    other_days: Sequence[OtherDayBlock],
    settings: PlannerSettings,
    now: datetime,
) -> Sequence[tuple[Block, str]]:
    fixed = [b.planned for b in plan.blocks if b.pinned or b.starts_at < now]
    problems = broken_rules(
        [b.planned for b in plan.blocks],
        fixed,
        _needs(tasks, plan.blocks),
        other_days,
        settings.on(plan.day),
    )
    return [(plan.blocks[p.index], p.message) for p in problems if p.index is not None]


async def _blocks_of_other_days(
    session: AsyncSession, user_id: str, near: Mapping[date, Span], settings: PlannerSettings
) -> Mapping[date, Sequence[OtherDayBlock]]:
    """For each day in `near`, blocks in other days' plans in its span or within a break of it."""
    pause = timedelta(minutes=settings.rules.break_minutes)
    first, *rest = near.values()
    all_near = first.stretched_over(rest)
    rows = await session.execute(
        select(BlockRow, DayPlanRow.day, TaskRow.title)
        .join(TaskRow, TaskRow.id == BlockRow.task_id)
        .join(DayPlanBlockRow, DayPlanBlockRow.block_id == BlockRow.id)
        .join(DayPlanRow, DayPlanRow.id == DayPlanBlockRow.day_plan_id)
        .where(
            BlockRow.user_id == user_id,
            BlockRow.deleted_at.is_(None),
            BlockRow.starts_at - pause < all_near.end,
            BlockRow.ends_at + pause > all_near.start,
        )
        .distinct()  # several versions can hold it, all of the same day
        .order_by(BlockRow.starts_at)
    )
    blocks = [
        OtherDayBlock(row.id, its_day, title, Span(row.starts_at, row.ends_at))
        for row, its_day, title in rows
    ]
    return {
        day: [
            block
            for block in blocks
            if block.day != day
            and block.span.start - pause < span.end
            and block.span.end + pause > span.start
        ]
        for day, span in near.items()
    }


async def free_blocks(
    session: AsyncSession,
    user_id: str,
    task_ids: Sequence[UUID],
    now: datetime,
    reason: PlanReason,
    change: int,
) -> None:
    """Take these tasks' blocks that haven't started out of each day they are in."""
    freed = list(
        await session.scalars(
            select(BlockRow.id).where(
                BlockRow.task_id.in_(task_ids),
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
        await _add_version(
            session, user_id, plan.day, plan.version + 1, reason, kept.all(), [], change
        )
    await _drop_blocks(session, freed, now, change)


async def _add_version(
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


async def _drop_blocks(
    session: AsyncSession, block_ids: Sequence[UUID], now: datetime, change: int
) -> None:
    """Mark blocks that left the current plan, which also gets their reminders cancelled."""
    await session.execute(
        update(BlockRow)
        .where(BlockRow.id.in_(block_ids))
        .values(deleted_at=now, change_number=change)
    )


def check_in_from(row: CheckInRow) -> CheckIn:
    return CheckIn(row.outcome, row.actual_minutes, row.recorded_at, row.change_number)


def latest_check_ins() -> type[CheckInRow]:
    """The check-in that counts for each block that has one."""
    latest = (
        select(CheckInRow)
        .ext(distinct_on(CheckInRow.block_id))
        .order_by(CheckInRow.block_id, CheckInRow.id.desc())
        .subquery("latest_check_ins")
    )
    return aliased(CheckInRow, latest)


def _blocks() -> Select[BlockRow, str, CheckInRow | None]:
    """Blocks, each with its task's title and its latest check-in."""
    latest = latest_check_ins()
    return (
        select(BlockRow, TaskRow.title, latest)
        .join(TaskRow, TaskRow.id == BlockRow.task_id)
        .outerjoin(latest, latest.block_id == BlockRow.id)
    )


def planned_block_ids(user_id: str) -> Select[UUID]:
    """Ids of the blocks that give their task time: those in each day's current version.

    A missed block gave its task none.
    """
    latest = latest_check_ins()
    missed = select(latest.block_id).where(latest.outcome == Outcome.DIDNT_START)
    current = (
        select(DayPlanRow.id)
        .where(DayPlanRow.user_id == user_id)
        .ext(distinct_on(DayPlanRow.day))
        .order_by(DayPlanRow.day, DayPlanRow.version.desc())
        .subquery()
    )
    return (
        select(DayPlanBlockRow.block_id)
        .join(current, current.c.id == DayPlanBlockRow.day_plan_id)
        .where(DayPlanBlockRow.block_id.not_in(missed))
    )


def tasks_with_minutes(user_id: str) -> Select[TaskRow, int]:
    """The owner's tasks, each with how many of its minutes are in current day plans."""
    seconds = func.sum(func.extract("epoch", BlockRow.ends_at - BlockRow.starts_at))
    planned = (
        select(BlockRow.task_id, cast(seconds / 60, Integer).label("minutes"))
        .where(BlockRow.id.in_(planned_block_ids(user_id)))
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
            BlockRow.id.in_(planned_block_ids(user_id)),
        )
        .correlate(TaskRow)
        .scalar_subquery()
    )
