"""Imported calendars being read again, as the owner would see it."""

import asyncio
from datetime import UTC, datetime, timedelta
from multiprocessing import active_children
from uuid import UUID, uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from assistant_database.testing import database_url_for_tests
from assistant_ical.fetching import CalendarLinkError
from assistant_planner.calendars import (
    Calendar,
    CalendarFile,
    CalendarLink,
    CalendarStore,
    NewCalendar,
)
from assistant_planner.commitment_store import CommitmentStore
from assistant_planner.rules import Span
from assistant_planner.settings_store import SettingsStore
from planner.app import create_app
from planner.loop import CalendarRefresh
from planner.settings import Settings

ME = "me"
NOW = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)
LATER = NOW + timedelta(hours=1)
LINK = "https://calendar.example.com/private-s3cret/basic.ics"


def ics(hour: int, rule: str = "", zone: str = "Z") -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "BEGIN:VEVENT",
        "UID:dentist",
        f"DTSTART:20270110T{hour:02}0000{zone}",
        f"DTEND:20270110T{hour + 1:02}0000{zone}",
        *([rule] if rule else []),
        "SUMMARY:Dentist",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines).encode()


class Site:
    """Stands in for the internet: what each link holds, or why it fails."""

    def __init__(self) -> None:
        self.holds: dict[str, bytes | Exception] = {LINK: ics(10)}
        self.visits = 0

    async def fetch(self, link: str) -> bytes:
        self.visits += 1
        answer = self.holds[link]
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture
def site() -> Site:
    return Site()


@pytest.fixture
def calendars(sessions: async_sessionmaker[AsyncSession], site: Site) -> CalendarStore:
    return CalendarStore(sessions, site.fetch)


async def add(calendars: CalendarStore, source: bytes | str = LINK) -> UUID:
    origin = CalendarLink(source) if isinstance(source, str) else CalendarFile(source)
    calendar, _ = await calendars.add(ME, NewCalendar(uuid4(), "Work", origin), NOW)
    return calendar.id


async def refresh(calendars: CalendarStore, now: datetime = LATER) -> None:
    await CalendarRefresh(calendars, ME, clock=lambda: now).tick()


async def use_zone(sessions: async_sessionmaker[AsyncSession], timezone: str) -> None:
    await SettingsStore(sessions).change(ME, timezone=timezone, hours={}, rules={}, now=NOW)


async def starts(
    sessions: async_sessionmaker[AsyncSession], within: Span | None = None
) -> list[datetime]:
    within = within or Span(NOW, NOW + timedelta(days=3))
    return [o.span.start for o in await CommitmentStore(sessions).during(ME, within)]


async def only(calendars: CalendarStore) -> Calendar:
    [calendar] = await calendars.list(ME)
    return calendar


def sunday(hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, 10, hour, minute, tzinfo=UTC)


async def test_a_link_is_read_again_after_an_hour(
    calendars: CalendarStore, site: Site, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await add(calendars)
    site.holds[LINK] = ics(14)
    await refresh(calendars, NOW + timedelta(minutes=59))
    assert (site.visits, await starts(sessions)) == (1, [sunday(10)])
    await refresh(calendars)
    await refresh(calendars)
    assert (site.visits, await starts(sessions)) == (2, [sunday(14)])
    assert (await only(calendars)).read_at == LATER


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        (CalendarLinkError("the calendar couldn't be reached"), "couldn't be reached"),
        (b"<html>Sign in</html>", "isn't a calendar file"),
    ],
)
async def test_a_failed_read_keeps_the_last_good_copy_and_shows_why(
    calendars: CalendarStore,
    site: Site,
    sessions: async_sessionmaker[AsyncSession],
    answer: bytes | Exception,
    reason: str,
    capfd: pytest.CaptureFixture[str],
) -> None:
    await add(calendars)
    site.holds[LINK] = answer
    await refresh(calendars)
    failed = await only(calendars)
    assert failed.failure is not None
    assert reason in failed.failure
    assert (failed.checked_at, failed.read_at) == (LATER, NOW)
    assert await starts(sessions) == [sunday(10)]
    assert "s3cret" not in "".join(capfd.readouterr())

    site.holds[LINK] = ics(14)
    await refresh(calendars, LATER + timedelta(hours=1))
    assert (await only(calendars)).failure is None
    assert await starts(sessions) == [sunday(14)]


async def test_a_crash_on_one_calendar_does_not_stop_the_others_or_log_the_link(
    calendars: CalendarStore,
    site: Site,
    sessions: async_sessionmaker[AsyncSession],
    capfd: pytest.CaptureFixture[str],
) -> None:
    other = "https://example.com/other.ics"
    site.holds[other] = ics(12)
    await add(calendars)
    await add(calendars, other)
    site.holds |= {LINK: RuntimeError(f"bug with {LINK}"), other: ics(15)}
    await refresh(calendars)
    assert await starts(sessions) == [sunday(10), sunday(15)]
    crashed, fine = await calendars.list(ME)
    if crashed.failure is None:
        crashed, fine = fine, crashed
    assert (crashed.failure, crashed.read_at) == ("something went wrong while reading it", NOW)
    assert (fine.failure, fine.read_at) == (None, LATER)
    assert await calendars.due(ME, LATER) == []  # it waits its hour like the others
    logged = "".join(capfd.readouterr())
    assert "planner.calendar_crashed" in logged
    assert "s3cret" not in logged


async def test_a_file_is_kept_a_year_ahead_and_follows_the_owners_zone(
    calendars: CalendarStore, sessions: async_sessionmaker[AsyncSession]
) -> None:
    await add(calendars, ics(10, rule="RRULE:FREQ=DAILY", zone=""))
    in_two_years = NOW + timedelta(days=700)
    then = Span(in_two_years, in_two_years + timedelta(days=1))
    assert await starts(sessions, then) == []
    await refresh(calendars, NOW + timedelta(days=600))
    assert len(await starts(sessions, then)) == 1

    await add(calendars, ics(10, zone=""))
    await use_zone(sessions, "Asia/Kolkata")
    await refresh(calendars, NOW + timedelta(days=600, minutes=1))  # no need to wait an hour
    assert {s.time().hour for s in await starts(sessions, then)} == {4}  # 10:00 in India


async def test_a_link_that_fails_after_a_change_of_zone_waits_its_hour(
    calendars: CalendarStore, site: Site, sessions: async_sessionmaker[AsyncSession]
) -> None:
    site.holds[LINK] = ics(10, zone="")
    await add(calendars)
    site.holds[LINK] = CalendarLinkError("the calendar couldn't be reached")
    await use_zone(sessions, "Asia/Kolkata")
    for minutes in (1, 2, 60):
        await refresh(calendars, NOW + timedelta(minutes=minutes))
    assert (site.visits, await starts(sessions)) == (2, [sunday(10)])
    site.holds[LINK] = ics(10, zone="")
    await refresh(calendars, NOW + timedelta(minutes=61))
    assert await starts(sessions) == [sunday(4, 30)]


async def test_a_reading_that_was_overtaken_is_dropped(
    calendars: CalendarStore, sessions: async_sessionmaker[AsyncSession]
) -> None:
    calendar_id = await add(calendars, ics(10))
    [due] = await calendars.due(ME, LATER)
    await calendars.replace_file(ME, calendar_id, ics(14), LATER)
    assert await calendars.read_again(due, LATER) is None
    assert await starts(sessions) == [sunday(14)]

    [due] = await calendars.due(ME, LATER + timedelta(hours=1))
    await calendars.delete(ME, calendar_id, LATER)
    await calendars.read_again(due, LATER)
    assert await starts(sessions) == []


async def test_only_a_few_calendars_are_read_at_once(calendars: CalendarStore) -> None:
    adding = [
        asyncio.create_task(
            calendars.add(f"owner {n}", NewCalendar(uuid4(), "Work", CalendarFile(ics(10))), NOW)
        )
        for n in range(6)
    ]
    most = 0
    while not all(each.done() for each in adding):
        most = max(most, len(active_children()))
        await asyncio.sleep(0.005)
    assert [(await each)[1] for each in adding] == [True] * 6
    assert 1 <= most <= 2


async def test_a_calendar_deleted_while_it_is_read_stays_deleted(
    calendars: CalendarStore, sessions: async_sessionmaker[AsyncSession]
) -> None:
    calendar_id = await add(calendars)

    async def fetch(link: str) -> bytes:
        await calendars.delete(ME, calendar_id, LATER)
        return ics(14)

    await refresh(CalendarStore(sessions, fetch))
    deleted = await calendars.get(ME, calendar_id)
    assert deleted is not None
    assert (deleted.deleted_at, deleted.read_at) == (LATER, NOW)
    assert await starts(sessions) == []


async def test_calendars_are_read_again_one_at_a_time_whoever_has_them(
    calendars: CalendarStore, site: Site, sessions: async_sessionmaker[AsyncSession]
) -> None:
    for owner in (ME, "bob"):
        for name in ("one", "two"):
            link = f"https://example.com/{owner}/{name}.ics"
            site.holds[link] = ics(10)
            await calendars.add(owner, NewCalendar(uuid4(), name, CalendarLink(link)), NOW)
    now_reading, most = 0, 0

    async def fetch(link: str) -> bytes:
        nonlocal now_reading, most
        now_reading += 1
        most = max(most, now_reading)
        await asyncio.sleep(0.01)
        now_reading -= 1
        return ics(14)

    shared = CalendarStore(sessions, fetch)
    await asyncio.gather(
        *(CalendarRefresh(shared, owner, clock=lambda: LATER).tick() for owner in (ME, "bob"))
    )
    assert most == 1
    for owner in (ME, "bob"):
        assert {calendar.read_at for calendar in await calendars.list(owner)} == {LATER}


async def test_a_reading_with_more_events_than_fit_keeps_the_last_good_copy(
    calendars: CalendarStore,
    site: Site,
    sessions: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("assistant_planner.calendars.MAX_EVENTS_OF_ACCOUNT", 3)
    await add(calendars)
    site.holds[LINK] = ics(14, rule="RRULE:FREQ=DAILY;COUNT=4")
    await refresh(calendars)
    failed = await only(calendars)
    assert failed.failure is not None
    assert "more than 3 events" in failed.failure
    assert await starts(sessions) == [sunday(10)]


async def test_a_database_error_does_not_show_the_link(
    calendars: CalendarStore, engine: AsyncEngine
) -> None:
    with pytest.raises(Exception, match="hidden") as error:
        await add(calendars, LINK + "\x00")
    assert "s3cret" not in str(error.value)


@pytest.mark.usefixtures("let_me_in")
async def test_the_service_keeps_calendars_fresh(
    calendars: CalendarStore, engine: AsyncEngine
) -> None:
    # The service reads the real clock.
    before = datetime.now(UTC) - timedelta(hours=2)
    await calendars.add(ME, NewCalendar(uuid4(), "Work", CalendarFile(ics(10))), before)
    app = create_app(Settings(database_url=database_url_for_tests()), engine=engine)
    async with app.router.lifespan_context(app):
        for _ in range(500):
            if (await only(calendars)).read_at > before:
                break
            await asyncio.sleep(0.01)
    assert (await only(calendars)).read_at > before
