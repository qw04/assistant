from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import JsonValue, ValidationError

from assistant_journal.add_on_store import AddOnStore
from assistant_journal.add_ons import AddOnOffError, UnknownAddOnError
from assistant_journal.priority import PRIORITY
from assistant_planner.lifecycle import Importance
from assistant_planner.repeating import RepeatingTask
from assistant_planner.store import Task
from gateway.auth import Owner
from gateway.journal import AddOns, Journal, entry_errors, get_entry
from gateway.schemas import AddOnOut, AddOnSwitchIn, EntryOut

router = APIRouter(tags=["journal"])

_REFUSED: dict[int | str, dict[str, Any]] = {
    409: {"description": "The add-on is turned off, or the entry is deleted"}
}


async def starting_importance(
    add_ons: AddOnStore,
    owner: str,
    entry_id: UUID,
    given: Importance | None,
    earlier: Task | RepeatingTask | None,
) -> Importance | None:
    """The importance a new task gets: the `given` one, or else its entry's priority.

    `earlier` is what the same request made before, if it is a retry. Its importance is
    used again, because the priority may have changed since. So a retry that leaves out an
    importance given the first time is accepted too.
    """
    if given is not None:
        return given
    if earlier is not None:
        return earlier.importance
    priority = await add_ons.value(owner, entry_id, PRIORITY)
    return None if priority is None else Importance(priority.level)


@router.get("/add-ons")
async def list_add_ons(owner: Owner, add_ons: AddOns) -> list[AddOnOut]:
    """The add-ons there are, and whether you have each one on."""
    return [AddOnOut.of(switch) for switch in await add_ons.list(owner)]


@router.put("/add-ons/{name}")
async def turn_add_on(name: str, body: AddOnSwitchIn, owner: Owner, add_ons: AddOns) -> AddOnOut:
    """Turn an add-on on or off. Off, it is as if it held nothing, but its data is kept."""
    with _add_on_errors():
        return AddOnOut.of(await add_ons.turn(owner, name, on=body.on))


@router.put("/entries/{entry_id}/add-ons/{name}", responses=_REFUSED)
async def set_add_on_fields(
    entry_id: UUID,
    name: str,
    body: Annotated[dict[str, JsonValue], Body(examples=[{"level": "high"}])],
    owner: Owner,
    journal: Journal,
    add_ons: AddOns,
) -> EntryOut:
    """Replace the fields one add-on gives an entry. The entry itself doesn't change.

    `priority` has one: `level`, which is `low`, `normal` or `high`.
    """
    with _add_on_errors(), entry_errors():
        await add_ons.set(owner, entry_id, name, body)
    return await get_entry(entry_id, owner, journal, add_ons)


@router.delete("/entries/{entry_id}/add-ons/{name}", responses=_REFUSED)
async def clear_add_on_fields(
    entry_id: UUID, name: str, owner: Owner, journal: Journal, add_ons: AddOns, request: Request
) -> EntryOut:
    """Remove the fields one add-on gives an entry, such as its priority."""
    clock: Callable[[], datetime] = request.app.state.planner_clock
    with _add_on_errors(), entry_errors():
        await add_ons.clear(owner, entry_id, name, clock())
    return await get_entry(entry_id, owner, journal, add_ons)


@contextmanager
def _add_on_errors() -> Iterator[None]:
    try:
        yield
    except UnknownAddOnError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "add-on not found") from None
    except AddOnOffError:
        raise HTTPException(status.HTTP_409_CONFLICT, "the add-on is turned off") from None
    except ValidationError as exc:
        raise RequestValidationError(
            [error | {"loc": ("body", *error["loc"])} for error in exc.errors(include_url=False)]
        ) from None
