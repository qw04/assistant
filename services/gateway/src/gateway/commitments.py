from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Request, Response, status

from assistant_planner.commitment_store import (
    CommitmentDeletedError,
    CommitmentIdConflictError,
    CommitmentNotFoundError,
    CommitmentStore,
    ImportedCommitmentError,
)
from assistant_planner.commitments import InvalidCommitmentError, NewCommitment
from assistant_planner.rules import Span
from gateway.auth import Owner
from gateway.schemas import CommitmentEditIn, CommitmentIn, CommitmentOut

router = APIRouter(prefix="/commitments", tags=["commitments"])


def _commitments(request: Request) -> CommitmentStore:
    store: CommitmentStore = request.app.state.commitments
    return store


Commitments = Annotated[CommitmentStore, Depends(_commitments)]
# The years that a commitment can be added in.
SkippedDay = Annotated[
    date,
    Path(
        ge=date(1970, 1, 1),
        lt=date(2200, 1, 1),
        description="The day it starts, on the clock in the commitment's `timezone`",
    ),
]
_REFUSALS: dict[int | str, dict[str, Any]] = {
    409: {"description": "It was deleted, or it is imported and changes only in its own calendar"},
    422: {"description": "A value is wrong, or they make no sense together. Nothing is saved"},
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={
        200: {
            "model": CommitmentOut,
            "description": "Repeat of an earlier create with the same id",
        }
    },
)
async def create_commitment(
    body: CommitmentIn,
    owner: Owner,
    commitments: Commitments,
    response: Response,
) -> CommitmentOut:
    """Add something fixed that plans must work around, once or every week.

    No plan is changed. If it lands on a block, that day's plan says it is out
    of date and which block clashes.
    """
    new = NewCommitment(
        id=body.id or uuid4(),
        title=body.title,
        span=Span(body.starts_at, body.ends_at),
        repeats=body.repeats,
        last_day=body.last_day,
    )
    with _commitment_errors("body"):
        commitment, created = await commitments.add(owner, new)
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


@router.patch("/{commitment_id}", responses=_REFUSALS)
async def edit_commitment(
    commitment_id: UUID,
    body: CommitmentEditIn,
    owner: Owner,
    commitments: Commitments,
    request: Request,
) -> CommitmentOut:
    """Change a commitment's title, times, weekly repeat or last day.

    This changes every week, past ones included. If the weekday changes, a skipped
    week stays skipped, but the last day stays the date it is. No plan is changed: a day whose
    block it now overlaps says that it is out of date, until they no longer overlap.
    """
    with _commitment_errors("body"):
        return CommitmentOut.of(
            await commitments.edit(owner, commitment_id, body.to_edit(), _now(request))
        )


@router.put("/{commitment_id}/skipped-days/{day}", responses=_REFUSALS)
async def skip_week(
    commitment_id: UUID, day: SkippedDay, owner: Owner, commitments: Commitments
) -> CommitmentOut:
    """Leave out one week of a weekly commitment, so plans can use its time.

    The other weeks stay as they are. To move a single week, skip it and add a one-off.
    """
    with _commitment_errors("path", "day"):
        return CommitmentOut.of(await commitments.skip(owner, commitment_id, day))


@router.delete("/{commitment_id}/skipped-days/{day}", responses=_REFUSALS)
async def undo_skipped_week(
    commitment_id: UUID, day: SkippedDay, owner: Owner, commitments: Commitments
) -> CommitmentOut:
    """Bring a skipped week back. If that day isn't skipped, nothing changes."""
    with _commitment_errors("path", "day"):
        return CommitmentOut.of(await commitments.undo_skip(owner, commitment_id, day))


@router.delete("/{commitment_id}")
async def delete_commitment(
    commitment_id: UUID, owner: Owner, commitments: Commitments, request: Request
) -> CommitmentOut:
    """Delete a commitment and all its repeats, so plans can use its time.

    It is marked, not removed, and is no longer listed.
    """
    commitment = await commitments.delete(owner, commitment_id, _now(request))
    if commitment is None:
        raise _not_found()
    return CommitmentOut.of(commitment)


@contextmanager
def _commitment_errors(*loc: str) -> Iterator[None]:
    """Turn domain errors into HTTP answers. `loc` is where a wrong value was sent."""
    try:
        yield
    except CommitmentIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different commitment"
        ) from None
    except CommitmentNotFoundError:
        raise _not_found() from None
    except CommitmentDeletedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the commitment was deleted") from None
    except ImportedCommitmentError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "it is imported, so change it in its own calendar"
        ) from None
    except InvalidCommitmentError as exc:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            [{"type": "commitment", "loc": list(loc), "msg": str(exc)}],
        ) from None


def _now(request: Request) -> datetime:
    clock: Callable[[], datetime] = request.app.state.planner_clock
    return clock()


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "commitment not found")
