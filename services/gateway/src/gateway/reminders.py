from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status

from assistant_reminders.lifecycle import InvalidTransitionError, ReminderStatus
from assistant_reminders.store import (
    IdempotencyConflictError,
    NewReminder,
    ReminderNotFoundError,
    ReminderStore,
    SnoozeInPastError,
)
from gateway.auth import Owner
from gateway.journal import Journal, check_entry
from gateway.schemas import HistoryRecordOut, ReminderIn, ReminderOut, SnoozeIn, Storable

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
    owner: Owner,
    store: Store,
    journal: Journal,
    response: Response,
    idempotency_key: Annotated[Storable | None, Header(max_length=200)] = None,
) -> ReminderOut:
    if body.entry_id is not None:
        # A retry must work even if the entry was deleted after the first try.
        is_new = idempotency_key is None or await store.created_with(owner, idempotency_key) is None
        await check_entry(journal, owner, body.entry_id, is_new)
    new = NewReminder(
        title=body.title, notes=body.notes, due_at=body.due_at, entry_id=body.entry_id
    )
    try:
        reminder, created = await store.create(owner, new, idempotency_key)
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
    owner: Owner,
    store: Store,
    status_filter: Annotated[ReminderStatus | None, Query(alias="status")] = None,
) -> list[ReminderOut]:
    return [ReminderOut.of(r) for r in await store.list(owner, status_filter)]


@router.get("/{reminder_id}")
async def get_reminder(reminder_id: UUID, owner: Owner, store: Store) -> ReminderOut:
    reminder = await store.get(owner, reminder_id)
    if reminder is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reminder not found")
    return ReminderOut.of(reminder)


@router.get("/{reminder_id}/history")
async def get_reminder_history(
    reminder_id: UUID, owner: Owner, store: Store
) -> list[HistoryRecordOut]:
    """Everything that happened to a reminder, oldest first. Records can't be changed."""
    with _domain_errors():
        return [HistoryRecordOut.of(r) for r in await store.history(owner, reminder_id)]


@router.post("/{reminder_id}/complete")
async def complete_reminder(reminder_id: UUID, owner: Owner, store: Store) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(await store.complete(owner, reminder_id, now=datetime.now(UTC)))


@router.post("/{reminder_id}/cancel")
async def cancel_reminder(reminder_id: UUID, owner: Owner, store: Store) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(await store.cancel(owner, reminder_id, now=datetime.now(UTC)))


@router.post("/{reminder_id}/snooze")
async def snooze_reminder(
    reminder_id: UUID, body: SnoozeIn, owner: Owner, store: Store
) -> ReminderOut:
    with _domain_errors():
        return ReminderOut.of(
            await store.snooze(owner, reminder_id, body.until, now=datetime.now(UTC))
        )


@contextmanager
def _domain_errors() -> Iterator[None]:
    """Turn domain errors into HTTP answers: unknown id is 404, a forbidden step is 409."""
    try:
        yield
    except ReminderNotFoundError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "reminder not found") from exc
    except InvalidTransitionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except SnoozeInPastError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "until must be in the future"
        ) from exc
