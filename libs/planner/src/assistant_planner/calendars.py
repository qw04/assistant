"""Calendars the owner imports, from a file or from a link that is read again every hour.

`read_calendar` works out when each event happens, and those times are kept as
they are for a year ahead. Reading a calendar again brings the kept events into
line with it, and moves the year along. Nothing is ever sent back to the calendar.
"""

import asyncio
from collections.abc import Awaitable, Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from sqlalchemy import ColumnElement, and_, any_, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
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
MAX_CALENDARS = 20
MAX_EVENTS_OF_ACCOUNT = 20_000

# Each reading takes a process of its own and a thread to wait for it. Any more wait their turn.
_readings = ThreadPoolExecutor(2, thread_name_prefix="calendar-reading")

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


class CalendarIdConflictError(Exception):
    """The id already belongs to a different calendar."""


class CalendarNotFoundError(Exception):
    pass


class CalendarNotReplaceableError(Exception):
    """It was deleted, or it comes from a link, so a new file can't replace it."""


class CalendarLimitError(Exception):
    """The account can't hold this too. The message is a reason to show the owner."""


class CalendarStore:
    """Raises CalendarLinkError or UnreadableCalendar when a calendar can't be read."""

    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], fetch: FetchCalendar = fetch_calendar
    ) -> None:
        self._sessions = sessions
        self._fetch = fetch
        self._reading_again = asyncio.Lock()

    async def add(self, user_id: str, new: NewCalendar, now: datetime) -> tuple[Calendar, bool]:
        """Read a calendar and keep it. Returns it and whether it is new.

        The same file or link again gives the calendar that is already there. One
        that can't be read isn't kept. Raises CalendarLimitError if the account is full.
        """
        async with self._sessions() as session:
            if (row := await _with_origin(session, user_id, new.origin)) is not None:
                return Calendar.from_row(row), False
            await _check_room_for_calendar(session, user_id)
            zone = (await current_settings(session, user_id)).zone
        reading = await self._read(new.origin, zone, now)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            if (row := await _with_origin(session, user_id, new.origin)) is not None:
                return Calendar.from_row(row), False
            if await session.get(CalendarRow, new.id) is not None:
                raise CalendarIdConflictError(new.id)
            await _check_room_for_calendar(session, user_id)
            await _check_room_for_events(session, user_id, new.id, reading, zone, now)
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
        """Bring a calendar into line with a newer file. If that can't be read, nothing changes.

        Raises CalendarLimitError if the account can't hold its events.
        """
        async with self._sessions() as session:
            await _replaceable(session, user_id, calendar_id)
            zone = (await current_settings(session, user_id)).zone
        reading = await self._read(CalendarFile(content), zone, now)
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, user_id)
            row = await _replaceable(session, user_id, calendar_id)
            await _check_room_for_events(session, user_id, calendar_id, reading, zone, now)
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
            rows = await session.execute(
                select(CalendarRow.id, CalendarRow.change_number)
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
            return [DueCalendar(id_, user_id, change_number) for id_, change_number in rows]

    async def read_again(self, due: DueCalendar, now: datetime) -> str | None:
        """Bring a due calendar's events up to date. Returns why it couldn't, if it couldn't.

        A failure keeps every event as it was. An unexpected error is recorded as
        one too, then raised. If the calendar was changed, deleted
        or read by another copy of the service meanwhile, this reading is dropped.

        One at a time, whoever's they are, because each is held in memory whole. They
        take turns in the order they asked.
        """
        async with self._reading_again:
            return await self._read_again(due, now)

    async def _read_again(self, due: DueCalendar, now: datetime) -> str | None:
        async with self._sessions() as session:
            zone = (await current_settings(session, due.user_id)).zone
            origin = await _origin(session, due)
        if origin is None:
            return None
        failure = reading = crash = None
        try:
            reading = await self._read(origin, zone, now)
        except (CalendarLinkError, UnreadableCalendar) as error:
            failure = str(error)
        except Exception as error:
            failure, crash = "something went wrong while reading it", error
        async with self._sessions.begin() as session:
            change = await next_change(session, ChangeCounterRow, due.user_id)
            row = await session.get_one(CalendarRow, due.id)
            if row.change_number != due.change_number:
                return None
            if reading is not None:
                try:
                    await _check_room_for_events(session, due.user_id, due.id, reading, zone, now)
                except CalendarLimitError as error:
                    failure, reading = str(error), None
            if reading is not None:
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
        return await asyncio.get_running_loop().run_in_executor(
            _readings,
            read_calendar_within,
            READING_LIMIT_SECONDS,
            content,
            zone,
            today,
            today + READ_AHEAD,
        )


async def _find(session: AsyncSession, user_id: str, calendar_id: UUID) -> CalendarRow | None:
    return await session.scalar(
        select(CalendarRow).where(CalendarRow.id == calendar_id, CalendarRow.user_id == user_id)
    )


async def _origin(session: AsyncSession, due: DueCalendar) -> CalendarFile | CalendarLink | None:
    """None if the calendar was changed or deleted since it was due."""
    row = await session.scalar(
        select(CalendarRow)
        .options(undefer(CalendarRow.link), undefer(CalendarRow.content))
        .where(CalendarRow.id == due.id, CalendarRow.change_number == due.change_number)
    )
    if row is None:
        return None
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


async def _check_room_for_calendar(session: AsyncSession, user_id: str) -> None:
    count = await session.scalar(
        select(func.count()).where(CalendarRow.user_id == user_id, CalendarRow.deleted_at.is_(None))
    )
    if count is not None and count >= MAX_CALENDARS:
        raise CalendarLimitError(
            f"you can have at most {MAX_CALENDARS} imported calendars, so remove one first"
        )


async def _check_room_for_events(
    session: AsyncSession,
    user_id: str,
    calendar_id: UUID,
    reading: CalendarReading,
    zone: ZoneInfo,
    now: datetime,
) -> None:
    """The reading replaces what the calendar holds from today on, so that isn't counted."""
    kept = await session.scalar(
        select(func.count()).where(
            CalendarEventRow.user_id == user_id,
            CalendarEventRow.deleted_at.is_(None),
            or_(
                CalendarEventRow.calendar_id != calendar_id,
                ~_is_ahead(now.astimezone(zone).date(), zone),
            ),
        )
    )
    if (kept or 0) + len(reading.events) > MAX_EVENTS_OF_ACCOUNT:
        raise CalendarLimitError(
            f"your calendars would hold more than {MAX_EVENTS_OF_ACCOUNT:,} events together, "
            "so remove one you no longer need"
        )


def _is_ahead(today: date, zone: ZoneInfo) -> ColumnElement[bool]:
    """Whether an event isn't over before today starts."""
    return func.coalesce(
        CalendarEventRow.ends_at > whole_day(today, zone).start, CalendarEventRow.last_day >= today
    )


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

    wanted = {_event_id(calendar.id, event): event for event in reading.events}
    # Not the others: a calendar can leave any number of past and deleted ones behind.
    rows = await session.scalars(
        select(CalendarEventRow).where(
            CalendarEventRow.calendar_id == calendar.id,
            or_(
                CalendarEventRow.id == any_(literal(list(wanted), ARRAY(PG_UUID(as_uuid=True)))),
                and_(CalendarEventRow.deleted_at.is_(None), _is_ahead(today, zone)),
            ),
        )
    )
    kept = {row.id: row for row in rows}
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
    for row in kept.values():
        if row.id not in wanted and row.uid not in not_understood:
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
    return _storable(text).strip() or "(no title)"


def _storable(text: str) -> str:
    return text.replace("\x00", "")  # Postgres can't store one
