"""Reading a file sent as a request's body."""

from typing import Any

from fastapi import HTTPException, Request, status


async def read_upload(request: Request, max_bytes: int, too_big: str) -> bytes:
    """The request's body, given up on with the answer `too_big` as soon as it is."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > max_bytes:
            raise HTTPException(status.HTTP_413_CONTENT_TOO_LARGE, too_big)
    return bytes(content)


def file_body(*media_types: str) -> dict[str, Any]:
    """Describes such a body for the API docs."""
    schema = {"schema": {"type": "string", "format": "binary"}}
    return {"requestBody": {"required": True, "content": dict.fromkeys(media_types, schema)}}
