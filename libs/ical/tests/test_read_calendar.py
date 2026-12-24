from datetime import UTC, date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from assistant_ical.reading import (
    AllDay,
    CalendarEvent,
    CalendarReading,
    Timed,
    UnreadableCalendar,
    UnreadableEvent,
    read_calendar,
)

LONDON = ZoneInfo("Europe/London")
SAMPLES = Path(__file__).parent / "samples"


def utc(month: int, day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, month, day, hour, minute, tzinfo=UTC)


def calendar(*events: str, header: str = "") -> bytes:
    """A calendar holding these events, each given as its property lines."""
    blocks = "".join(f"BEGIN:VEVENT\n{event}\nEND:VEVENT\n" for event in events)
    text = f"BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:test\n{header}{blocks}END:VCALENDAR\n"
    return text.replace("\n", "\r\n").encode()


def read(
    content: bytes,
    first_day: date = date(2027, 1, 1),
    last_day: date = date(2027, 12, 31),
    zone: ZoneInfo = LONDON,
) -> CalendarReading:
    return read_calendar(content, zone, first_day, last_day)


def times(reading: CalendarReading) -> list[Timed | AllDay]:
    assert reading.unreadable == ()
    return [event.when for event in reading.events]


class TestSampleFiles:
    def test_google_calendar(self) -> None:
        content = (SAMPLES / "google.ics").read_bytes()

        reading = read(content, date(2027, 3, 15), date(2027, 4, 19))

        choir, birthday = "choir@google.com", "birthday@google.com"
        assert reading.unreadable == ()
        assert reading.events == (
            CalendarEvent(
                choir, utc(3, 15, 18), "Choir practice", Timed(utc(3, 15, 18), utc(3, 15, 19))
            ),
            # The 22 March one was moved to the 23rd.
            CalendarEvent(
                choir,
                utc(3, 22, 18),
                "Choir practice (moved)",
                Timed(utc(3, 23, 19, 30), utc(3, 23, 20, 30)),
            ),
            CalendarEvent(
                birthday,
                date(2027, 3, 27),
                "Alex's birthday",
                AllDay(date(2027, 3, 27), date(2027, 3, 27)),
            ),
            # 18:00 stays 18:00 after the clocks change on 28 March.
            CalendarEvent(
                choir, utc(3, 29, 17), "Choir practice", Timed(utc(3, 29, 17), utc(3, 29, 18))
            ),
            CalendarEvent(
                "dentist@google.com",
                None,
                "Dentist, check-up",
                Timed(utc(3, 30, 8, 30), utc(3, 30, 9)),
            ),
            # 5 April is an excluded date and 12 April was cancelled.
            CalendarEvent(
                choir, utc(4, 19, 17), "Choir practice", Timed(utc(4, 19, 17), utc(4, 19, 18))
            ),
        )

    def test_outlook_calendar_with_windows_time_zone_names(self) -> None:
        reading = read((SAMPLES / "outlook.ics").read_bytes())

        assert times(reading) == [
            Timed(utc(3, 26, 9), utc(3, 26, 9, 30)),
            Timed(utc(3, 27, 9), utc(3, 27, 9, 30)),
            Timed(utc(3, 28, 8), utc(3, 28, 8, 30)),
            AllDay(date(2027, 3, 29), date(2027, 3, 31)),
            Timed(utc(3, 29, 8), utc(3, 29, 8, 30)),
        ]

    def test_one_broken_event_is_reported_and_the_rest_are_read(self) -> None:
        reading = read((SAMPLES / "one_broken_event.ics").read_bytes())

        assert [event.title for event in reading.events] == ["Dentist"]
        assert reading.unreadable == (
            UnreadableEvent("bad", "Haircut", "its times or repeat rule can't be understood"),
        )

    def test_reading_the_same_file_again_gives_the_same_events(self) -> None:
        content = (SAMPLES / "google.ics").read_bytes()

        assert read(content) == read(content)


class TestRepeats:
    def test_this_and_later_dates_moved(self) -> None:
        content = calendar(
            "UID:a\nDTSTART:20270126T090000Z\nDTEND:20270126T100000Z\nRRULE:FREQ=DAILY;COUNT=4",
            "UID:a\nRECURRENCE-ID;RANGE=THISANDFUTURE:20270128T090000Z\n"
            "DTSTART:20270128T110000Z\nDTEND:20270128T120000Z",
        )

        reading = read(content)

        assert [(event.original_start, event.when) for event in reading.events] == [
            (utc(1, 26, 9), Timed(utc(1, 26, 9), utc(1, 26, 10))),
            (utc(1, 27, 9), Timed(utc(1, 27, 9), utc(1, 27, 10))),
            (utc(1, 28, 9), Timed(utc(1, 28, 11), utc(1, 28, 12))),
            (utc(1, 29, 9), Timed(utc(1, 29, 11), utc(1, 29, 12))),
        ]

    def test_a_date_moved_into_the_days_asked_for_is_included(self) -> None:
        content = calendar(
            "UID:a\nDTSTART:20270126T090000Z\nDTEND:20270126T100000Z\nRRULE:FREQ=DAILY;COUNT=2",
            "UID:a\nRECURRENCE-ID:20270127T090000Z\n"
            "DTSTART:20270601T090000Z\nDTEND:20270601T100000Z",
        )

        reading = read(content, date(2027, 6, 1), date(2027, 6, 1))

        assert times(reading) == [Timed(utc(6, 1, 9), utc(6, 1, 10))]

    def test_extra_dates_are_included(self) -> None:
        content = calendar(
            "UID:a\nDTSTART:20270126T090000Z\nDTEND:20270126T100000Z\nRDATE:20270201T140000Z"
        )

        assert times(read(content)) == [
            Timed(utc(1, 26, 9), utc(1, 26, 10)),
            Timed(utc(2, 1, 14), utc(2, 1, 15)),
        ]

    @pytest.mark.parametrize("start", ["TZID=Europe/London:", "TZID=Asia/Tokyo:", ""])
    def test_a_rule_ending_on_a_day_includes_that_day(self, start: str) -> None:
        dtstart = f"DTSTART;{start}20270126T090000" if start else "DTSTART:20270126T090000"
        content = calendar(f"UID:a\n{dtstart}\nRRULE:FREQ=DAILY;UNTIL=20270128")

        assert len(times(read(content))) == 3

    def test_a_cancelled_series_gives_nothing(self) -> None:
        content = calendar("UID:a\nSTATUS:CANCELLED\nDTSTART:20270126T090000Z\nRRULE:FREQ=DAILY")

        assert read(content) == CalendarReading((), ())

    @pytest.mark.parametrize(
        "event",
        [
            "DTSTART:20270126T090000Z\nRRULE:FREQ=SECONDLY",
            "DTSTART:20270126T090000Z\nRRULE:FREQ=MINUTELY;COUNT=5",
            "DTSTART:00010101T090000Z\nRRULE:FREQ=HOURLY",
        ],
    )
    def test_a_rule_that_repeats_too_often_is_refused(self, event: str) -> None:
        reading = read(calendar(f"UID:a\nSUMMARY:Flood\n{event}"))

        assert reading == CalendarReading(
            (), (UnreadableEvent("a", "Flood", "it repeats too many times"),)
        )


class TestTimeZones:
    def test_a_time_with_no_zone_is_in_the_owners_zone(self) -> None:
        content = calendar("UID:a\nDTSTART:20270626T090000\nDTEND:20270626T100000")

        assert times(read(content)) == [Timed(utc(6, 26, 8), utc(6, 26, 9))]
        assert times(read(content, zone=ZoneInfo("Asia/Calcutta"))) == [
            Timed(utc(6, 26, 3, 30), utc(6, 26, 4, 30))
        ]

    def test_a_time_with_no_zone_uses_the_calendars_own_zone_when_it_names_one(self) -> None:
        content = calendar(
            "UID:a\nDTSTART:20270626T090000\nDTEND:20270626T100000",
            header="X-WR-TIMEZONE:America/New_York\n",
        )

        assert times(read(content)) == [Timed(utc(6, 26, 13), utc(6, 26, 14))]

    def test_start_and_end_in_different_zones(self) -> None:
        content = calendar(
            "UID:a\nDTSTART;TZID=Europe/London:20270626T090000\n"
            "DTEND;TZID=America/New_York:20270626T110000"
        )

        assert times(read(content)) == [Timed(utc(6, 26, 8), utc(6, 26, 15))]

    @pytest.mark.parametrize("header", ["", "X-WR-TIMEZONE:Europe/London\n"])
    def test_an_unknown_zone_is_reported_not_guessed(self, header: str) -> None:
        content = calendar(
            "UID:a\nSUMMARY:Lunch\nDTSTART;TZID=Mars/Base:20270626T120000", header=header
        )

        assert read(content).unreadable == (
            UnreadableEvent("a", "Lunch", "its time zone isn't known"),
        )

    def test_a_zone_defined_in_one_file_does_not_affect_another(self) -> None:
        def zone(offset: str) -> str:
            return (
                "BEGIN:VTIMEZONE\nTZID:Customized Time Zone\nBEGIN:STANDARD\n"
                f"DTSTART:19700101T000000\nTZOFFSETFROM:{offset}\nTZOFFSETTO:{offset}\n"
                "END:STANDARD\nEND:VTIMEZONE\n"
            )

        event = "UID:a\nDTSTART;TZID=Customized Time Zone:20270626T120000"

        tokyo = read(calendar(event, header=zone("+0900")))
        new_york = read(calendar(event, header=zone("-0500")))
        undefined = read(calendar(event))

        assert times(tokyo) == [Timed(utc(6, 26, 3), utc(6, 26, 3))]
        assert times(new_york) == [Timed(utc(6, 26, 17), utc(6, 26, 17))]
        assert [event.reason for event in undefined.unreadable] == ["its time zone isn't known"]

    def test_a_time_the_clocks_skip_keeps_its_length(self) -> None:
        content = calendar(
            "UID:a\nDTSTART;TZID=Europe/London:20270327T013000\n"
            "DTEND;TZID=Europe/London:20270327T020000\nRRULE:FREQ=DAILY;COUNT=2"
        )

        assert times(read(content)) == [
            Timed(utc(3, 27, 1, 30), utc(3, 27, 2)),
            Timed(utc(3, 28, 1, 30), utc(3, 28, 2)),
        ]


class TestAllDay:
    @pytest.mark.parametrize(
        ("end", "last_day"),
        [
            ("", date(2027, 6, 26)),
            ("\nDTEND;VALUE=DATE:20270626", date(2027, 6, 26)),
            ("\nDTEND;VALUE=DATE:20270629", date(2027, 6, 28)),
            ("\nDURATION:P2D", date(2027, 6, 27)),
        ],
    )
    def test_last_day(self, end: str, last_day: date) -> None:
        content = calendar(f"UID:a\nDTSTART;VALUE=DATE:20270626{end}")

        assert times(read(content)) == [AllDay(date(2027, 6, 26), last_day)]

    def test_the_day_is_the_same_in_every_zone(self) -> None:
        content = calendar("UID:a\nDTSTART;VALUE=DATE:20270626")
        day = date(2027, 6, 26)

        for zone in ("Pacific/Kiritimati", "Pacific/Pago_Pago"):
            assert times(read(content, day, day, ZoneInfo(zone))) == [AllDay(day, day)]


class TestDaysAskedFor:
    def test_only_events_touching_those_days_in_the_owners_zone(self) -> None:
        content = calendar(
            "UID:ends as the day starts\nDTSTART:20270625T220000Z\nDTEND:20270625T230000Z",
            "UID:runs into the day\nDTSTART:20270625T220000Z\nDTEND:20270625T233000Z",
            "UID:late that evening\nDTSTART:20270626T223000Z\nDTEND:20270627T010000Z",
            "UID:starts as the day ends\nDTSTART:20270626T230000Z\nDTEND:20270626T233000Z",
        )

        reading = read(content, date(2027, 6, 26), date(2027, 6, 26))

        assert [event.uid for event in reading.events] == [
            "runs into the day",
            "late that evening",
        ]


class TestTitlesAndIds:
    def test_an_event_without_a_title(self) -> None:
        reading = read(calendar("UID:a\nDTSTART:20270626T090000Z"))

        assert [event.title for event in reading.events] == [""]

    def test_events_without_an_id_get_a_steady_one(self) -> None:
        def exported(stamp: str) -> bytes:
            one, two = (
                f"SUMMARY:{title}\nDTSTAMP:{stamp}\nDTSTART:20270626T090000Z"
                for title in ("One", "Two")
            )
            return calendar(one, two, two)

        reading = read(exported("20270101T000000Z"))

        assert sorted(event.title for event in reading.events) == ["One", "Two"]
        assert len({event.uid for event in reading.events}) == 2
        assert read(exported("20270102T000000Z")) == reading

    def test_a_long_title_is_cut(self) -> None:
        [event] = read(calendar(f"UID:1\nDTSTART:20270301T100000Z\nSUMMARY:{'x' * 5000}")).events
        assert event.title == "x" * 199 + "…"

    def test_a_long_uid_becomes_the_same_short_one_each_time(self) -> None:
        uid, other = "x" * 5000, "x" * 4999 + "y"
        weekly = "DTSTART:20270301T100000Z\nRRULE:FREQ=WEEKLY;COUNT=2\nSUMMARY:Choir"
        moved = "DTSTART:20270309T100000Z\nRECURRENCE-ID:20270308T100000Z\nSUMMARY:Moved"
        choir, moved_choir = read(calendar(f"UID:{uid}\n{weekly}", f"UID:{uid}\n{moved}")).events
        assert (choir.title, moved_choir.title) == ("Choir", "Moved")
        assert choir.uid == moved_choir.uid
        assert len(choir.uid) <= 255
        [again, *_] = read(calendar(f"UID:{uid}\n{weekly}")).events
        assert again == choir
        [another, *_] = read(calendar(f"UID:{other}\n{weekly}")).events
        assert another.uid != choir.uid


class TestBrokenContent:
    @pytest.mark.parametrize(
        "content",
        [
            b"",
            b"<!doctype html><html><body>Sign in</body></html>",
            b"\x00\xff\xfe binary",
            (SAMPLES / "google.ics").read_bytes()[:-40],
            b"BEGIN:VEVENT\r\nUID:a\r\nDTSTART:20270626T090000Z\r\nEND:VEVENT\r\n",
            calendar(header="CALSCALE:HEBREW\n"),
        ],
        ids=["empty", "web page", "binary", "cut short", "no calendar", "not gregorian"],
    )
    def test_content_that_is_not_a_calendar_is_refused(self, content: bytes) -> None:
        with pytest.raises(UnreadableCalendar):
            read(content)

    def test_a_calendar_with_no_events_is_fine(self) -> None:
        assert read(calendar()) == CalendarReading((), ())

    @pytest.mark.parametrize(
        "event",
        [
            "DTEND:20270626T090000Z",
            "DTSTART;VALUE=TIME:090000",
            "DTSTART:20270626T090000Z\nDTEND:20270626T080000Z",
            "DTSTART;VALUE=DATE:20270626\nDTEND:20270627T080000Z",
            "DTSTART:20270626T090000Z\nDTSTART:20270627T090000Z",
            "DTSTART:20270626T090000Z\nDURATION:soon",
            "DTSTART:20270626T090000Z\nRRULE:FREQ=NEVER",
            "DTSTART:20270626T090000Z\nRRULE:COUNT=2",
            "DTSTART:20270626T090000Z\nRRULE:FREQ=DAILY;COUNT=3\nEXDATE:tomorrow",
        ],
    )
    def test_an_event_with_broken_times_is_reported(self, event: str) -> None:
        reading = read(calendar(f"UID:a\nSUMMARY:Haircut\n{event}"))

        assert reading == CalendarReading(
            (),
            (UnreadableEvent("a", "Haircut", "its times or repeat rule can't be understood"),),
        )
