"""Reading a calendar that may be hostile."""

import time
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from assistant_ical.limits import read_calendar_within
from assistant_ical.reading import CalendarReading, UnreadableCalendar, read_calendar

LONDON = ZoneInfo("Europe/London")
GOOGLE = (Path(__file__).parent / "samples/google.ics").read_bytes()


def read(content: bytes, seconds: float = 30) -> CalendarReading:
    return read_calendar_within(seconds, content, LONDON, date(2027, 3, 1), date(2028, 3, 1))


def repeating(*rules: str) -> bytes:
    events = (
        f"BEGIN:VEVENT\r\nUID:{n}\r\nDTSTART:20270301T000000Z\r\nRRULE:{rule}\r\nEND:VEVENT\r\n"
        for n, rule in enumerate(rules)
    )
    return f"BEGIN:VCALENDAR\r\n{''.join(events)}END:VCALENDAR\r\n".encode()


def test_an_ordinary_calendar_is_read_the_same() -> None:
    expected = read_calendar(GOOGLE, LONDON, date(2027, 3, 1), date(2028, 3, 1))
    assert len(expected.events) > 40
    assert read(GOOGLE) == expected


def test_a_calendar_that_takes_too_long_is_stopped() -> None:
    slow = repeating(*["FREQ=HOURLY;BYMONTH=2;BYMONTHDAY=30"] * 200)
    started = time.monotonic()
    with pytest.raises(UnreadableCalendar, match="too long"):
        read(slow, seconds=1)
    assert time.monotonic() - started < 5


def test_too_many_events_are_refused() -> None:
    with pytest.raises(UnreadableCalendar, match="too many"):
        read(repeating("FREQ=HOURLY", "FREQ=HOURLY", "FREQ=HOURLY"))


def test_content_that_is_not_a_calendar_gives_the_same_reason() -> None:
    with pytest.raises(UnreadableCalendar, match="isn't a calendar file"):
        read(b"<html>Sign in</html>")


def test_events_that_cannot_be_understood_have_a_limit_too() -> None:
    times = "DTSTART:20270301T000000Z\r\nDTEND:20260301T000000Z"
    events = "".join(f"BEGIN:VEVENT\r\nUID:{n}\r\n{times}\r\nEND:VEVENT\r\n" for n in range(501))
    with pytest.raises(UnreadableCalendar, match="can't be understood"):
        read(f"BEGIN:VCALENDAR\r\n{events}END:VCALENDAR\r\n".encode())


def test_events_with_too_much_text_together_are_refused() -> None:
    # Within every other limit, but a character here takes four bytes.
    event = "BEGIN:VEVENT\r\nUID:{}\r\nDTSTART:20270301T000000Z\r\nSUMMARY:{}\r\nEND:VEVENT\r\n"
    events = "".join(event.format(f"{n:04}" + "🎹" * 250, "🎹" * 200) for n in range(3000))
    with pytest.raises(UnreadableCalendar, match="too much text"):
        read(f"BEGIN:VCALENDAR\r\n{events}END:VCALENDAR\r\n".encode())
