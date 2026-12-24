"""The owner's own list of categories, which entries are filed into."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.models import CategoryRow, ChangeCounterRow, EntryCategoryRow, EntryRow


@dataclass(frozen=True)
class NewCategory:
    """`id` is chosen by the caller, so adding the same category again is safe."""

    id: UUID
    name: str


@dataclass(frozen=True)
class Category:
    id: UUID
    name: str
    edited_at: datetime | None
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: CategoryRow) -> Category:
        return cls(
            id=row.id,
            name=row.name,
            edited_at=row.edited_at,
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )

    def matches(self, new: NewCategory) -> bool:
        """Whether adding `new` would be a repeat of adding this category.

        Its name can only tell until it is changed.
        """
        return self.edited_at is not None or self.name == new.name


class CategoryIdConflictError(Exception):
    """The id already belongs to a different category."""


class CategoryNameTakenError(Exception):
    def __init__(self, name: str) -> None:
        super().__init__(f"you already have a category called {name}")


class CategoryNotFoundError(Exception):
    pass


class CategoryDeletedError(Exception):
    pass


class CategoryStore:
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def add(self, user_id: str, new: NewCategory, now: datetime) -> tuple[Category, bool]:
        """Add a category. Returns it and whether it is new."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            existing = await session.get(CategoryRow, new.id)
            if existing is not None:
                category = Category.from_row(existing)
                if existing.user_id != user_id or not category.matches(new):
                    raise CategoryIdConflictError(new.id)
                return category, False
            await _refuse_taken_name(session, user_id, new.id, new.name)
            return Category.from_row(
                await insert_category(session, user_id, new, now, change)
            ), True

    async def get(self, user_id: str, category_id: UUID) -> Category:
        async with self._sessions() as session:
            return Category.from_row(await _category(session, user_id, category_id))

    async def list(self, user_id: str) -> Sequence[Category]:
        """Categories that aren't deleted, by name."""
        async with self._sessions() as session:
            return by_name(await current_categories(session, user_id))

    async def count_entries(self, user_id: str) -> Mapping[UUID, int]:
        """How many entries each category shows, quick ones included. Empty ones are left out."""
        stmt = (
            select(EntryCategoryRow.category_id, func.count())
            .join(EntryRow, EntryRow.id == EntryCategoryRow.entry_id)
            .where(EntryRow.user_id == user_id, EntryRow.deleted_at.is_(None))
            .group_by(EntryCategoryRow.category_id)
        )
        async with self._sessions() as session:
            return {category_id: count for category_id, count in await session.execute(stmt)}

    async def rename(self, user_id: str, category_id: UUID, name: str, now: datetime) -> Category:
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _category(session, user_id, category_id)
            if row.deleted_at is not None:
                raise CategoryDeletedError(category_id)
            if row.name != name:
                await _refuse_taken_name(session, user_id, category_id, name)
                row.name = name
                row.edited_at = now
                row.change_number = change
            return Category.from_row(row)

    async def delete(self, user_id: str, category_id: UUID, now: datetime) -> Category:
        """Mark a category as deleted. Its entries stay and are no longer shown in it."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _category(session, user_id, category_id)
            if row.deleted_at is None:
                row.deleted_at = now
                row.change_number = change
            return Category.from_row(row)


def by_name(rows: Sequence[CategoryRow]) -> Sequence[Category]:
    return [Category.from_row(row) for row in sorted(rows, key=lambda row: row.name.casefold())]


async def current_categories(session: AsyncSession, user_id: str) -> Sequence[CategoryRow]:
    rows = await session.scalars(
        select(CategoryRow).where(CategoryRow.user_id == user_id, CategoryRow.deleted_at.is_(None))
    )
    return rows.all()


async def insert_category(
    session: AsyncSession, user_id: str, new: NewCategory, now: datetime, change: int
) -> CategoryRow:
    """Add one whose id and name are known to be free."""
    row = CategoryRow(
        id=new.id, user_id=user_id, name=new.name, created_at=now, change_number=change
    )
    session.add(row)
    await session.flush()
    return row


async def _category(session: AsyncSession, user_id: str, category_id: UUID) -> CategoryRow:
    row = await session.get(CategoryRow, category_id)
    if row is None or row.user_id != user_id:
        raise CategoryNotFoundError(category_id)
    return row


async def _refuse_taken_name(
    session: AsyncSession, user_id: str, category_id: UUID, name: str
) -> None:
    """Capitals don't make a name different.

    Call this after taking a change number: that holds the owner's lock, so the
    name can't be taken before the transaction ends.
    """
    for row in await current_categories(session, user_id):
        if row.id != category_id and row.name.casefold() == name.casefold():
            raise CategoryNameTakenError(row.name)
