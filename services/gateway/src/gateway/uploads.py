"""How big a request may be, and describing one whose body is a file."""

from typing import Any, Final

from fastapi import HTTPException, status
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from assistant_ical.fetching import MAX_CALENDAR_BYTES
from assistant_journal.images import MAX_IMAGE_BYTES

_MEGABYTE: Final = 1024**2
_USUAL = (_MEGABYTE, "the request is over 1 MB")
# By the last part of the address. Any other gets the usual limit.
_UPLOADS = {
    "images": (MAX_IMAGE_BYTES, f"the image is over {MAX_IMAGE_BYTES // _MEGABYTE} MB"),
    "file": (MAX_CALENDAR_BYTES, "the calendar is too big to import"),
}


class SizeLimit:
    """Answers 413 to a request that is too big, before its body is held in memory.

    FastAPI's own `max_body_size` isn't used: it lets an address that ignores its body do
    its work and then answers 413, and its answer doesn't say how big is too big.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        max_bytes, too_big = _UPLOADS.get(scope["path"].rpartition("/")[2], _USUAL)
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
