from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.actions import (
    Action,
    ActionIdConflictError,
    ActionNotFoundError,
    ActionStore,
    ConfirmedDifferentlyError,
    NewAction,
    SentenceNotInEntryError,
    TaskDetails,
)
from assistant_journal.lifecycle import ActionStatus, InvalidActionStepError
from assistant_planner.lifecycle import Importance
from assistant_planner.store import NewTask
from assistant_reminders.lifecycle import InvalidTransitionError
from assistant_reminders.store import NewReminder
from gateway.add_ons import starting_importance
from gateway.auth import Owner
from gateway.journal import AddOns, entry_errors
from gateway.planner import Planner
from gateway.reminders import Store as Reminders
from gateway.schemas import ActionIn, ActionOut, ConfirmIn

router = APIRouter(tags=["journal"])


def _actions(request: Request) -> ActionStore:
    store: ActionStore = request.app.state.actions
    return store


Actions = Annotated[ActionStore, Depends(_actions)]
_ANSWERED: dict[int | str, dict[str, Any]] = {
    409: {"description": "You answered it differently, it was replaced, or its entry is deleted"}
}
_NOT_CONFIRMED: dict[int | str, dict[str, Any]] = {
    409: {"description": "It waits for your answer or was replaced, so there is nothing to undo"}
}


@router.post(
    "/entries/{entry_id}/actions",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {"description": "Repeat of an earlier create with the same id"},
        409: {"description": "The entry is deleted, or the id is another action's"},
    },
)
async def add_action(
    entry_id: UUID,
    body: ActionIn,
    owner: Owner,
    actions: Actions,
    request: Request,
    response: Response,
) -> ActionOut:
    """Add a possible action found in an entry. Nothing is made until you confirm it."""
    clock: Callable[[], datetime] = request.app.state.planner_clock
    new = NewAction(
        id=body.id or uuid4(),
        entry_id=entry_id,
        sentence=body.sentence,
        details=body.details.to_details(),
    )
    with action_errors(), entry_errors():
        action, created = await actions.add(owner, new, clock())
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/actions/{action.id}"
    return ActionOut.of(action)


@router.get("/actions")
async def list_actions(owner: Owner, actions: Actions) -> list[ActionOut]:
    """The actions that wait for your answer, oldest first.

    One that is confirming or undoing was cut short. Confirm or undo it again to finish.
    """
    return [ActionOut.of(action) for action in await actions.unfinished(owner)]


@router.get("/actions/{action_id}")
async def get_action(action_id: UUID, owner: Owner, actions: Actions) -> ActionOut:
    with action_errors():
        return ActionOut.of(await actions.get(owner, action_id))


@router.post("/actions/{action_id}/confirm", responses=_ANSWERED)
async def confirm_action(
    action_id: UUID,
    owner: Owner,
    actions: Actions,
    planner: Planner,
    reminders: Reminders,
    add_ons: AddOns,
    body: ConfirmIn | None = None,
) -> ActionOut:
    """Make the action's task or quick reminder, linked to its entry.

    Send `details` to change any of them first. Repeating this never makes a second one.
    Without `details` it confirms what the action holds now, which another device may have
    changed. Send the ones you show to be refused if it was confirmed with others.
    """
    details = body.details.to_details() if body and body.details else None
    with action_errors(), entry_errors():
        action = await actions.confirm(owner, action_id, details)
        action = await finish_confirming(owner, action, actions, planner, reminders, add_ons)
    return ActionOut.of(action)


@router.post("/actions/{action_id}/dismiss", responses=_ANSWERED)
async def dismiss_action(action_id: UUID, owner: Owner, actions: Actions) -> ActionOut:
    """Turn an action down. Nothing is made, and it leaves the list for good."""
    with action_errors():
        return ActionOut.of(await actions.dismiss(owner, action_id))


@router.post("/actions/{action_id}/undo", responses=_NOT_CONFIRMED)
async def undo_action(
    action_id: UUID,
    owner: Owner,
    actions: Actions,
    planner: Planner,
    reminders: Reminders,
    add_ons: AddOns,
    request: Request,
) -> ActionOut:
    """Take back a confirmed action, whether you confirmed it or it was added without asking.

    Its task is deleted, or its reminder cancelled, and the action counts as dismissed.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    with action_errors():
        # One cut short is made first: only then can no slow retry make it after the undo.
        action = await actions.get(owner, action_id)
        await finish_confirming(owner, action, actions, planner, reminders, add_ons)
        action = await actions.undo(owner, action_id)
        if action.status is ActionStatus.UNDOING:
            await _remove(owner, action, planner, reminders, clock())
            action = await actions.finish_undo(owner, action_id)
    return ActionOut.of(action)


async def finish_confirming(
    owner: str,
    action: Action,
    actions: ActionStore,
    planner: Planner,
    reminders: Reminders,
    add_ons: AddOns,
) -> Action:
    """Make the task or reminder of an action that is `confirming`; leave any other alone."""
    if action.status is not ActionStatus.CONFIRMING:
        return action
    await _make(owner, action, planner, reminders, add_ons)
    return await actions.finish(owner, action.id)


async def _remove(
    owner: str, action: Action, planner: Planner, reminders: Reminders, now: datetime
) -> None:
    if isinstance(action.details, TaskDetails):
        await planner.delete_task(owner, action.made_id, now)
        return
    # A completed reminder can't be cancelled, and has nothing left to take back.
    with suppress(InvalidTransitionError):
        await reminders.cancel(owner, action.made_id, now)


async def _make(
    owner: str, action: Action, planner: Planner, reminders: Reminders, add_ons: AddOns
) -> None:
    """Make the task or reminder, unless an earlier try already did."""
    details = action.details
    if isinstance(details, TaskDetails):
        own = None if details.importance is None else Importance(details.importance)
        earlier = await planner.get_task(owner, action.made_id)
        await planner.add_task(
            owner,
            NewTask(
                id=action.made_id,
                entry_id=action.entry_id,
                title=details.title,
                duration_minutes=details.duration_minutes,
                deadline=details.deadline,
                importance=await starting_importance(add_ons, owner, action.entry_id, own, earlier),
                activity=details.activity,
            ),
        )
    else:
        await reminders.make(
            owner,
            action.made_id,
            NewReminder(
                title=details.title,
                notes=details.notes,
                due_at=details.due_at,
                entry_id=action.entry_id,
            ),
        )


@contextmanager
def action_errors() -> Iterator[None]:
    """Turn domain errors into HTTP answers: unknown id is 404, a second answer is 409."""
    try:
        yield
    except ActionNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "action not found") from None
    except InvalidActionStepError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except ConfirmedDifferentlyError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "you already confirmed it with other details"
        ) from None
    except ActionIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different action"
        ) from None
    except SentenceNotInEntryError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "sentence is not in the entry's text"
        ) from None
