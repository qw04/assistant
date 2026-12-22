from collections.abc import Callable
from datetime import date, datetime
from typing import Annotated
from uuid import UUID, uuid4, uuid5
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.store import EntryIdConflictError, NewEntry
from assistant_planner.store import NewTask, PlannerStore, TaskIdConflictError
from gateway.auth import Owner
from gateway.journal import Journal
from gateway.schemas import DayPlanOut, TaskIn, TaskOut
from gateway.settings import Settings

router = APIRouter(tags=["planner"])

# Fixed namespace so retrying a task finds the one-line entry made the first time.
_QUICK_ENTRY_NAMESPACE = UUID("0b0d5a3e-52c5-4d0e-9a53-3c1c6f6f3f0a")


def _planner(request: Request) -> PlannerStore:
    store: PlannerStore = request.app.state.planner
    return store


Planner = Annotated[PlannerStore, Depends(_planner)]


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
    request: Request,
    response: Response,
) -> TaskOut:
    """Add a task and give it time in the day plan.

    Without an `entry_id`, a one-line entry with the task's title is made. The
    entry is saved first and its id comes from the task's id and title, so a
    retry after a crash between the two finishes the job without a second entry.
    """
    settings: Settings = request.app.state.settings
    clock: Callable[[], datetime] = request.app.state.planner_clock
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
            zone=ZoneInfo(settings.owner_timezone),
            now=clock(),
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
async def get_day_plan(day: date, owner: Owner, planner: Planner, request: Request) -> DayPlanOut:
    """The current plan for a day. A day with nothing planned has version 0 and no blocks."""
    settings: Settings = request.app.state.settings
    return DayPlanOut.of(day, settings.owner_timezone, await planner.day_plan(owner, day))
