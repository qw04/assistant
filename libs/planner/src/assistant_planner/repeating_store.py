"""Keeping repeating tasks, and the tasks they add."""

from collections.abc import Sequence
from dataclasses import fields
from datetime import datetime
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_planner import lifecycle
from assistant_planner.lifecycle import TaskStatus
from assistant_planner.models import BlockRow, ChangeCounterRow, RepeatingTaskRow, TaskRow
from assistant_planner.repeating import NewRepeatingTask, RepeatingTask
from assistant_planner.store import (
    PlanReason,
    free_blocks,
    planned_block_ids,
    tasks_with_minutes,
)


class RepeatingTaskIdConflictError(Exception):
    """The id already belongs to a different repeating task."""


class RepeatingTaskStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(
        self, user_id: str, new: NewRepeatingTask, zone: ZoneInfo, now: datetime
    ) -> tuple[RepeatingTask, bool]:
        """Add a repeating task and its first tasks. Returns it and whether it is new."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            added = await session.scalar(
                insert(RepeatingTaskRow)
                .values(
                    id=new.id,
                    user_id=user_id,
                    entry_id=new.entry_id,
                    title=new.title,
                    repeats=new.repeats,
                    first_day=new.first_day,
                    duration_minutes=new.duration_minutes,
                    deadline_time=new.deadline_time,
                    importance=new.importance,
                    activity=new.activity,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(RepeatingTaskRow.id)
            )
            row = await _find(session, user_id, new.id)
            if row is None or not _same(repeating := _repeating_task(row), new):
                raise RepeatingTaskIdConflictError(new.id)
            if added is not None:
                await _add_tasks(session, user_id, repeating, zone, now, change)
            return repeating, added is not None

    async def get(self, user_id: str, repeating_task_id: UUID) -> RepeatingTask | None:
        """The repeating task, even if it was stopped."""
        async with self._sessions() as session:
            row = await _find(session, user_id, repeating_task_id)
            return None if row is None else _repeating_task(row)

    async def list(self, user_id: str) -> Sequence[RepeatingTask]:
        """Every repeating task that isn't stopped, oldest first."""
        async with self._sessions() as session:
            return await _going(session, user_id)

    async def stop(
        self, user_id: str, repeating_task_id: UUID, now: datetime
    ) -> RepeatingTask | None:
        """Mark it as deleted, with its open tasks that nothing was done on.

        One with a block that has started stays, unless that block was missed. None if
        there is no such repeating task; stopping it again changes nothing.
        """
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _find(session, user_id, repeating_task_id)
            if row is None:
                return None
            if row.deleted_at is not None:
                return _repeating_task(row)
            row.deleted_at = now
            row.change_number = change

            begun = set(
                await session.scalars(
                    select(BlockRow.task_id).where(
                        BlockRow.id.in_(planned_block_ids(user_id)), BlockRow.starts_at < now
                    )
                )
            )
            tasks = await session.scalars(
                select(TaskRow).where(
                    TaskRow.repeating_task_id == repeating_task_id,
                    TaskRow.deleted_at.is_(None),
                    TaskRow.status == TaskStatus.OPEN,
                )
            )
            removed: list[UUID] = []
            for task in tasks:
                task.change_number = change
                if task.id in begun:
                    task.next_on = None  # no other comes after it, so it doesn't lapse
                else:
                    task.deleted_at = now
                    removed.append(task.id)
            await free_blocks(session, user_id, removed, now, PlanReason.TASK_DELETED, change)
            return _repeating_task(row)

    async def keep_up(self, user_id: str, zone: ZoneInfo, now: datetime) -> tuple[int, int]:
        """Add the tasks of the coming days, and lapse those whose next one's day has come.

        Returns how many of each. Days that passed while this didn't run get no task.
        """
        async with self._sessions() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            added = 0
            for repeating in await _going(session, user_id):
                added += await _add_tasks(session, user_id, repeating, zone, now, change)
            lapsed = await _lapse(session, user_id, zone, now, change)
            if added or lapsed:  # otherwise the change number isn't used up either
                await session.commit()
            return added, lapsed


async def _add_tasks(
    session: AsyncSession,
    user_id: str,
    repeating: RepeatingTask,
    zone: ZoneInfo,
    now: datetime,
    change: int,
) -> int:
    """Add the tasks it doesn't have yet. One that was changed, skipped or deleted stays so."""
    rows = [
        {
            "id": repeating.task_id(day),
            "user_id": user_id,
            "entry_id": repeating.entry_id,
            "title": repeating.title,
            "duration_minutes": repeating.duration_minutes,
            "deadline": repeating.deadline(day, zone),
            "importance": repeating.importance,
            "activity": repeating.activity,
            "repeating_task_id": repeating.id,
            "occurs_on": day,
            "next_on": day + repeating.repeats.step,
            "change_number": change,
        }
        for day in repeating.days_from(now.astimezone(zone).date())
    ]
    if not rows:
        return 0
    added = await session.scalars(
        insert(TaskRow).values(rows).on_conflict_do_nothing().returning(TaskRow.id)
    )
    return len(added.all())


async def _lapse(
    session: AsyncSession, user_id: str, zone: ZoneInfo, now: datetime, change: int
) -> int:
    """Close each task that still needs time although the next one's day has come.

    One with a block still to come or under way is left alone, so this never changes a
    day plan. So is one whose planned time is over without a check-in: nothing is
    assumed about it.
    """
    has_time_left = select(BlockRow.task_id).where(
        BlockRow.id.in_(planned_block_ids(user_id)), BlockRow.ends_at > now
    )
    rows = await session.execute(
        tasks_with_minutes(user_id).where(
            TaskRow.next_on <= now.astimezone(zone).date(),
            TaskRow.status == TaskStatus.OPEN,
            TaskRow.deleted_at.is_(None),
            TaskRow.id.not_in(has_time_left),
        )
    )
    short = [
        row
        for row, planned in rows
        if row.duration_minutes is None or planned < row.duration_minutes
    ]
    for row in short:
        row.status = lifecycle.lapse(row.status)
        row.change_number = change
    return len(short)


async def _going(session: AsyncSession, user_id: str) -> Sequence[RepeatingTask]:
    rows = await session.scalars(
        select(RepeatingTaskRow)
        .where(RepeatingTaskRow.user_id == user_id, RepeatingTaskRow.deleted_at.is_(None))
        .order_by(RepeatingTaskRow.created_at, RepeatingTaskRow.id)
    )
    return [_repeating_task(row) for row in rows]


async def _find(
    session: AsyncSession, user_id: str, repeating_task_id: UUID
) -> RepeatingTaskRow | None:
    return await session.scalar(
        select(RepeatingTaskRow).where(
            RepeatingTaskRow.id == repeating_task_id, RepeatingTaskRow.user_id == user_id
        )
    )


def _same(saved: RepeatingTask, new: NewRepeatingTask) -> bool:
    """Whether adding `new` would be a repeat of adding `saved`."""
    return all(getattr(saved, field.name) == getattr(new, field.name) for field in fields(new))


def _repeating_task(row: RepeatingTaskRow) -> RepeatingTask:
    return RepeatingTask(
        id=row.id,
        entry_id=row.entry_id,
        title=row.title,
        repeats=row.repeats,
        first_day=row.first_day,
        duration_minutes=row.duration_minutes,
        deadline_time=row.deadline_time,
        importance=row.importance,
        activity=row.activity,
        created_at=row.created_at,
        change_number=row.change_number,
        deleted_at=row.deleted_at,
    )
