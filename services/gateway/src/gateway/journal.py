from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.store import EntryIdConflictError, JournalStore, NewEntry
from gateway.auth import Owner
from gateway.schemas import EntryIn, EntryOut

router = APIRouter(prefix="/entries", tags=["journal"])


def _journal(request: Request) -> JournalStore:
    store: JournalStore = request.app.state.journal
    return store


Journal = Annotated[JournalStore, Depends(_journal)]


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
