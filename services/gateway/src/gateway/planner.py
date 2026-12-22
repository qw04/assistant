from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status

from assistant_journal.store import EntryIdConflictError, NewEntry
from assistant_planner.checking import ProposedBlock
from assistant_planner.rules import Span, planning_hours
from assistant_planner.store import (
    NewTask,
    PlannerStore,
    PlanRefusedError,
    StalePlanError,
    TaskIdConflictError,
)
from gateway.auth import Owner
from gateway.journal import Journal
from gateway.reminders import Store as Reminders
from gateway.schemas import DayPlanIn, DayPlanOut, TaskIn, TaskOut
from gateway.settings import Settings

router = APIRouter(tags=["planner"])

# Fixed namespace so retrying a task finds the one-line entry made the first time.
_QUICK_ENTRY_NAMESPACE = UUID("0b0d5a3e-52c5-4d0e-9a53-3c1c6f6f3f0a")


def _planner(request: Request) -> PlannerStore:
    store: PlannerStore = request.app.state.planner
    return store


Planner = Annotated[PlannerStore, Depends(_planner)]
# The first and last days have no midnight on one side in some time zones.
Day = Annotated[date, Path(gt=date.min, lt=date.max)]


@router.post(
    "/tasks",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_task(
    body: TaskIn,
    owner: Owner,
    planner: Planner,
    journal: Journal,
    response: Response,
) -> TaskOut:
    """Add a task. It gets time once a submitted day plan includes it.

    Without an `entry_id`, a one-line entry with the task's title is made. The
    entry is saved first and its id comes from the task's id and title, so a
    retry after a crash between the two finishes the job without a second entry.
    """
    task_id = body.id or uuid4()
    try:
        if body.entry_id is None:
            entry_id = uuid5(_QUICK_ENTRY_NAMESPACE, f"{task_id}:{body.title}")
            # A repeated id needs no entry: it is a retry, or add_task refuses it.
            if await planner.get_task(owner, task_id) is None:
                await journal.add(owner, NewEntry(id=entry_id, text=body.title))
        elif await journal.get(owner, body.entry_id) is not None:
            entry_id = body.entry_id
        else:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "entry_id is not one of your entries"
            )
        task, created = await planner.add_task(
            owner,
            NewTask(
                id=task_id,
                entry_id=entry_id,
                title=body.title,
                duration_minutes=body.duration_minutes,
            ),
        )
    except EntryIdConflictError, TaskIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different task"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/tasks/{task.id}"
    return TaskOut.of(task)


@router.get("/tasks")
async def list_tasks(owner: Owner, planner: Planner) -> list[TaskOut]:
    return [TaskOut.of(task) for task in await planner.list_tasks(owner)]


@router.get("/tasks/{task_id}")
async def get_task(task_id: UUID, owner: Owner, planner: Planner) -> TaskOut:
    task = await planner.get_task(owner, task_id)
    if task is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "task not found")
    return TaskOut.of(task)


@router.get("/day-plans/{day}")
async def get_day_plan(
    day: Day, owner: Owner, planner: Planner, reminders: Reminders, request: Request
) -> DayPlanOut:
    """The current plan for a day. A day with nothing planned has version 0 and no blocks."""
    settings: Settings = request.app.state.settings
    zone = ZoneInfo(settings.owner_timezone)
    midnight, next_midnight = (
        datetime.combine(d, time.min, zone).astimezone(UTC) for d in (day, day + timedelta(days=1))
    )
    return DayPlanOut.of(
        day,
        settings.owner_timezone,
        await planner.day_plan(owner, day),
        planning_hours(day, planner.rules, zone),
        planner.rules,
        await reminders.quick_reminders(owner, midnight, next_midnight),
    )


@router.put(
    "/day-plans/{day}",
    responses={
        409: {"description": "The day was planned again since base_version; read it and retry"},
        422: {"description": "The plan breaks a rule. Every problem is listed; nothing is saved"},
    },
)
async def submit_day_plan(
    day: Day,
    body: DayPlanIn,
    owner: Owner,
    planner: Planner,
    reminders: Reminders,
    request: Request,
) -> DayPlanOut:
    """Replace the whole plan for a day with the blocks you send.

    Blocks must be inside planning hours, a break apart, and not in the past. A
    block that has started must be sent back unchanged. A task can't get more
    time than it needs. Each block gets a reminder at its start, and the
    reminders of blocks you leave out are cancelled. Sending the same plan again
    changes nothing.
    """
    settings: Settings = request.app.state.settings
    clock: Callable[[], datetime] = request.app.state.planner_clock
    proposed = [
        ProposedBlock(b.task_id, Span(b.starts_at.astimezone(UTC), b.ends_at.astimezone(UTC)))
        for b in body.blocks
    ]
    try:
        await planner.submit_day_plan(
            owner,
            day,
            body.base_version,
            proposed,
            zone=ZoneInfo(settings.owner_timezone),
            now=clock(),
        )
    except StalePlanError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except PlanRefusedError as exc:
        # The same shape as FastAPI's own validation errors.
        problems = [
            {
                "type": "day_plan",
                "loc": ["body", "blocks"] + ([] if p.index is None else [p.index]),
                "msg": p.message,
            }
            for p in exc.problems
        ]
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problems) from None
    return await get_day_plan(day, owner, planner, reminders, request)
