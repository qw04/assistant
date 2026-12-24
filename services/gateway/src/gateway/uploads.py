"""How big a request may be, and describing one whose body is a file."""

import re
from typing import Any, Final, NamedTuple

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from assistant_ical.fetching import MAX_CALENDAR_BYTES
from assistant_journal.images import MAX_IMAGE_BYTES

_MEGABYTE: Final = 1024**2
MAX_HEADER_BYTES: Final = 16 * 1024  # with the address; the server's own limit is less exact


class _Limit(NamedTuple):
    max_bytes: int
    too_big: str


_USUAL = _Limit(_MEGABYTE, "the request is over 1 MB")
_IMAGE = _Limit(MAX_IMAGE_BYTES, f"the image is over {MAX_IMAGE_BYTES // _MEGABYTE} MB")
_CALENDAR = _Limit(MAX_CALENDAR_BYTES, "the calendar is too big to import")
# Known before the address is looked up, because a body is read before the sign-in is checked.
_UPLOADS = (
    (re.compile(r"POST /entries/[^/]+/images"), _IMAGE),
    (re.compile(r"POST /calendars/file"), _CALENDAR),
    (re.compile(r"PUT /calendars/[^/]+/file"), _CALENDAR),
)


def _limit_of(scope: Scope) -> _Limit:
    address = f"{scope['method']} {scope['path']}"
    return next((limit for upload, limit in _UPLOADS if upload.fullmatch(address)), _USUAL)


class SizeLimit:
    """Answers 413 to a request that is too big, before its body is held in memory.

    FastAPI's own `max_body_size` isn't used: it lets an address that ignores its body do
    its work and then answers 413, and its answer doesn't say how big is too big. Here such
    an address answers 413 at once, or never reads a body that doesn't say its size.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        in_headers = sum(len(name) + len(value) for name, value in scope["headers"])
        if in_headers + len(scope["path"]) + len(scope["query_string"]) > MAX_HEADER_BYTES:
            answer = JSONResponse(
                {"detail": "the request's address and headers are over 16 KB"},
                status.HTTP_431_REQUEST_HEADER_FIELDS_TOO_LARGE,
            )
            await answer(scope, receive, send)
            return
        max_bytes, too_big = _limit_of(scope)
        if int(Headers(scope=scope).get("content-length", 0)) > max_bytes:
            answer = JSONResponse({"detail": too_big}, status.HTTP_413_CONTENT_TOO_LARGE)
            await answer(scope, receive, send)
            return
        received = 0

        async def receive_within_limit() -> Message:
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > max_bytes:  # it didn't say how big it is
                raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_big)
            return message

        await self._app(scope, receive_within_limit, send)


def file_body(*media_types: str) -> dict[str, Any]:
    """Describes such a body for the API docs."""
    schema = {"schema": {"type": "string", "format": "binary"}}
    return {"requestBody": {"required": True, "content": dict.fromkeys(media_types, schema)}}
