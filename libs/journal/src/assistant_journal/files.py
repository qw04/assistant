"""Where the files of images are kept. Their details are in the database."""

import asyncio
import os
from pathlib import Path
from typing import Protocol
from uuid import UUID


class ImageFiles(Protocol):
    """A place for files: a local folder now, S3 when the assistant is hosted.

    Every operation is safe to repeat.
    """

    async def save(self, image_id: UUID, content: bytes) -> None:
        """Keep a file, replacing any with this id. It is kept whole or not at all."""

    async def read(self, image_id: UUID) -> bytes | None:
        """The file, or None if there isn't one."""

    async def delete(self, image_id: UUID) -> None:
        """Remove the file, if there is one."""


class LocalFolder:
    def __init__(self, folder: Path) -> None:
        self._folder = folder

    async def save(self, image_id: UUID, content: bytes) -> None:
        await asyncio.to_thread(self._save, image_id, content)

    async def read(self, image_id: UUID) -> bytes | None:
        try:
            return await asyncio.to_thread(self._path(image_id).read_bytes)
        except FileNotFoundError:
            return None

    async def delete(self, image_id: UUID) -> None:
        await asyncio.to_thread(self._path(image_id).unlink, missing_ok=True)

    def _path(self, image_id: UUID) -> Path:
        return self._folder / str(image_id)

    def _save(self, image_id: UUID, content: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._path(image_id)
        part = path.with_suffix(".part")
        with part.open("wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        part.replace(path)
        # The new name is only certain to survive a power cut once the folder is synced too.
        folder = os.open(self._folder, os.O_RDONLY)
        try:
            os.fsync(folder)
        finally:
            os.close(folder)
