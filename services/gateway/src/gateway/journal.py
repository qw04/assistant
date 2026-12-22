from typing import Annotated
from uuid import UUID, uuid4, uuid5

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.store import EntryIdConflictError, JournalStore, NewEntry
from gateway.auth import Owner
from gateway.schemas import EntryIn, EntryOut

router = APIRouter(prefix="/entries", tags=["journal"])

# Fixed namespace so retrying a task finds the one-line entry made the first time.
_QUICK_ENTRY_NAMESPACE = UUID("0b0d5a3e-52c5-4d0e-9a53-3c1c6f6f3f0a")


def _journal(request: Request) -> JournalStore:
    store: JournalStore = request.app.state.journal
    return store


Journal = Annotated[JournalStore, Depends(_journal)]


async def entry_for(
    journal: JournalStore, owner: str, given: UUID | None, task_id: UUID, title: str, is_new: bool
) -> UUID:
    """The entry a task comes from: the `given` one, or else a one-line entry with its title.

    Call this before saving the task. The id of a one-line entry comes from the task's
    id and title, so a retry after a crash between the two finishes the job without a
    second entry. If the task isn't new, only that id is worked out.
    """
    if given is None:
        entry_id = uuid5(_QUICK_ENTRY_NAMESPACE, f"{task_id}:{title}")
        if is_new:
            await journal.add(owner, NewEntry(id=entry_id, text=title))
        return entry_id
    if await journal.get(owner, given) is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "entry_id is not one of your entries"
        )
    return given


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_entry(
    body: EntryIn, owner: Owner, journal: Journal, response: Response
) -> EntryOut:
    try:
        entry, created = await journal.add(owner, NewEntry(id=body.id or uuid4(), text=body.text))
    except EntryIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different entry"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/entries/{entry.id}"
    return EntryOut.of(entry)


@router.get("/{entry_id}")
async def get_entry(entry_id: UUID, owner: Owner, journal: Journal) -> EntryOut:
    entry = await journal.get(owner, entry_id)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "entry not found")
    return EntryOut.of(entry)
