"""Calendars the owner imports, from a file or from a link that is read again every hour.

`read_calendar` works out when each event happens, and those times are kept as
they are for a year ahead. Reading a calendar again brings the kept events into
line with it, and moves the year along. Nothing is ever sent back to the calendar.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import undefer

from assistant_database.changes import next_change
from assistant_ical.fetching import CalendarLinkError, fetch_calendar
from assistant_ical.limits import read_calendar_within
from assistant_ical.reading import AllDay, CalendarEvent, CalendarReading, UnreadableCalendar
from assistant_planner.commitments import CalendarSource
from assistant_planner.models import CalendarEventRow, CalendarRow, ChangeCounterRow
from assistant_planner.rules import whole_day
from assistant_planner.settings import current_settings

READ_EVERY = timedelta(hours=1)
READ_AHEAD = timedelta(days=366)
READING_LIMIT_SECONDS = 30.0
MAX_TITLE = 200

type FetchCalendar = Callable[[str], Awaitable[bytes]]


@dataclass(frozen=True)
class CalendarFile:
    content: bytes = field(repr=False)


@dataclass(frozen=True)
class CalendarLink:
    """Works like a password, so it is left out when this is printed."""

    address: str = field(repr=False)


@dataclass(frozen=True)
class NewCalendar:
    """`id` is chosen by the caller."""

    id: UUID
    name: str
    origin: CalendarFile | CalendarLink


@dataclass(frozen=True)
class UnreadableEvent:
    title: str
    reason: str


@dataclass(frozen=True)
class Calendar:
    """An imported calendar, without its link, which works like a password.

    `checked_at` is the last time it was read or tried, and `read_at` the last
    time that worked. They differ while `failure` says why it didn't.
    """

    id: UUID
    name: str
    source: CalendarSource
    checked_at: datetime
    read_at: datetime
    read_until: date
    failure: str | None
    unreadable: Sequence[UnreadableEvent]
    created_at: datetime
    change_number: int
    deleted_at: datetime | None

    @classmethod
    def from_row(cls, row: CalendarRow) -> Calendar:
        return cls(
            id=row.id,
            name=row.name,
            source=row.source,
            checked_at=row.checked_at,
            read_at=row.read_at,
            read_until=row.read_until,
            failure=row.failure,
            unreadable=[UnreadableEvent(e["title"], e["reason"]) for e in row.unreadable],
            created_at=row.created_at,
            change_number=row.change_number,
            deleted_at=row.deleted_at,
        )


@dataclass(frozen=True)
class DueCalendar:
    """A calendar to read again, as it was when `change_number` was its latest change."""

    id: UUID
    user_id: str
    change_number: int
    origin: CalendarFile | CalendarLink


class CalendarIdConflictError(Exception):
    """The id already belongs to a different calendar."""


class CalendarNotFoundError(Exception):
    pass


class CalendarNotReplaceableError(Exception):
    """It was deleted, or it comes from a link, so a new file can't replace it."""


class CalendarStore:
    """Raises CalendarLinkError or UnreadableCalendar when a calendar can't be read."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], fetch: FetchCalendar = fetch_calendar
    ) -> None:
        self._sessions = sessions
        self._fetch = fetch

    async def add(self, user_id: str, new: NewCalendar, now: datetime) -> tuple[Calendar, bool]:
        """Read a calendar and keep it. Returns it and whether it is new.

        The same file or link again gives the calendar that is already there. One
        that can't be read isn't kept.
        """
        async with self._sessions() as session:
            if (row := await _with_origin(session, user_id, new.origin)) is not None:
                return Calendar.from_row(row), False
            zone = (await current_settings(session, user_id)).zone
        reading = await self._read(new.origin, zone, now)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            if (row := await _with_origin(session, user_id, new.origin)) is not None:
                return Calendar.from_row(row), False
            if await session.get(CalendarRow, new.id) is not None:
                raise CalendarIdConflictError(new.id)
            row = CalendarRow(
                id=new.id,
                user_id=user_id,
                name=new.name,
                created_at=now,
                deleted_at=None,
            )
            match new.origin:
                case CalendarFile(content):
                    row.source, row.link, row.content = CalendarSource.FILE, None, content
                case CalendarLink(address):
                    row.source, row.link, row.content = CalendarSource.LINK, address, None
            session.add(row)
            await _keep(session, row, reading, zone, now, change)
            return Calendar.from_row(row), True

    async def replace_file(
        self, user_id: str, calendar_id: UUID, content: bytes, now: datetime
    ) -> Calendar:
        """Bring a calendar into line with a newer file. If that can't be read, nothing changes."""
        async with self._sessions() as session:
            await _replaceable(session, user_id, calendar_id)
            zone = (await current_settings(session, user_id)).zone
        reading = await self._read(CalendarFile(content), zone, now)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _replaceable(session, user_id, calendar_id)
            row.content = content
            await _keep(session, row, reading, zone, now, change)
            return Calendar.from_row(row)

    async def get(self, user_id: str, calendar_id: UUID) -> Calendar | None:
        """The calendar, even if it was deleted."""
        async with self._sessions() as session:
            row = await _find(session, user_id, calendar_id)
            return None if row is None else Calendar.from_row(row)

    async def list(self, user_id: str) -> Sequence[Calendar]:
        """Every calendar that isn't deleted, oldest first."""
        async with self._sessions() as session:
            rows = await session.scalars(
                select(CalendarRow)
                .where(CalendarRow.user_id == user_id, CalendarRow.deleted_at.is_(None))
                .order_by(CalendarRow.created_at, CalendarRow.id)
            )
            return [Calendar.from_row(row) for row in rows]

    async def delete(self, user_id: str, calendar_id: UUID, now: datetime) -> Calendar | None:
        """Mark a calendar and its events as deleted, and forget its link or file."""
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _find(session, user_id, calendar_id)
            if row is None:
                return None
            if row.deleted_at is None:
                row.link = row.content = None
                row.deleted_at = now
                row.change_number = change
                await session.execute(
                    update(CalendarEventRow)
                    .where(
                        CalendarEventRow.calendar_id == row.id,
                        CalendarEventRow.deleted_at.is_(None),
                    )
                    .values(deleted_at=now, change_number=change)
                )
            return Calendar.from_row(row)

    async def due(self, user_id: str, now: datetime) -> Sequence[DueCalendar]:
        """The calendars last read or tried an hour ago or more, or in another time zone.

        Times without a zone follow the owner's, so a change of that makes them due.
        Files are due too: their events are only worked out for a year ahead.
        """
        async with self._sessions() as session:
            timezone = (await current_settings(session, user_id)).timezone
            rows = await session.scalars(
                select(CalendarRow)
                .options(undefer(CalendarRow.link), undefer(CalendarRow.content))
                .where(
                    CalendarRow.user_id == user_id,
                    CalendarRow.deleted_at.is_(None),
                    or_(
                        CalendarRow.checked_at <= now - READ_EVERY,
                        CalendarRow.timezone != timezone,
                    ),
                )
                .order_by(CalendarRow.checked_at)
            )
            return [
                DueCalendar(row.id, user_id, row.change_number, origin)
                for row in rows
                if (origin := _origin(row)) is not None
            ]

    async def read_again(self, due: DueCalendar, now: datetime) -> str | None:
        """Bring a due calendar's events up to date. Returns why it couldn't, if it couldn't.

        A failure keeps every event as it was. An unexpected error is recorded as
        one too, then raised. If the calendar was changed, deleted
        or read by another copy of the service meanwhile, this reading is dropped.
        """
        async with self._sessions() as session:
            zone = (await current_settings(session, due.user_id)).zone
        failure = reading = crash = None
        try:
            reading = await self._read(due.origin, zone, now)
        except (CalendarLinkError, UnreadableCalendar) as error:
            failure = str(error)
        except Exception as error:
            failure, crash = "something went wrong while reading it", error
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, due.user_id)
            row = await session.get_one(CalendarRow, due.id)
            if row.change_number != due.change_number:
                failure = None
            elif reading is not None:
                await _keep(session, row, reading, zone, now, change)
            else:
                row.checked_at = now
                row.timezone = zone.key
                row.failure = failure
                row.change_number = change
        if crash is not None:
            raise crash
        return failure

    async def _read(
        self, origin: CalendarFile | CalendarLink, zone: ZoneInfo, now: datetime
    ) -> CalendarReading:
        match origin:
            case CalendarFile(content):
                pass
            case CalendarLink(address):
                content = await self._fetch(address)
        today = now.astimezone(zone).date()
        return await asyncio.to_thread(
            read_calendar_within, READING_LIMIT_SECONDS, content, zone, today, today + READ_AHEAD
        )


async def _find(session: AsyncSession, user_id: str, calendar_id: UUID) -> CalendarRow | None:
    return await session.scalar(
        select(CalendarRow).where(CalendarRow.id == calendar_id, CalendarRow.user_id == user_id)
    )


def _origin(row: CalendarRow) -> CalendarFile | CalendarLink | None:
    """None once the calendar is deleted."""
    if row.link is not None:
        return CalendarLink(row.link)
    return None if row.content is None else CalendarFile(row.content)


async def _with_origin(
    session: AsyncSession, user_id: str, origin: CalendarFile | CalendarLink
) -> CalendarRow | None:
    match origin:
        case CalendarFile(content):
            same = CalendarRow.content == content
        case CalendarLink(address):
            same = CalendarRow.link == address
    return await session.scalar(
        select(CalendarRow)
        .where(CalendarRow.user_id == user_id, CalendarRow.deleted_at.is_(None), same)
        .limit(1)
    )


async def _replaceable(session: AsyncSession, user_id: str, calendar_id: UUID) -> CalendarRow:
    row = await _find(session, user_id, calendar_id)
    if row is None:
        raise CalendarNotFoundError(calendar_id)
    if row.deleted_at is not None or row.source != CalendarSource.FILE:
        raise CalendarNotReplaceableError(calendar_id)
    return row


async def _keep(
    session: AsyncSession,
    calendar: CalendarRow,
    reading: CalendarReading,
    zone: ZoneInfo,
    now: datetime,
    change: int,
) -> None:
    """Record a reading, and make the calendar's events from today on match it.

    Events that ended before today stay as they were, because the reading doesn't
    cover them. So do those of an event that this time couldn't be understood.
    """
    today = now.astimezone(zone).date()
    calendar.checked_at = calendar.read_at = now
    calendar.timezone = zone.key
    calendar.read_until = today + READ_AHEAD
    calendar.failure = None
    calendar.unreadable = [
        {"title": _title(event.title), "reason": event.reason} for event in reading.unreadable
    ]
    calendar.change_number = change
    await session.flush()

    rows = await session.scalars(
        select(CalendarEventRow).where(CalendarEventRow.calendar_id == calendar.id)
    )
    kept = {row.id: row for row in rows}
    wanted = {_event_id(calendar.id, event): event for event in reading.events}
    for event_id, event in wanted.items():
        row = kept.get(event_id)
        if row is None:
            row = CalendarEventRow(
                id=event_id,
                user_id=calendar.user_id,
                calendar_id=calendar.id,
                uid=_storable(event.uid),
            )
            session.add(row)
        elif row.deleted_at is None and _details(row) == _wanted_details(event):
            continue
        row.title, row.starts_at, row.ends_at, row.first_day, row.last_day = _wanted_details(event)
        row.deleted_at = None
        row.change_number = change

    not_understood = {_storable(event.uid) for event in reading.unreadable}
    today_starts = whole_day(today, zone).start
    for row in kept.values():
        is_past = (
            row.ends_at <= today_starts
            if row.ends_at is not None
            else row.last_day is not None and row.last_day < today
        )
        if (
            row.id not in wanted
            and row.deleted_at is None
            and not is_past
            and row.uid not in not_understood
        ):
            row.deleted_at = now
            row.change_number = change


def _event_id(calendar_id: UUID, event: CalendarEvent) -> UUID:
    """The same each time the calendar is read, so reading it again adds nothing."""
    original = "" if event.original_start is None else event.original_start.isoformat()
    return uuid5(calendar_id, f"{original} {event.uid}")


type _Details = tuple[str, datetime | None, datetime | None, date | None, date | None]


def _details(row: CalendarEventRow) -> _Details:
    return row.title, row.starts_at, row.ends_at, row.first_day, row.last_day


def _wanted_details(event: CalendarEvent) -> _Details:
    title, when = _title(event.title), event.when
    if isinstance(when, AllDay):
        return title, None, None, when.first_day, when.last_day
    return title, when.start, when.end, None, None


def _title(text: str) -> str:
    title = _storable(text).strip() or "(no title)"
    return title if len(title) <= MAX_TITLE else title[: MAX_TITLE - 1] + "…"


def _storable(text: str) -> str:
    return text.replace("\x00", "")  # Postgres can't store one
