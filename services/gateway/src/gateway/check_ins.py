from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from assistant_planner.check_in_store import CheckInStore
from assistant_planner.store import BlockNotFoundError, BlockNotPlannedError, BlockNotStartedError
from gateway.auth import Owner
from gateway.planner import Planner
from gateway.schemas import ActivityName, CheckInIn, CheckInOut, RealTimeOut

router = APIRouter(tags=["check-ins"])


def _check_ins(request: Request) -> CheckInStore:
    store: CheckInStore = request.app.state.check_ins
    return store


CheckIns = Annotated[CheckInStore, Depends(_check_ins)]

_TOO_SOON: dict[int | str, dict[str, Any]] = {
    409: {"description": "The block hasn't started, or is no longer in a day plan"},
}


@router.put("/blocks/{block_id}/check-in", responses=_TOO_SOON)
async def check_in(
    block_id: UUID, body: CheckInIn, owner: Owner, planner: Planner, request: Request
) -> CheckInOut:
    """Say what happened to a block, or correct what you said before.

    You can answer once the block has started. Nothing is moved, and its task
    stays open. If the block didn't start, or took so long that it ran into
    another, its day gets a new version that says it is out of date, until a new
    plan is submitted.
    Sending the same answer again changes nothing.
    """
    clock: Callable[[], datetime] = request.app.state.planner_clock
    with _block_errors():
        return CheckInOut.of(await planner.check_in(owner, block_id, body.to_answer(), clock()))


@router.get("/blocks/{block_id}/check-ins")
async def list_check_ins(block_id: UUID, owner: Owner, check_ins: CheckIns) -> list[CheckInOut]:
    """Every answer given for a block, oldest first. The last one counts."""
    with _block_errors():
        return [CheckInOut.of(answer) for answer in await check_ins.answers(owner, block_id)]


@router.get("/real-times")
async def list_real_times(
    activity: Annotated[ActivityName, Query()], owner: Owner, check_ins: CheckIns
) -> list[RealTimeOut]:
    """How long each block of an activity's tasks really took, oldest first.

    Upper and lower case count as the same activity. Blocks that didn't start
    or have no check-in aren't listed.
    """
    return [RealTimeOut.of(real) for real in await check_ins.real_times(owner, activity)]


@contextmanager
def _block_errors() -> Iterator[None]:
    try:
        yield
    except BlockNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "block not found") from None
    except BlockNotPlannedError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "the block is no longer in a day plan"
        ) from None
    except BlockNotStartedError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the block hasn't started yet") from None
