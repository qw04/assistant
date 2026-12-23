"""What counts as an image, and how big and how many they can be."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from assistant_journal.models import ImageFormat, ImageRow

MAX_IMAGE_BYTES = 20 * 1024 * 1024  # the gateway stops reading an upload past this
MAX_IMAGES_PER_ENTRY = 20

# HEIC is one use of a container that video and AVIF use too. These brands say it holds HEIC.
_HEIC_BRANDS = {b"heic", b"heix", b"heim", b"heis"}
_MAX_BRANDS_BYTES = 256  # real lists are far shorter; the file's own word can't be trusted


@dataclass(frozen=True)
class Image:
    """An image's details. Its file is kept separately."""

    id: UUID
    format: ImageFormat
    size_bytes: int
    created_at: datetime
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: ImageRow) -> Image:
        return cls(
            id=row.id,
            format=row.format,
            size_bytes=row.size_bytes,
            created_at=row.created_at,
            deleted_at=row.deleted_at,
        )


def image_format(content: bytes) -> ImageFormat | None:
    """Tell the format from the first bytes. None if it isn't an accepted one."""
    if content.startswith(b"\xff\xd8\xff"):
        return ImageFormat.JPEG
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return ImageFormat.PNG
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return ImageFormat.WEBP
    if content[4:8] == b"ftyp" and _HEIC_BRANDS & _brands(content):
        return ImageFormat.HEIC
    return None


def _brands(content: bytes) -> set[bytes]:
    """The main brand, and the compatible ones that fill the rest of the first box."""
    end = min(int.from_bytes(content[:4]), len(content), _MAX_BRANDS_BYTES)
    return {content[8:12], *(content[at : at + 4] for at in range(16, end, 4))}
