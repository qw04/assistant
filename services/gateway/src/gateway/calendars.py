from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_ical.fetching import MAX_CALENDAR_BYTES, CalendarLinkError
from assistant_ical.reading import UnreadableCalendar
from assistant_planner.calendars import (
    CalendarFile,
    CalendarIdConflictError,
    CalendarLink,
    CalendarNotFoundError,
    CalendarNotReplaceableError,
    CalendarStore,
    NewCalendar,
)
from gateway.auth import Owner
from gateway.schemas import CalendarLinkIn, CalendarName, CalendarOut
from gateway.settings import Settings

router = APIRouter(prefix="/calendars", tags=["calendars"])


def _calendars(request: Request) -> CalendarStore:
    store: CalendarStore = request.app.state.calendars
    return store


async def _uploaded(request: Request) -> bytes:
    """The request's body, given up on as soon as it is too big."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_CALENDAR_BYTES:
            raise HTTPException(
                status.HTTP_413_CONTENT_TOO_LARGE, "the calendar is too big to import"
            )
    return bytes(content)


Calendars = Annotated[CalendarStore, Depends(_calendars)]
_FILE_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {"text/calendar": {"schema": {"type": "string", "format": "binary"}}},
    }
}
_REPEAT: dict[int | str, dict[str, Any]] = {
    200: {"description": "This calendar was imported before; nothing is added"}
}
_UNREADABLE: dict[int | str, dict[str, Any]] = {
    422: {"description": "The calendar can't be read, and why. Nothing is saved"}
}
_TOO_BIG: dict[int | str, dict[str, Any]] = {413: {"description": "The file is too big"}}


@router.post("/link", status_code=status.HTTP_201_CREATED, responses=_REPEAT | _UNREADABLE)
async def import_link(
    body: CalendarLinkIn,
    owner: Owner,
    calendars: Calendars,
    request: Request,
    response: Response,
) -> CalendarOut:
    """Import a calendar from a link, and read it again every hour.

    It is read once before it is kept, so a link that doesn't work is refused, as
    is one that leads to a private network.
    """
    new = NewCalendar(body.id or uuid4(), body.name, CalendarLink(body.link.get_secret_value()))
    return await _import(new, owner, calendars, request, response)


@router.post(
    "/file",
    status_code=status.HTTP_201_CREATED,
    responses=_REPEAT | _UNREADABLE | _TOO_BIG,
    openapi_extra=_FILE_BODY,
)
async def import_file(
    name: CalendarName,
    owner: Owner,
    calendars: Calendars,
    request: Request,
    response: Response,
    id: UUID | None = None,
) -> CalendarOut:
    """Import an .ics file, sent as the request's body.

    Sending the same file again adds nothing. For a newer export of the same
    calendar, use `PUT /calendars/{calendar_id}/file`.
    """
    new = NewCalendar(id or uuid4(), name, CalendarFile(await _uploaded(request)))
    return await _import(new, owner, calendars, request, response)


@router.put(
    "/{calendar_id}/file",
    responses=_UNREADABLE
    | _TOO_BIG
    | {409: {"description": "The calendar was deleted, or comes from a link"}},
    openapi_extra=_FILE_BODY,
)
async def replace_file(
    calendar_id: UUID, owner: Owner, calendars: Calendars, request: Request
) -> CalendarOut:
    """Replace an imported file with a newer one. Its events are added, changed and removed."""
    content = await _uploaded(request)
    try:
        with _refusing_unreadable("body"):
            return CalendarOut.of(
                await calendars.replace_file(
                    owner, calendar_id, content, _zone(request), _now(request)
                )
            )
    except CalendarNotFoundError:
        raise _not_found() from None
    except CalendarNotReplaceableError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "only a calendar that came from a file can get a new file"
        ) from None


@router.get("")
async def list_calendars(owner: Owner, calendars: Calendars) -> list[CalendarOut]:
    """Your imported calendars. `failure` says if one has stopped working."""
    return [CalendarOut.of(calendar) for calendar in await calendars.list(owner)]


@router.get("/{calendar_id}")
async def get_calendar(calendar_id: UUID, owner: Owner, calendars: Calendars) -> CalendarOut:
    """One calendar. A deleted one is still returned, with `deleted_at` set."""
    calendar = await calendars.get(owner, calendar_id)
    if calendar is None:
        raise _not_found()
    return CalendarOut.of(calendar)


@router.delete("/{calendar_id}")
async def delete_calendar(
    calendar_id: UUID, owner: Owner, calendars: Calendars, request: Request
) -> CalendarOut:
    """Remove an imported calendar and its events from here. The original isn't touched.

    Its link or file is forgotten.
    """
    calendar = await calendars.delete(owner, calendar_id, _now(request))
    if calendar is None:
        raise _not_found()
    return CalendarOut.of(calendar)


async def _import(
    new: NewCalendar,
    owner: str,
    calendars: CalendarStore,
    request: Request,
    response: Response,
) -> CalendarOut:
    where = ("body", "link") if isinstance(new.origin, CalendarLink) else ("body",)
    try:
        with _refusing_unreadable(*where):
            calendar, created = await calendars.add(owner, new, _zone(request), _now(request))
    except CalendarIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different calendar"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/calendars/{calendar.id}"
    return CalendarOut.of(calendar)


@contextmanager
def _refusing_unreadable(*where: str) -> Iterator[None]:
    """Answer 422 with the reason, in the same shape as FastAPI's own validation errors."""
    try:
        yield
    except (CalendarLinkError, UnreadableCalendar) as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            [{"type": "calendar", "loc": where, "msg": str(error)}],
        ) from None


def _zone(request: Request) -> ZoneInfo:
    settings: Settings = request.app.state.settings
    return ZoneInfo(settings.owner_timezone)


def _now(request: Request) -> datetime:
    now: datetime = request.app.state.planner_clock()
    return now


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "calendar not found")
