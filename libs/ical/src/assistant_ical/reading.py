"""Turns .ics content into events with their repeats worked out (planner spec, issue 3).

`read_calendar` is a pure function: it never fetches, stores or changes a
calendar. Parsing and repeat rules come from icalendar and
recurring-ical-events. This module decides what they leave open: which zone a
time is in, what counts as cancelled, and what to do with a broken event.

A calendar event here is what the file says. It becomes a Commitment
(GLOSSARY.md) only when the planner takes it in.
"""

from collections import defaultdict
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from hashlib import sha256
from threading import Lock
from typing import Any
from zoneinfo import ZoneInfo

import recurring_ical_events
from icalendar import Calendar, Component
from icalendar.timezone import tzp

# What is kept of these. Each repeat of an event has its own copy.
MAX_TITLE = 200
MAX_UID = 255

_DAY = timedelta(days=1)

# icalendar remembers the zones a file defines and reuses them for later files, even
# when a later one gives the same name another meaning. So forget them before each file.
_zones_in_use = Lock()

# Exporters may write these afresh each time, for an event that hasn't changed.
_EXPORT_DETAILS = ("DTSTAMP", "CREATED", "LAST-MODIFIED", "SEQUENCE")

_TIME_PROPERTIES = ("DTSTART", "DTEND", "RECURRENCE-ID", "EXDATE", "RDATE")

# Working out a repeat rule means stepping through it from its first date.
_STEPS_PER_YEAR = {
    "SECONDLY": 366 * 24 * 60 * 60,
    "MINUTELY": 366 * 24 * 60,
    "HOURLY": 366 * 24,
    "DAILY": 366,
    "WEEKLY": 53,
    "MONTHLY": 12,
    "YEARLY": 1,
}
_MAX_STEPS = 500_000

# What the libraries raise for an event whose values are missing or make no sense.
_BROKEN_VALUE = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)


@dataclass(frozen=True)
class Timed:
    """From `start` up to but not including `end`. Both are UTC instants."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class AllDay:
    """Whole days, `last_day` included. They are the same dates in every time zone."""

    first_day: date
    last_day: date


@dataclass(frozen=True)
class CalendarEvent:
    """One date of an event in someone's calendar.

    `uid` and `original_start` together identify it each time the calendar is
    read. `original_start` is when a repeating event's rule put this date, even
    if the date was moved since: a UTC instant, or a day for an all-day event.
    It is None for an event that doesn't repeat. A UID that is too long to keep is
    replaced with a short one, the same each time. `title` is cut to `MAX_TITLE`.
    """

    uid: str
    original_start: datetime | date | None
    title: str
    when: Timed | AllDay


@dataclass(frozen=True)
class UnreadableEvent:
    """An event left out of the reading, with a reason the owner can be shown."""

    uid: str
    title: str
    reason: str


@dataclass(frozen=True)
class CalendarReading:
    """Events are in order of start."""

    events: tuple[CalendarEvent, ...]
    unreadable: tuple[UnreadableEvent, ...]


class UnreadableCalendar(Exception):
    """The content as a whole is not a calendar that can be read."""


class _UnreadableSeries(Exception):
    """One event can't be read. The message is the reason."""


def read_calendar(
    content: bytes, zone: ZoneInfo, first_day: date, last_day: date
) -> CalendarReading:
    """Every event touching the days from `first_day` to `last_day` in the owner's `zone`.

    Cancelled events and dates are left out. A time without a zone is in the
    calendar's own zone if it names one, otherwise in the owner's.

    A hostile file can hold rules that take many seconds each to work out, so
    give content from a link a time limit.
    """
    calendar = _parse(content)
    events: list[CalendarEvent] = []
    unreadable: list[UnreadableEvent] = []
    for uid, components in _by_uid(calendar).items():
        try:
            events.extend(_read_series(uid, calendar, components, zone, first_day, last_day))
        except _UnreadableSeries as error:
            unreadable.append(UnreadableEvent(uid, _title(components[0]), str(error)))
    events.sort(key=lambda event: (_start_instant(event.when, zone), event.uid))
    return CalendarReading(tuple(events), tuple(unreadable))


def _parse(content: bytes) -> Calendar:
    try:
        with _zones_in_use:
            tzp.use_default()
            calendar = Calendar.from_ical(content)
    except _BROKEN_VALUE as error:
        raise UnreadableCalendar("this isn't a calendar file, or it is damaged") from error
    if not isinstance(calendar, Calendar):
        raise UnreadableCalendar("this isn't a calendar file, or it is damaged")
    if str(calendar.get("CALSCALE", "GREGORIAN")).upper() != "GREGORIAN":
        raise UnreadableCalendar("only calendars with ordinary (Gregorian) dates can be read")
    return calendar


def _by_uid(calendar: Calendar) -> dict[str, list[Component]]:
    """A repeating event and its changed dates are separate components with one UID."""
    series: defaultdict[str, list[Component]] = defaultdict(list)
    for component in calendar.walk("VEVENT"):
        if not component.get("UID"):
            component["UID"] = _made_up_uid(component)
        series[_short_uid(str(component["UID"]))].append(component)
    return series


def _short_uid(uid: str) -> str:
    if len(uid) <= MAX_UID:
        return uid
    return f"long-uid-{sha256(uid.encode(errors='replace')).hexdigest()}"


def _made_up_uid(component: Component) -> str:
    """The same for the same event each time, so reading it again adds nothing."""
    lasting = component.copy()
    for name in _EXPORT_DETAILS:
        lasting.pop(name, None)
    return f"no-uid-{sha256(lasting.to_ical()).hexdigest()}"


def _read_series(
    uid: str,
    calendar: Calendar,
    components: Sequence[Component],
    zone: ZoneInfo,
    first_day: date,
    last_day: date,
) -> list[CalendarEvent]:
    start = datetime.combine(first_day, time(), zone)
    end = datetime.combine(last_day + _DAY, time(), zone)
    try:
        for component in components:
            _refuse_unsupported(component, last_day)
            _include_last_day_of_rules(component)
        repeats = any(_repeats(component) for component in components)
        occurrences = recurring_ical_events.of(_calendar_with_only(calendar, components)).between(
            start, end
        )
        return [
            CalendarEvent(
                uid,
                _as_utc(_day_or_time(occurrence, "RECURRENCE-ID"), zone) if repeats else None,
                _title(occurrence),
                _when(_day_or_time(occurrence, "DTSTART"), _day_or_time(occurrence, "DTEND"), zone),
            )
            for occurrence in occurrences
            if str(occurrence.get("STATUS", "")).upper() != "CANCELLED"
        ]
    except _BROKEN_VALUE as error:
        raise _UnreadableSeries("its times or repeat rule can't be understood") from error


def _calendar_with_only(calendar: Calendar, components: Sequence[Component]) -> Calendar:
    """The calendar with only these events, so a broken one can't spoil the others."""
    alone = calendar.copy()
    for component in components:
        alone.add_component(component)
    return alone


def _refuse_unsupported(component: Component, last_day: date) -> None:
    """Refuse what the libraries would accept but get wrong, or take too long over."""
    if any(_zone_is_unknown(value) for value in _time_values(component)):
        # The library would read it as a time without a zone, which could be hours out.
        raise _UnreadableSeries("its time zone isn't known")
    start = _day_or_time(component, "DTSTART")
    end = _day_or_time(component, "DTEND") if "DTEND" in component else start
    if isinstance(start, datetime) != isinstance(end, datetime):
        raise ValueError("one of start and end is a day and the other a time")
    if end < start:
        raise ValueError("the end is before the start")
    years = max(1, last_day.year - start.year + 1)
    for rule in _as_list(component.get("RRULE")):
        if _STEPS_PER_YEAR[rule["FREQ"][0]] * years > _MAX_STEPS:
            raise _UnreadableSeries("it repeats too many times")


def _include_last_day_of_rules(component: Component) -> None:
    """Make "until 28 January" on a timed event include that day; the library stops before it."""
    start = _day_or_time(component, "DTSTART")
    if not isinstance(start, datetime):
        return
    for rule in _as_list(component.get("RRULE")):
        if "UNTIL" in rule:
            rule["UNTIL"] = [
                until if isinstance(until, datetime) else _end_of_day(until, start.tzinfo)
                for until in rule["UNTIL"]
            ]


def _end_of_day(day: date, zone: tzinfo | None) -> datetime:
    end = datetime.combine(day, time(23, 59, 59), zone)
    return end if zone is None else end.astimezone(UTC)


def _repeats(component: Component) -> bool:
    return any(name in component for name in ("RRULE", "RDATE", "RECURRENCE-ID"))


def _time_values(component: Component) -> Iterator[Any]:
    for name in _TIME_PROPERTIES:
        yield from _as_list(component.get(name))


def _zone_is_unknown(value: Any) -> bool:
    """A zone was named, yet the library read the time as having none."""
    if "TZID" not in value.params:
        return False
    moments = [moment.dt for moment in value.dts]
    starts = [moment[0] if isinstance(moment, tuple) else moment for moment in moments]
    return any(isinstance(start, datetime) and start.tzinfo is None for start in starts)


def _day_or_time(component: Component, name: str) -> date | datetime:
    value: Any = component[name]
    if not isinstance(value.dt, date):
        raise TypeError(f"{name} is not a day or a time")
    return value.dt


def _title(component: Component) -> str:
    titles = _as_list(component.get("SUMMARY"))
    title = str(titles[0]).strip() if titles else ""
    return title if len(title) <= MAX_TITLE else title[: MAX_TITLE - 1] + "…"


def _as_list(value: Any) -> list[Any]:
    """A property the file gives once is a single value; given twice it is a list."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _when(start: date | datetime, end: date | datetime, zone: ZoneInfo) -> Timed | AllDay:
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        # The file's end day is the day after the last one, or missing its extra day.
        return AllDay(start, max(start, end - _DAY))
    starts, ends = _instant(start, zone), _instant(end, zone)
    if ends <= starts:
        # The clocks skip the start, which pushes it past the end. Keep the length.
        ends = starts + (end - start)
    return Timed(starts, ends)


def _as_utc(value: date | datetime, zone: ZoneInfo) -> date | datetime:
    return _instant(value, zone) if isinstance(value, datetime) else value


def _instant(moment: datetime, zone: ZoneInfo) -> datetime:
    return (moment if moment.tzinfo else moment.replace(tzinfo=zone)).astimezone(UTC)


def _start_instant(when: Timed | AllDay, zone: ZoneInfo) -> datetime:
    if isinstance(when, Timed):
        return when.start
    return datetime.combine(when.first_day, time(), zone).astimezone(UTC)
