from datetime import datetime
from typing import Annotated, Any
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from assistant_journal.image_store import (
    ImageFileMissingError,
    ImageIdConflictError,
    ImageNotFoundError,
    ImageStore,
    NewImage,
    TooManyImagesError,
    UnsupportedImageError,
)
from assistant_journal.images import MAX_IMAGE_BYTES, MAX_IMAGES_PER_ENTRY
from assistant_journal.models import ImageFormat
from gateway.auth import Owner
from gateway.journal import entry_errors
from gateway.schemas import ImageOut
from gateway.uploads import file_body, read_upload

log = structlog.get_logger()

router = APIRouter(prefix="/entries/{entry_id}/images", tags=["journal"])


def _images(request: Request) -> ImageStore:
    store: ImageStore = request.app.state.images
    return store


Images = Annotated[ImageStore, Depends(_images)]
_MEDIA_TYPES = [image_format.media_type for image_format in ImageFormat]
_UNSUPPORTED = "the file is not a JPEG, PNG, WebP or HEIC image"
_TOO_BIG = f"the image is over {MAX_IMAGE_BYTES // 1024**2} MB"
_UPLOAD_ANSWERS: dict[int | str, dict[str, Any]] = {
    200: {
        "model": ImageOut,
        "description": "Repeat of an earlier upload with the same id; nothing is added",
    },
    409: {"description": "The entry is deleted or has too many images, or the id is taken"},
    413: {"description": "The image is too big"},
    415: {"description": _UNSUPPORTED},
}
_IMAGE_FILE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The image, as it was uploaded",
        "content": file_body(*_MEDIA_TYPES)["requestBody"]["content"],
    }
}


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses=_UPLOAD_ANSWERS,
    openapi_extra=file_body(*_MEDIA_TYPES),
)
async def add_image(
    entry_id: UUID,
    owner: Owner,
    images: Images,
    request: Request,
    response: Response,
    id: UUID | None = None,
) -> ImageOut:
    """Add an image to an entry, sent as the request's body.

    Send your own `id` to make retries safe. The format is told from the content,
    whatever the request says it is.
    """
    content = await read_upload(request, MAX_IMAGE_BYTES, _TOO_BIG)
    try:
        with entry_errors():
            image, created = await images.add(
                owner, entry_id, NewImage(id or uuid4(), content), _now(request)
            )
    except UnsupportedImageError:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, _UNSUPPORTED) from None
    except TooManyImagesError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"an entry can have at most {MAX_IMAGES_PER_ENTRY} images"
        ) from None
    except ImageIdConflictError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "id was already used for a different image"
        ) from None
    if not created:
        response.status_code = status.HTTP_200_OK
    response.headers["Location"] = f"/entries/{entry_id}/images/{image.id}"
    return ImageOut.of(image)


@router.get("/{image_id}", response_class=Response, responses=_IMAGE_FILE)
async def view_image(entry_id: UUID, image_id: UUID, owner: Owner, images: Images) -> Response:
    """The image itself. One that was removed, or whose entry is deleted, is not found."""
    try:
        image, content = await images.view(owner, entry_id, image_id)
    except ImageNotFoundError:
        raise _not_found() from None
    except ImageFileMissingError:
        log.error("journal.image_file_missing", image_id=str(image_id))
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the image's file is missing") from None
    return Response(
        content,
        media_type=image.format.media_type,
        # A browser must not guess another type, nor keep a copy that outlives the image.
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"},
    )


@router.delete("/{image_id}")
async def remove_image(
    entry_id: UUID, image_id: UUID, owner: Owner, images: Images, request: Request
) -> ImageOut:
    """Remove an image for good. Its file is deleted, even if its entry already is."""
    try:
        return ImageOut.of(await images.remove(owner, entry_id, image_id, _now(request)))
    except ImageNotFoundError:
        raise _not_found() from None


def _now(request: Request) -> datetime:
    now: datetime = request.app.state.planner_clock()
    return now


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, "image not found")
