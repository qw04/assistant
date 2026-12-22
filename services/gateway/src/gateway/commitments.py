from collections.abc import Callable
from datetime import datetime
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_planner.commitment_store import CommitmentIdConflictError, CommitmentStore
from assistant_planner.commitments import NewCommitment
from assistant_planner.rules import Span
from gateway.auth import Owner
from gateway.schemas import CommitmentIn, CommitmentOut
from gateway.settings import Settings

router = APIRouter(prefix="/commitments", tags=["commitments"])


def _commitments(request: Request) -> CommitmentStore:
    store: CommitmentStore = request.app.state.commitments
    return store


Commitments = Annotated[CommitmentStore, Depends(_commitments)]


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Repeat of an earlier create with the same id"}},
)
async def create_commitment(
    body: CommitmentIn,
    owner: Owner,
    commitments: Commitments,
    request: Request,
    response: Response,
) -> CommitmentOut:
    """Add something fixed that plans must work around, once or every week.

    No plan is changed. If it lands on a block, that day's plan says it is out
    of date and which block clashes.
    """
    settings: Settings = request.app.state.settings
    new = NewCommitment(
        id=body.id or uuid4(),
        title=body.title,
        span=Span(body.starts_at, body.ends_at),
        timezone=body.timezone or settings.owner_timezone,
        repeats=body.repeats,
    )
    try:
        commitment, created = await commitments.add(owner, new)
    except CommitmentIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different commitment"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/commitments/{commitment.id}"
    return CommitmentOut.of(commitment)


@router.get("")
async def list_commitments(owner: Owner, commitments: Commitments) -> list[CommitmentOut]:
    return [CommitmentOut.of(commitment) for commitment in await commitments.list(owner)]


@router.get("/{commitment_id}")
async def get_commitment(
    commitment_id: UUID, owner: Owner, commitments: Commitments
) -> CommitmentOut:
    """One commitment. A deleted one is still returned, with `deleted_at` set."""
    commitment = await commitments.get(owner, commitment_id)
    if commitment is None:
        raise _not_found()
    return CommitmentOut.of(commitment)


@router.delete("/{commitment_id}")
async def delete_commitment(
    commitment_id: UUID, owner: Owner, commitments: Commitments, request: Request
) -> CommitmentOut:
    """Delete a commitment and all its repeats, so plans can use its time.

    It is marked, not removed, and is no longer listed.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    commitment = await commitments.delete(owner, commitment_id, clock())
    if commitment is None:
        raise _not_found()
    return CommitmentOut.of(commitment)


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "commitment not found")
