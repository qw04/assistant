from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.store import EntryIdConflictError
from assistant_planner.repeating import NewRepeatingTask
from assistant_planner.repeating_store import RepeatingTaskIdConflictError, RepeatingTaskStore
from gateway.add_ons import starting_importance
from gateway.auth import Owner
from gateway.journal import AddOns, Journal, entry_for
from gateway.schemas import RepeatingTaskIn, RepeatingTaskOut

router = APIRouter(prefix="/repeating-tasks", tags=["repeating tasks"])


def _repeating(request: Request) -> RepeatingTaskStore:
    store: RepeatingTaskStore = request.app.state.repeating
    return store


Repeating = Annotated[RepeatingTaskStore, Depends(_repeating)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_repeating_task(
    body: RepeatingTaskIn,
    owner: Owner,
    repeating: Repeating,
    journal: Journal,
    add_ons: AddOns,
    request: Request,
    response: Response,
) -> RepeatingTaskOut:
    """Add a task that repeats, such as daily practice.

    Each day it is for gets a task of its own, up to a week ahead. Change or skip one
    under `/tasks` and the others stay as they are. One that still needs time when the
    next one's day comes lapses, so missed ones don't pile up.
    """
    repeating_id = body.id or uuid4()
    try:
        earlier = await repeating.get(owner, repeating_id)
        entry_id = await entry_for(
            journal, owner, body.entry_id, repeating_id, body.title, earlier is None, _now(request)
        )
        new = NewRepeatingTask(
            id=repeating_id,
            entry_id=entry_id,
            title=body.title,
            repeats=body.repeats,
            first_day=body.first_day,
            duration_minutes=body.duration_minutes,
            deadline_time=body.deadline_time,
            importance=await starting_importance(
                add_ons, owner, entry_id, body.importance, earlier
            ),
            activity=body.activity,
        )
        created, added = await repeating.add(owner, new, _now(request))
    except EntryIdConflictError, RepeatingTaskIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different repeating task"
        ) from None
    if not added:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/repeating-tasks/{created.id}"
    return RepeatingTaskOut.of(created)


@router.get("")
async def list_repeating_tasks(owner: Owner, repeating: Repeating) -> list[RepeatingTaskOut]:
    return [RepeatingTaskOut.of(each) for each in await repeating.list(owner)]


@router.get("/{repeating_task_id}")
async def get_repeating_task(
    repeating_task_id: UUID, owner: Owner, repeating: Repeating
) -> RepeatingTaskOut:
    """One repeating task. A stopped one is still returned, with `deleted_at` set."""
    found = await repeating.get(owner, repeating_task_id)
    if found is None:
        raise _not_found()
    return RepeatingTaskOut.of(found)


@router.delete("/{repeating_task_id}")
async def stop_repeating_task(
    repeating_task_id: UUID, owner: Owner, repeating: Repeating, request: Request
) -> RepeatingTaskOut:
    """Stop a repeating task, and delete its open tasks that nothing was done on.

    A task with a block that has started stays, unless you said that it didn't start.
    """
    stopped = await repeating.stop(owner, repeating_task_id, _now(request))
    if stopped is None:
        raise _not_found()
    return RepeatingTaskOut.of(stopped)


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "repeating task not found")
