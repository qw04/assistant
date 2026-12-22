"""Reading and writing journal entries."""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.models import ChangeCounterRow, EntryRow


@dataclass(frozen=True)
class NewEntry:
    """`id` is chosen by the caller, so adding the same entry again is safe."""

    id: UUID
    text: str


@dataclass(frozen=True)
class Entry:
    id: UUID
    text: str
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: EntryRow) -> Entry:
        return cls(
            id=row.id,
            text=row.text,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )


class EntryIdConflictError(Exception):
    """The id already belongs to a different entry."""


class JournalStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewEntry) -> tuple[Entry, bool]:
        """Add an entry. Returns it and whether it is new."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            stmt = (
                insert(EntryRow)
                .values(id=new.id, user_id=user_id, text=new.text, change_number=change)
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(EntryRow)
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is not None:
                return Entry.from_row(row), True
            existing = await session.get_one(EntryRow, new.id)
            if (existing.user_id, existing.text) != (user_id, new.text):
                raise EntryIdConflictError(new.id)
            return Entry.from_row(existing), False

    async def get(self, user_id: str, entry_id: UUID) -> Entry | None:
        async with self._sessions() as session:
            row = await session.get(EntryRow, entry_id)
            if row is None or row.user_id != user_id:
                return None
            return Entry.from_row(row)
