from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status

from assistant_reminders.lifecycle import InvalidTransitionError, ReminderStatus
from assistant_reminders.store import (
    IdempotencyConflictError,
    NewReminder,
    ReminderNotFoundError,
    ReminderStore,
)
from gateway.auth import CurrentUser
from gateway.schemas import ReminderIn, ReminderOut, SnoozeIn
from gateway.settings import Settings

router = APIRouter(prefix="/reminders", tags=["reminders"])


def _store(request: Request) -> ReminderStore:
    store: ReminderStore = request.app.state.store
    return store


Store = Annotated[ReminderStore, Depends(_store)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same Idempotency-Key"}},
)
async def create_reminder(
    body: ReminderIn,
    user: CurrentUser,
    store: Store,
    request: Request,
    response: Response,
    idempotency_key: Annotated[str | None, Header(max_length=200)] = None,
) -> ReminderOut:
    settings: Settings = request.app.state.settings
    new = NewReminder(
        title=body.title,
        notes=body.notes,
        due_at=body.due_at,
        timezone=body.timezone or settings.owner_timezone,
    )
    try:
        reminder, created = await store.create(user, new, idempotency_key)
    except IdempotencyConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Idempotency-Key was already used for a different reminder"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/reminders/{reminder.id}"
    return ReminderOut.of(reminder)


@router.get("")
async def list_reminders(
    user: CurrentUser, store: Store, status: ReminderStatus | None = None
) -> list[ReminderOut]:
    return [ReminderOut.of(r) for r in await store.list(user, status)]


@router.get("/{reminder_id}")
async def get_reminder(reminder_id: UUID, user: CurrentUser, store: Store) -> ReminderOut:
    reminder = await store.get(user, reminder_id)
    if reminder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reminder not found")
    return ReminderOut.of(reminder)


@router.post("/{reminder_id}/complete")
async def complete_reminder(reminder_id: UUID, user: CurrentUser, store: Store) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(await store.complete(user, reminder_id))


@router.post("/{reminder_id}/cancel")
async def cancel_reminder(reminder_id: UUID, user: CurrentUser, store: Store) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(await store.cancel(user, reminder_id))


@router.post("/{reminder_id}/snooze")
async def snooze_reminder(
    reminder_id: UUID, body: SnoozeIn, user: CurrentUser, store: Store
) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(await store.snooze(user, reminder_id, body.until))


@contextmanager
def _domain_errors() -> Iterator[None]:
    """Turn domain errors into HTTP answers: unknown id is 404, a forbidden step is 409."""
    try:
        yield
    except ReminderNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reminder not found") from exc
    except InvalidTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
