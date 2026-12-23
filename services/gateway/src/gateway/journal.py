from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status

from assistant_journal.models import EntryKind
from assistant_journal.store import (
    EntryDeletedError,
    EntryIdConflictError,
    EntryNotFoundError,
    JournalStore,
    NewEntry,
    UnknownCategoryError,
)
from assistant_planner.rules import whole_day
from gateway.auth import Owner
from gateway.owner_settings import OwnerSettings
from gateway.progress import EntryFilter, EntryProgress, Progress
from gateway.schemas import EntryCategoriesIn, EntryEditIn, EntryIn, EntryOut

router = APIRouter(prefix="/entries", tags=["journal"])

# Fixed namespace so retrying a task finds the one-line entry made the first time.
_QUICK_ENTRY_NAMESPACE = UUID("0b0d5a3e-52c5-4d0e-9a53-3c1c6f6f3f0a")


def _journal(request: Request) -> JournalStore:
    store: JournalStore = request.app.state.journal
    return store


Journal = Annotated[JournalStore, Depends(_journal)]
# The first and last days have no midnight on one side in some time zones.
ListedDay = Annotated[date | None, Query(gt=date.min, lt=date(9999, 12, 1))]
_DELETED: dict[int | str, dict[str, Any]] = {409: {"description": "The entry is deleted"}}


async def entry_for(
    journal: JournalStore,
    owner: str,
    given: UUID | None,
    task_id: UUID,
    title: str,
    is_new: bool,
    now: datetime,
) -> UUID:
    """The entry a task comes from: the `given` one, or else a one-line entry with its title.

    Call this before saving the task. The id of a one-line entry comes from the task's
    id and title, so a retry after a crash between the two finishes the job without a
    second entry. If the task isn't new, only that id is worked out.
    """
    if given is None:
        entry_id = uuid5(_QUICK_ENTRY_NAMESPACE, f"{task_id}:{title}")
        if is_new:
            await journal.add(owner, NewEntry(entry_id, title, EntryKind.QUICK), now)
        return entry_id
    await check_entry(journal, owner, given, is_new)
    return given


async def check_entry(journal: JournalStore, owner: str, entry_id: UUID, is_new: bool) -> None:
    """Refuse an entry that isn't the owner's, or a deleted one for something new."""
    entry = await journal.get(owner, entry_id)
    if entry is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "entry_id is not one of your entries"
        )
    if is_new and entry.deleted_at is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "that entry is deleted")


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_entry(
    body: EntryIn, owner: Owner, journal: Journal, request: Request, response: Response
) -> EntryOut:
    try:
        new = NewEntry(id=body.id or uuid4(), text=body.text)
        entry, created = await journal.add(owner, new, _now(request))
    except EntryIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different entry"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/entries/{entry.id}"
    return EntryOut.of(entry)


@router.get("")
async def list_entries(
    owner: Owner,
    journal: Journal,
    settings: OwnerSettings,
    entry_progress: EntryProgress,
    first_day: ListedDay = None,
    last_day: ListedDay = None,
    category_id: Annotated[
        UUID | None, Query(description="Only entries in this category, quick ones included")
    ] = None,
    progress: Annotated[
        Progress | None,
        Query(
            description="Only entries that are `open`: an action waits for your answer, or a task"
            " or quick reminder is still open. Or `all_done`: something was completed and nothing"
            " is open. Or `nothing_to_do`: neither"
        ),
    ] = None,
    include_quick: Annotated[
        bool, Query(description="Also list the one-line entries made for tasks added directly")
    ] = False,
    before: Annotated[
        UUID | None, Query(description="For the next page, the id of the last entry you have")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[EntryOut]:
    """Your entries, newest first, a page at a time.

    `first_day` and `last_day` are days in your time zone, and both are included.
    """
    if first_day and last_day and last_day < first_day:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "last_day is before first_day")
    zone = (await settings.get(owner)).zone
    wanted = await entry_progress.entries_with(owner, progress) if progress else EntryFilter()
    try:
        entries = await journal.list(
            owner,
            limit=limit,
            before=before,
            since=whole_day(first_day, zone).start if first_day else None,
            until=whole_day(last_day, zone).end if last_day else None,
            include_quick=include_quick,
            category_id=category_id,
            among=wanted.among,
            not_among=wanted.not_among,
        )
    except EntryNotFoundError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "before is not one of your entries"
        ) from None
    except UnknownCategoryError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "category_id is not one of your categories"
        ) from None
    return [EntryOut.of(entry) for entry in entries]


@router.get("/{entry_id}")
async def get_entry(entry_id: UUID, owner: Owner, journal: Journal) -> EntryOut:
    entry = await journal.get(owner, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "entry not found")
    return EntryOut.of(entry)


@router.patch("/{entry_id}", responses=_DELETED)
async def edit_entry(entry_id: UUID, body: EntryEditIn, owner: Owner, journal: Journal) -> EntryOut:
    """Replace an entry's text. Its tasks stay as they are."""
    with entry_errors():
        return EntryOut.of(await journal.edit(owner, entry_id, body.text))


@router.put("/{entry_id}/categories", responses=_DELETED)
async def file_entry(
    entry_id: UUID, body: EntryCategoriesIn, owner: Owner, journal: Journal
) -> EntryOut:
    """Put an entry in exactly these categories, and take it out of any others."""
    try:
        with entry_errors():
            return EntryOut.of(await journal.file(owner, entry_id, body.category_ids))
    except UnknownCategoryError:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "category_ids has one that is not one of your categories",
        ) from None


@router.delete("/{entry_id}")
async def delete_entry(
    entry_id: UUID, owner: Owner, journal: Journal, request: Request
) -> EntryOut:
    """Delete an entry. It is marked, not removed, and is no longer listed.

    Its tasks stay, and it can still be read by its id.
    """
    with entry_errors():
        return EntryOut.of(await journal.delete(owner, entry_id, _now(request)))


@contextmanager
def entry_errors() -> Iterator[None]:
    """Turn domain errors about an entry into HTTP answers."""
    try:
        yield
    except EntryNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "entry not found") from None
    except EntryDeletedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the entry is deleted") from None


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()
