"""Adding images to entries, viewing them and removing them.

An image is there once its details are saved, so its file is saved first and removed
last. A crash between the two can leave a file nobody sees, never an image without a
file. Repeating the request finishes the job; for an upload, with the same id.
"""

from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.files import ImageFiles
from assistant_journal.images import MAX_IMAGES_PER_ENTRY, Image, image_format
from assistant_journal.models import ChangeCounterRow, EntryKind, EntryRow, ImageRow
from assistant_journal.store import EntryDeletedError, EntryNotFoundError


@dataclass(frozen=True)
class NewImage:
    """`id` is chosen by the caller, so adding the same image again is safe."""

    id: UUID
    content: bytes


class UnsupportedImageError(Exception):
    """The content isn't in an accepted format."""


class TooManyImagesError(Exception):
    pass


class ImageIdConflictError(Exception):
    """The id already belongs to a different image."""


class ImageNotFoundError(Exception):
    """The entry has no such image, or it was removed, or the entry is deleted."""


class ImageFileMissingError(Exception):
    """The image's details are there but its file isn't."""


class ImageStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], files: ImageFiles) -> None:
        self._sessions = sessions
        self._files = files

    async def add(
        self, user_id: str, entry_id: UUID, new: NewImage, now: datetime
    ) -> tuple[Image, bool]:
        """Add an image to an entry. Returns it and whether it is new.

        A quick entry becomes a written one, so the image shows in the journal. Adding
        an image again also puts back its file, should that have been lost.
        """
        found_format = image_format(new.content)
        if found_format is None:
            raise UnsupportedImageError
        digest = sha256(new.content).hexdigest()
        async with self._sessions.begin() as session:
            # Holds the owner's lock, so two uploads can't both take the last place.
            change = await next_change(session, ChangeCounterRow, user_id)
            entry = await session.get(EntryRow, entry_id)
            if entry is None or entry.user_id != user_id:
                raise EntryNotFoundError(entry_id)
            existing = await session.get(ImageRow, new.id)
            if existing is not None:
                if (existing.entry_id, existing.sha256) != (entry_id, digest):
                    raise ImageIdConflictError(new.id)
                if existing.deleted_at is None:
                    await self._files.save(new.id, new.content)
                return Image.from_row(existing), False
            if entry.deleted_at is not None:
                raise EntryDeletedError(entry_id)
            count = await session.scalar(
                select(func.count()).where(
                    ImageRow.entry_id == entry_id, ImageRow.deleted_at.is_(None)
                )
            )
            if count is not None and count >= MAX_IMAGES_PER_ENTRY:
                raise TooManyImagesError
            row = ImageRow(
                id=new.id,
                entry_id=entry_id,
                format=found_format,
                size_bytes=len(new.content),
                sha256=digest,
                created_at=now,
            )
            session.add(row)
            entry.kind = EntryKind.WRITTEN
            entry.change_number = change
            await session.flush()
            await self._files.save(new.id, new.content)
            return Image.from_row(row), True

    async def view(self, user_id: str, entry_id: UUID, image_id: UUID) -> tuple[Image, bytes]:
        async with self._sessions() as session:
            row = await _row(session, user_id, entry_id, image_id)
            entry = await session.get_one(EntryRow, entry_id)
            if row.deleted_at is not None or entry.deleted_at is not None:
                raise ImageNotFoundError(image_id)
            image = Image.from_row(row)
        content = await self._files.read(image_id)
        if content is None:
            raise ImageFileMissingError(image_id)
        return image, content

    async def remove(self, user_id: str, entry_id: UUID, image_id: UUID, now: datetime) -> Image:
        """Remove an image for good: its details are marked and its file is deleted."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, entry_id, image_id)
            if row.deleted_at is None:
                row.deleted_at = now
                entry = await session.get_one(EntryRow, entry_id)
                entry.change_number = change
            image = Image.from_row(row)
        await self._files.delete(image_id)
        return image


async def _row(session: AsyncSession, user_id: str, entry_id: UUID, image_id: UUID) -> ImageRow:
    row = await session.scalar(
        select(ImageRow)
        .join(EntryRow, EntryRow.id == ImageRow.entry_id)
        .where(ImageRow.id == image_id, EntryRow.id == entry_id, EntryRow.user_id == user_id)
    )
    if row is None:
        raise ImageNotFoundError(image_id)
    return row
