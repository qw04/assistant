"""Reading and writing journal entries."""

from collections import defaultdict
from collections.abc import Collection, Sequence, Set
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    FromClause,
    SQLColumnExpression,
    Uuid,
    all_,
    and_,
    any_,
    cast,
    delete,
    func,
    outerjoin,
    select,
    tuple_,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.add_ons import AddOn
from assistant_journal.categories import Category, by_name
from assistant_journal.images import Image
from assistant_journal.models import (
    AddOnValueRow,
    CategoryRow,
    ChangeCounterRow,
    EntryCategoryRow,
    EntryKind,
    EntryRow,
    ImageRow,
)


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
    categories: Sequence[Category]
    images: Sequence[Image]
    filed_by_owner: bool
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(
        cls, row: EntryRow, categories: Sequence[Category], images: Sequence[Image]
    ) -> Entry:
        return cls(
            id=row.id,
            kind=row.kind,
            text=row.text,
            text_version=row.text_version,
            categories=categories,
            images=images,
            filed_by_owner=row.filed_by_owner,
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


@dataclass(frozen=True)
class PickedEntries:
    """The entries with these ids, or with `leave_out` all the others."""

    ids: Collection[UUID]
    leave_out: bool = False


class EntryIdConflictError(Exception):
    """The id already belongs to a different entry."""


class EntryNotFoundError(Exception):
    pass


class EntryDeletedError(Exception):
    pass


class UnknownCategoryError(Exception):
    """A category isn't one of the owner's, or is deleted."""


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
                    filed_by_owner=False,
                    change_number=change,
                )
                .on_conflict_do_nothing(index_elements=["id"])
                .returning(EntryRow)
            )
            row = (await session.execute(stmt)).scalar_one_or_none()
            if row is not None:
                return await entry_of(session, row), True
            existing = await session.get_one(EntryRow, new.id)
            entry = await entry_of(session, existing)
            if existing.user_id != user_id or not entry.matches(new):
                raise EntryIdConflictError(new.id)
            return entry, False

    async def get(self, user_id: str, entry_id: UUID) -> Entry | None:
        """An entry, even a deleted one: its tasks still link to it."""
        async with self._sessions() as session:
            row = await _row(session, user_id, entry_id)
            return None if row is None else await entry_of(session, row)

    async def list(
        self,
        user_id: str,
        *,
        limit: int,
        before: UUID | None = None,
        since: datetime | None = None,
        until: datetime | None = None,
        include_quick: bool = False,
        category_id: UUID | None = None,
        without_category: bool = False,
        sort_by: AddOn[Any] | None = None,
        picked: PickedEntries | None = None,
    ) -> Sequence[Entry]:
        """Entries that aren't deleted, newest first.

        With `sort_by`, those that this add-on ranks highest come first, then the newest.
        Those it holds nothing for come last.

        `before` is the last entry of the page above, which may be deleted by now. The next
        page starts from where that entry is sorted now, not where it was.
        They were written from `since` up to but not at `until`. Quick entries are
        left out unless asked for, but a category shows everything filed in it.
        `without_category` leaves only entries that are in no category.
        `picked` limits it further, by what the journal doesn't know.
        """
        place: list[SQLColumnExpression[Any]] = [EntryRow.created_at, EntryRow.id]
        source: FromClause = EntryRow.__table__
        if sort_by is not None:
            held = and_(
                AddOnValueRow.entry_id == EntryRow.id,
                AddOnValueRow.add_on == sort_by.name,
                AddOnValueRow.deleted_at.is_(None),
            )
            source = outerjoin(EntryRow, AddOnValueRow, held)
            rank = func.coalesce(sort_by.rank(AddOnValueRow.value), 0)
            place = [AddOnValueRow.entry_id.is_not(None), rank, *place]
        stmt = (
            select(EntryRow)
            .select_from(source)
            .where(EntryRow.user_id == user_id, EntryRow.deleted_at.is_(None))
            .order_by(*(part.desc() for part in place))
            .limit(limit)
        )
        if since is not None:
            stmt = stmt.where(EntryRow.created_at >= since)
        if until is not None:
            stmt = stmt.where(EntryRow.created_at < until)
        if picked is not None:
            ids = cast([*picked.ids], ARRAY(Uuid))
            stmt = stmt.where(
                EntryRow.id != all_(ids) if picked.leave_out else EntryRow.id == any_(ids)
            )
        if without_category:
            filed_anywhere = (
                select(EntryCategoryRow.entry_id)
                .join(CategoryRow, CategoryRow.id == EntryCategoryRow.category_id)
                .where(
                    EntryCategoryRow.entry_id == EntryRow.id,
                    CategoryRow.deleted_at.is_(None),
                )
            )
            stmt = stmt.where(~filed_anywhere.exists())
        if not include_quick and category_id is None:
            stmt = stmt.where(EntryRow.kind != EntryKind.QUICK)
        async with self._sessions() as session:
            if before is not None:
                last = select(*place).select_from(source).where(EntryRow.id == before)
                found = (await session.execute(last.where(EntryRow.user_id == user_id))).first()
                if found is None:
                    raise EntryNotFoundError(before)
                stmt = stmt.where(tuple_(*place) < tuple_(*found))
            if category_id is not None:
                await _check_categories(session, user_id, {category_id})
                filed = select(EntryCategoryRow.entry_id).where(
                    EntryCategoryRow.category_id == category_id
                )
                stmt = stmt.where(EntryRow.id.in_(filed))
            return await _entries(session, (await session.scalars(stmt)).all())

    async def edit(self, user_id: str, entry_id: UUID, text: str) -> Entry:
        """Replace the text. A quick entry becomes a written one, so what was added shows."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await editable_row(session, user_id, entry_id)
            if row.text != text:
                row.text = text
                row.text_version += 1
                row.kind = EntryKind.WRITTEN
                row.change_number = change
            return await entry_of(session, row)

    async def file(self, user_id: str, entry_id: UUID, category_ids: Collection[UUID]) -> Entry:
        """Put an entry in exactly these categories. Readings then leave them alone."""
        wanted = set(category_ids)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await editable_row(session, user_id, entry_id)
            await _check_categories(session, user_id, wanted)
            await file_as_owner(session, row, wanted, change)
            return await entry_of(session, row)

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
            return await entry_of(session, row)


async def _row(session: AsyncSession, user_id: str, entry_id: UUID) -> EntryRow | None:
    row = await session.get(EntryRow, entry_id)
    return row if row is not None and row.user_id == user_id else None


async def editable_row(session: AsyncSession, user_id: str, entry_id: UUID) -> EntryRow:
    row = await _row(session, user_id, entry_id)
    if row is None:
        raise EntryNotFoundError(entry_id)
    if row.deleted_at is not None:
        raise EntryDeletedError(entry_id)
    return row


async def entry_of(session: AsyncSession, row: EntryRow) -> Entry:
    [entry] = await _entries(session, [row])
    return entry


async def file_as_owner(
    session: AsyncSession, row: EntryRow, wanted: Set[UUID], change: int
) -> None:
    """Set the categories because the owner said so, which readings then leave alone."""
    await set_categories(session, row, wanted, change)
    if not row.filed_by_owner:
        row.filed_by_owner = True
        row.change_number = change


async def set_categories(
    session: AsyncSession, row: EntryRow, wanted: Set[UUID], change: int
) -> None:
    """Put an entry in exactly these categories, which must be current ones of its owner."""
    filed = {category.id for category in (await entry_of(session, row)).categories}
    if filed == wanted:
        return
    await session.execute(
        delete(EntryCategoryRow).where(
            EntryCategoryRow.entry_id == row.id,
            EntryCategoryRow.category_id.in_(filed - wanted),
        )
    )
    session.add_all(
        EntryCategoryRow(entry_id=row.id, category_id=category_id) for category_id in wanted - filed
    )
    row.change_number = change
    await session.flush()


async def _entries(session: AsyncSession, rows: Sequence[EntryRow]) -> Sequence[Entry]:
    """The entries of these rows, with what is kept in other tables."""
    categories = defaultdict[UUID, list[CategoryRow]](list)
    for entry_id, category in await session.execute(
        select(EntryCategoryRow.entry_id, CategoryRow)
        .join(CategoryRow, CategoryRow.id == EntryCategoryRow.category_id)
        .where(
            EntryCategoryRow.entry_id.in_([row.id for row in rows]),
            CategoryRow.deleted_at.is_(None),
        )
    ):
        categories[entry_id].append(category)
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
    return [Entry.from_row(row, by_name(categories[row.id]), images[row.id]) for row in rows]


async def _check_categories(
    session: AsyncSession, user_id: str, category_ids: Collection[UUID]
) -> None:
    known = await session.scalars(
        select(CategoryRow.id).where(
            CategoryRow.id.in_(category_ids),
            CategoryRow.user_id == user_id,
            CategoryRow.deleted_at.is_(None),
        )
    )
    if unknown := set(category_ids) - set(known):
        raise UnknownCategoryError(unknown)
