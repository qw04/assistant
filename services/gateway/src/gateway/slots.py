"""Running the code plugged into a slot, such as the one for planning days (ADR 0007, 0012)."""

from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from fastapi import HTTPException, status
from pydantic import BaseModel, ValidationError

log = structlog.get_logger()


async def ask[Inputs, Answer: BaseModel](
    plugged: Callable[[Inputs], Awaitable[object]],
    inputs: Inputs,
    shape: type[Answer],
    job: str,
    **logged: str,
) -> Answer:
    """What the code answers, once it has the right shape. `job` says what it is for."""
    try:
        answer = await plugged(inputs)
    except Exception:
        log.exception("slot.failed", job=job, **logged)
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, f"the {job} code failed") from None
    try:
        return shape.model_validate(answer)
    except ValidationError as exc:
        raise refused(
            [{"type": e["type"], "loc": ["body", *e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        ) from None


def refused(problems: list[dict[str, Any]]) -> HTTPException:
    """Every problem at once, in the form of a request body that doesn't fit its schema."""
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, problems)
