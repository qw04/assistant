"""Turning add-ons on and off, and keeping their values."""

from collections import defaultdict
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from assistant_database.changes import next_change
from assistant_journal.add_ons import AddOn, AddOnOffError, AddOnSwitch, UnknownAddOnError
from assistant_journal.models import AddOnSwitchRow, AddOnValueRow, ChangeCounterRow
from assistant_journal.store import editable_row


class AddOnStore:
    """The add-ons there are, in the order they are listed, and the owner's values."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], add_ons: Sequence[AddOn[Any]]
    ) -> None:
        self._sessions = sessions
        self._add_ons = {add_on.name: add_on for add_on in add_ons}

    async def list(self, user_id: str) -> Sequence[AddOnSwitch]:
        async with self._sessions() as session:
            on = await self._names_on(session, user_id)
            return [AddOnSwitch(name, name in on) for name in self._add_ons]

    async def turn(self, user_id: str, name: str, *, on: bool) -> AddOnSwitch:
        """Turn an add-on on or off. Its values stay either way."""
        self._known(name)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            if on != (name in await self._names_on(session, user_id)):
                await session.merge(
                    AddOnSwitchRow(user_id=user_id, add_on=name, is_on=on, change_number=change)
                )
            return AddOnSwitch(name, on)

    async def turned_on(self, user_id: str, name: str) -> AddOn[Any]:
        """The add-on with this name, which must be on."""
        add_on = self._known(name)
        async with self._sessions() as session:
            await self._check_on(session, user_id, name)
        return add_on

    async def values(
        self, user_id: str, entry_ids: Collection[UUID]
    ) -> Mapping[UUID, Mapping[str, BaseModel]]:
        """What the add-ons that are on hold for each entry, by their names."""
        found = defaultdict[UUID, dict[str, BaseModel]](dict)
        async with self._sessions() as session:
            on = await self._names_on(session, user_id)
            for row in await session.scalars(
                select(AddOnValueRow)
                .where(
                    AddOnValueRow.user_id == user_id,
                    AddOnValueRow.entry_id.in_(entry_ids),
                    AddOnValueRow.add_on.in_(on),
                    AddOnValueRow.deleted_at.is_(None),
                )
                .order_by(AddOnValueRow.add_on)
            ):
                found[row.entry_id][row.add_on] = self._add_ons[row.add_on].fields.model_validate(
                    row.value
                )
        return found

    async def value[Fields: BaseModel](
        self, user_id: str, entry_id: UUID, add_on: AddOn[Fields]
    ) -> Fields | None:
        """What one add-on holds for an entry. None if nothing, or if it is off."""
        held = (await self.values(user_id, [entry_id])).get(entry_id, {}).get(add_on.name)
        return held if isinstance(held, add_on.fields) else None

    async def set(self, user_id: str, entry_id: UUID, name: str, fields: object) -> None:
        """Replace what one add-on holds for an entry.

        Raises pydantic's `ValidationError` if these aren't the add-on's fields.
        """
        value = self._known(name).fields.model_validate(fields).model_dump(mode="json")
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            await self._check_on(session, user_id, name)
            await editable_row(session, user_id, entry_id)
            row = await session.get(AddOnValueRow, (entry_id, name))
            if row is None or row.deleted_at is not None or row.value != value:
                await session.merge(
                    AddOnValueRow(
                        entry_id=entry_id,
                        add_on=name,
                        user_id=user_id,
                        value=value,
                        change_number=change,
                        deleted_at=None,
                    )
                )

    async def clear(self, user_id: str, entry_id: UUID, name: str, now: datetime) -> None:
        """Remove what one add-on holds for an entry, if anything."""
        self._known(name)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            await self._check_on(session, user_id, name)
            await editable_row(session, user_id, entry_id)
            row = await session.get(AddOnValueRow, (entry_id, name))
            if row is not None and row.deleted_at is None:
                row.deleted_at = now
                row.change_number = change

    def _known(self, name: str) -> AddOn[Any]:
        if name not in self._add_ons:
            raise UnknownAddOnError(name)
        return self._add_ons[name]

    async def _names_on(self, session: AsyncSession, user_id: str) -> Collection[str]:
        off = await session.scalars(
            select(AddOnSwitchRow.add_on).where(
                AddOnSwitchRow.user_id == user_id, AddOnSwitchRow.is_on.is_(False)
            )
        )
        return self._add_ons.keys() - set(off)

    async def _check_on(self, session: AsyncSession, user_id: str, name: str) -> None:
        if name not in await self._names_on(session, user_id):
            raise AddOnOffError(name)
