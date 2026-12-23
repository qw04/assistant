"""New categories that readings suggest. The owner's list only changes if they accept one."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.categories import NewCategory, current_categories, insert_category
from assistant_journal.lifecycle import SuggestionStatus, answer_suggestion
from assistant_journal.models import CategorySuggestionRow, ChangeCounterRow, EntryRow
from assistant_journal.store import editable_row, entry_of, set_categories


@dataclass(frozen=True)
class CategorySuggestion:
    id: UUID
    entry_id: UUID
    name: str
    status: SuggestionStatus
    category_id: UUID | None
    created_at: datetime
    change_number: int

    @classmethod
    def from_row(cls, row: CategorySuggestionRow) -> CategorySuggestion:
        return cls(
            id=row.id,
            entry_id=row.entry_id,
            name=row.name,
            status=row.status,
            category_id=row.category_id,
            created_at=row.created_at,
            change_number=row.change_number,
        )


class SuggestionNotFoundError(Exception):
    pass


class CategorySuggestionStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def waiting(self, user_id: str) -> Sequence[CategorySuggestion]:
        """Those the owner still has to answer, oldest first, except of deleted entries."""
        stmt = (
            select(CategorySuggestionRow)
            .join(EntryRow, EntryRow.id == CategorySuggestionRow.entry_id)
            .where(
                CategorySuggestionRow.user_id == user_id,
                CategorySuggestionRow.status == SuggestionStatus.WAITING,
                EntryRow.deleted_at.is_(None),
            )
            .order_by(CategorySuggestionRow.created_at, CategorySuggestionRow.id)
        )
        async with self._sessions() as session:
            return [CategorySuggestion.from_row(row) for row in await session.scalars(stmt)]

    async def accept(self, user_id: str, suggestion_id: UUID, now: datetime) -> CategorySuggestion:
        """Add the category to the owner's list, unless it is there by now, and file the entry."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, suggestion_id)
            before = row.status
            row.status = answer_suggestion(before, SuggestionStatus.ACCEPTED)
            if row.status is not before:
                entry = await editable_row(session, user_id, row.entry_id)
                row.category_id = await _category_named(session, user_id, row.name, now, change)
                filed = {category.id for category in (await entry_of(session, entry)).categories}
                await set_categories(session, entry, filed | {row.category_id}, change)
                entry.filed_by_owner = True
                entry.change_number = change
                row.change_number = change
            return CategorySuggestion.from_row(row)

    async def dismiss(self, user_id: str, suggestion_id: UUID) -> CategorySuggestion:
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _row(session, user_id, suggestion_id)
            before = row.status
            row.status = answer_suggestion(before, SuggestionStatus.DISMISSED)
            if row.status is not before:
                row.change_number = change
            return CategorySuggestion.from_row(row)


async def _category_named(
    session: AsyncSession, user_id: str, name: str, now: datetime, change: int
) -> UUID:
    for category in await current_categories(session, user_id):
        if category.name.casefold() == name.casefold():
            return category.id
    new = NewCategory(id=uuid4(), name=name)
    return (await insert_category(session, user_id, new, now, change)).id


async def _row(session: AsyncSession, user_id: str, suggestion_id: UUID) -> CategorySuggestionRow:
    row = await session.get(CategorySuggestionRow, suggestion_id)
    if row is None or row.user_id != user_id:
        raise SuggestionNotFoundError(suggestion_id)
    return row
