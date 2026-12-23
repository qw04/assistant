"""Keeping an image's file and its details in step when something fails between the two."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_database.testing import truncate
from assistant_journal.files import LocalFolder
from assistant_journal.image_store import ImageNotFoundError, ImageStore, NewImage
from assistant_journal.models import Base
from assistant_journal.store import EntryNotFoundError, JournalStore, NewEntry

NOW = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)
PNG = b"\x89PNG\r\n\x1a\n a screenshot"


def files_in(folder: Path) -> list[str]:
    return [file.name for file in folder.iterdir()]


class CrashError(Exception):
    pass


class CrashingFolder(LocalFolder):
    """Does what it is asked, then the process dies before anything else happens."""

    async def save(self, image_id: UUID, content: bytes) -> None:
        await super().save(image_id, content)
        raise CrashError

    async def delete(self, image_id: UUID) -> None:
        raise CrashError


@pytest.fixture
async def journal(engine: AsyncEngine) -> JournalStore:
    await truncate(engine, Base.metadata)
    return JournalStore(make_sessions(engine))


async def test_a_crash_after_storing_the_file_leaves_no_image_and_a_retry_adds_it(
    engine: AsyncEngine, journal: JournalStore, tmp_path: Path
) -> None:
    entry, _ = await journal.add("owner", NewEntry(uuid4(), "Recital day"), NOW)
    new = NewImage(uuid4(), PNG)
    crashing = ImageStore(make_sessions(engine), CrashingFolder(tmp_path))
    with pytest.raises(CrashError):
        await crashing.add("owner", entry.id, new, NOW)
    assert await journal.get("owner", entry.id) == entry

    images = ImageStore(make_sessions(engine), LocalFolder(tmp_path))
    image, is_new = await images.add("owner", entry.id, new, NOW)
    assert is_new
    assert await images.view("owner", entry.id, image.id) == (image, PNG)
    assert files_in(tmp_path) == [str(image.id)]


async def test_a_crash_while_removing_an_image_is_finished_by_a_retry(
    engine: AsyncEngine, journal: JournalStore, tmp_path: Path
) -> None:
    entry, _ = await journal.add("owner", NewEntry(uuid4(), "Recital day"), NOW)
    images = ImageStore(make_sessions(engine), LocalFolder(tmp_path))
    image, _ = await images.add("owner", entry.id, NewImage(uuid4(), PNG), NOW)

    crashing = ImageStore(make_sessions(engine), CrashingFolder(tmp_path))
    with pytest.raises(CrashError):
        await crashing.remove("owner", entry.id, image.id, NOW)
    with pytest.raises(ImageNotFoundError):
        await images.view("owner", entry.id, image.id)

    await images.remove("owner", entry.id, image.id, NOW)
    assert files_in(tmp_path) == []


async def test_images_belong_to_one_owner(
    engine: AsyncEngine, journal: JournalStore, tmp_path: Path
) -> None:
    entry, _ = await journal.add("owner", NewEntry(uuid4(), "Recital day"), NOW)
    images = ImageStore(make_sessions(engine), LocalFolder(tmp_path))
    image, _ = await images.add("owner", entry.id, NewImage(uuid4(), PNG), NOW)
    with pytest.raises(ImageNotFoundError):
        await images.view("someone else", entry.id, image.id)
    with pytest.raises(ImageNotFoundError):
        await images.remove("someone else", entry.id, image.id, NOW)
    with pytest.raises(EntryNotFoundError):
        await images.add("someone else", entry.id, NewImage(uuid4(), PNG), NOW)
