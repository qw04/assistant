"""Reading and writing journal entries."""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.images import Image
from assistant_journal.models import ChangeCounterRow, EntryKind, EntryRow, ImageRow


@dataclass(frozen=True)
class NewEntry:
    """`id` is chosen by the caller, so adding the same entry again is safe."""

    id: UUID
    text: str
    kind: EntryKind = EntryKind.WRITTEN


@dataclass(frozen=True)
class Entry:
    """`text_version` starts at 1 and goes up each time the text changes."""

    id: UUID
    kind: EntryKind
    text: str
    text_version: int
    images: Sequence[Image]
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: EntryRow, images: Sequence[Image]) -> Entry:
        return cls(
            id=row.id,
            kind=row.kind,
            text=row.text,
            text_version=row.text_version,
            images=images,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )

    def matches(self, new: NewEntry) -> bool:
        """Whether adding `new` would be a repeat of adding this entry.

        Its text can only tell until it is edited. Its kind can't: an image makes a
        quick entry a written one.
        """
        return self.text_version > 1 or self.text == new.text


class EntryIdConflictError(Exception):
    """The id already belongs to a different entry."""


class EntryNotFoundError(Exception):
    pass


class EntryDeletedError(Exception):
    pass


class JournalStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewEntry, now: datetime) -> tuple[Entry, bool]:
        """Add an entry. Returns it and whether it is new."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            stmt = (
                insert(EntryRow)
                .values(
                    id=new.id,
                    user_id=user_id,
                    kind=new.kind,
                    text=new.text,
                    text_version=1,
                    created_at=now,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(EntryRow)
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is not None:
                return await _entry(session, row), True
            existing = await session.get_one(EntryRow, new.id)
            entry = await _entry(session, existing)
            if existing.user_id != user_id or not entry.matches(new):
                raise EntryIdConflictError(new.id)
            return entry, False

    async def get(self, user_id: str, entry_id: UUID) -> Entry | None:
        """An entry, even a deleted one: its tasks still link to it."""
        async with self._sessions() as session:
            row = await _row(session, user_id, entry_id)
            return None if row is None else await _entry(session, row)

    async def list(
        self,
        user_id: str,
        *,
        limit: int,
        before: UUID | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        include_quick: bool = False,
    ) -> Sequence[Entry]:
        """Entries that aren't deleted, newest first.

        `before` is the last entry of the page above, which may be deleted by now.
        They were written from `since` up to but not at `until`.
        """
        place = tuple_(EntryRow.created_at, EntryRow.id)
        stmt = (
            select(EntryRow)
            .where(EntryRow.user_id == user_id, EntryRow.deleted_at.is_(None))
            .order_by(EntryRow.created_at.desc(), EntryRow.id.desc())
            .limit(limit)
        )
        if since is not None:
            stmt = stmt.where(EntryRow.created_at >= since)
        if until is not None:
            stmt = stmt.where(EntryRow.created_at < until)
        if not include_quick:
            stmt = stmt.where(EntryRow.kind != EntryKind.QUICK)
        async with self._sessions() as session:
            if before is not None:
                last = await _row(session, user_id, before)
                if last is None:
                    raise EntryNotFoundError(before)
                stmt = stmt.where(place < tuple_(last.created_at, last.id))
            return await _entries(session, (await session.scalars(stmt)).all())

    async def edit(self, user_id: str, entry_id: UUID, text: str) -> Entry:
        """Replace the text. A quick entry becomes a written one, so what was added shows."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, entry_id)
            if row is None:
                raise EntryNotFoundError(entry_id)
            if row.deleted_at is not None:
                raise EntryDeletedError(entry_id)
            if row.text != text:
                row.text = text
                row.text_version += 1
                row.kind = EntryKind.WRITTEN
                row.change_number = change
            return await _entry(session, row)

    async def delete(self, user_id: str, entry_id: UUID, now: datetime) -> Entry:
        """Mark an entry as deleted. Nothing that links to it changes."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, entry_id)
            if row is None:
                raise EntryNotFoundError(entry_id)
            if row.deleted_at is None:
                row.deleted_at = now
                row.change_number = change
            return await _entry(session, row)


async def _row(session: AsyncSession, user_id: str, entry_id: UUID) -> EntryRow | None:
    row = await session.get(EntryRow, entry_id)
    return row if row is not None and row.user_id == user_id else None


async def _entry(session: AsyncSession, row: EntryRow) -> Entry:
    [entry] = await _entries(session, [row])
    return entry


async def _entries(session: AsyncSession, rows: Sequence[EntryRow]) -> Sequence[Entry]:
    """The entries of these rows, with what is kept in other tables."""
    images = defaultdict[UUID, list[Image]](list)
    for image in await session.scalars(
        select(ImageRow)
        .where(
            ImageRow.entry_id.in_([row.id for row in rows if row.deleted_at is None]),
            ImageRow.deleted_at.is_(None),
        )
        .order_by(ImageRow.created_at, ImageRow.id)
    ):
        images[image.entry_id].append(Image.from_row(image))
    return [Entry.from_row(row, images[row.id]) for row in rows]
