"""Importing calendars, and plans working around them, as a client does."""

import asyncio
import logging
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from multiprocessing import active_children
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_ical.fetching import MAX_CALENDAR_BYTES, CalendarLinkError
from gateway.app import create_app
from gateway.settings import Settings

SAMPLES = Path(__file__).parents[3] / "libs/ical/tests/samples"
GOOGLE = (SAMPLES / "google.ics").read_bytes()
LINK = "https://calendar.example.com/private-s3cret/basic.ics"
DAY = "2027-01-09"

DENTIST = """UID:dentist
DTSTART:20270109T100000Z
DTEND:20270109T110000Z
SUMMARY:Dentist"""


def ics(*events: str) -> bytes:
    body = "".join(f"BEGIN:VEVENT\n{event}\nEND:VEVENT\n" for event in events)
    return f"BEGIN:VCALENDAR\nVERSION:2.0\n{body}END:VCALENDAR\n".replace("\n", "\r\n").encode()


class Site:
    """Stands in for the internet. `answer` is what the link holds, or why it fails."""

    answer: bytes | CalendarLinkError = ics(DENTIST)

    async def fetch(self, link: str) -> bytes:
        assert link == LINK
        if isinstance(self.answer, CalendarLinkError):
            raise self.answer
        return self.answer


@pytest.fixture
def site() -> Site:
    return Site()


@pytest.fixture
async def client(
    client: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, clock: Any, site: Site
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings, engine=engine, planner_clock=clock, fetch_calendar=site.fetch)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers=client.headers,
    ) as other:
        yield other


async def upload(client: httpx.AsyncClient, content: bytes, **params: str) -> httpx.Response:
    return await client.post("/calendars/file", params={"name": "Mine"} | params, content=content)


async def imported(client: httpx.AsyncClient, content: bytes) -> dict[str, Any]:
    response = await upload(client, content)
    assert response.status_code == 201, response.text
    calendar: dict[str, Any] = response.json()
    return calendar


async def add_link(client: httpx.AsyncClient, link: str = LINK) -> httpx.Response:
    return await client.post("/calendars/link", json={"name": "Work", "link": link})


async def day_plan(client: httpx.AsyncClient, day: str = DAY) -> dict[str, Any]:
    plan: dict[str, Any] = (await client.get(f"/day-plans/{day}")).json()
    return plan


async def fixed(client: httpx.AsyncClient, day: str = DAY) -> list[tuple[str, str, str]]:
    """The day's commitments: title, start and end."""
    plan = await day_plan(client, day)
    return [(c["title"], c["starts_at"], c["ends_at"]) for c in plan["commitments"]]


async def plan_block(client: httpx.AsyncClient, start: str, end: str) -> httpx.Response:
    task = (await client.post("/tasks", json={"title": "Scales", "duration_minutes": 60})).json()
    block = {
        "task_id": task["id"],
        "starts_at": f"{DAY}T{start}:00Z",
        "ends_at": f"{DAY}T{end}:00Z",
    }
    body = {"day": DAY, "base_version": 0, "blocks": [block]}
    return await client.put(f"/day-plans/{DAY}", json=body)


async def test_repeats_cancelled_dates_and_clock_changes_are_right(
    client: httpx.AsyncClient,
) -> None:
    await imported(client, GOOGLE)
    choir = "Choir practice"
    assert await fixed(client, "2027-03-15") == [
        (choir, "2027-03-15T18:00:00Z", "2027-03-15T19:00:00Z")
    ]
    assert await fixed(client, "2027-03-22") == []  # moved to the next day
    assert await fixed(client, "2027-03-23") == [
        ("Choir practice (moved)", "2027-03-23T19:30:00Z", "2027-03-23T20:30:00Z")
    ]
    assert await fixed(client, "2027-03-29") == [  # 18:00 in London once the clocks have changed
        (choir, "2027-03-29T17:00:00Z", "2027-03-29T18:00:00Z")
    ]
    assert await fixed(client, "2027-04-05") == []
    assert await fixed(client, "2027-04-12") == []


async def test_an_all_day_event_is_shown_but_blocks_no_time(client: httpx.AsyncClient) -> None:
    trip = "UID:trip\nDTSTART;VALUE=DATE:20270108\nDTEND;VALUE=DATE:20270110\nSUMMARY:Trip"
    calendar = await imported(client, ics(trip))
    for day in ("2027-01-08", DAY):
        plan = await day_plan(client, day)
        assert plan["commitments"] == []
        [event] = plan["all_day_events"]
        assert event == {
            "id": event["id"],
            "calendar_id": calendar["id"],
            "title": "Trip",
            "first_day": "2027-01-08",
            "last_day": "2027-01-09",
        }
    assert (await day_plan(client, "2027-01-10"))["all_day_events"] == []
    assert (await plan_block(client, "10:00", "11:00")).json()["out_of_date"] is False


async def test_a_plan_that_overlaps_an_imported_event_is_refused(
    client: httpx.AsyncClient,
) -> None:
    calendar = await imported(client, ics(DENTIST))
    refused = await plan_block(client, "10:30", "11:30")
    assert refused.status_code == 422
    assert 'must not overlap "Dentist"' in refused.json()["detail"][0]["msg"]
    [commitment] = (await day_plan(client))["commitments"]
    assert commitment["calendar_id"] == calendar["id"]
    # It isn't one of the owner's own, so it can't be deleted on its own.
    assert (await client.get("/commitments")).json() == []
    path = f"/commitments/{commitment['commitment_id']}"
    assert (await client.delete(path)).status_code == 404


async def test_times_are_shown_for_the_owners_zone_and_a_time_without_one_is_read_in_it(
    client: httpx.AsyncClient,
) -> None:
    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    lunch = "UID:lunch\nDTSTART:20270110T130000\nDTEND:20270110T140000\nSUMMARY:Lunch"
    late = "UID:late\nDTSTART:20270109T200000Z\nDTEND:20270109T210000Z\nSUMMARY:Late call"
    await imported(client, ics(lunch, late))
    plan = await day_plan(client, "2027-01-10")
    assert plan["timezone"] == "Asia/Kolkata"
    assert [(c["title"], c["starts_at"]) for c in plan["commitments"]] == [
        ("Late call", "2027-01-09T20:00:00Z"),  # 01:30 on the 10th in India
        ("Lunch", "2027-01-10T07:30:00Z"),
    ]


async def test_importing_the_same_calendar_again_adds_nothing(
    client: httpx.AsyncClient, clock: Any
) -> None:
    first = await imported(client, ics(DENTIST))
    again = await upload(client, ics(DENTIST), name="Again", id=str(uuid4()))
    assert (again.status_code, again.json()) == (200, first)
    clock.now += timedelta(minutes=1)
    link = await add_link(client)
    assert (await add_link(client)).json() == link.json()
    assert (await client.get("/calendars")).json() == [first, link.json()]

    path = f"/calendars/{first['id']}/file"
    before = await day_plan(client)
    assert (await client.put(path, content=ics(DENTIST))).status_code == 200
    assert await day_plan(client) == before


async def test_a_newer_file_that_clashes_marks_the_day_out_of_date(
    client: httpx.AsyncClient,
) -> None:
    lunch = DENTIST.replace("dentist", "lunch").replace("Dentist", "Lunch").replace("T1", "T2")
    calendar = await imported(client, ics(DENTIST, lunch))
    planned = (await plan_block(client, "12:00", "13:00")).json()
    assert planned["out_of_date"] is False

    moved = DENTIST.replace("T100000", "T123000").replace("T110000", "T133000")
    path = f"/calendars/{calendar['id']}/file"
    assert (await client.put(path, content=ics(moved))).status_code == 200
    plan = await day_plan(client)
    assert plan["out_of_date"] is True
    assert plan["out_of_date_reasons"][0]["message"] == '"Scales" overlaps "Dentist"'
    # The same event has moved, and the one that is gone from the file is gone here.
    assert await fixed(client) == [("Dentist", "2027-01-09T12:30:00Z", "2027-01-09T13:30:00Z")]
    assert plan["blocks"] == planned["blocks"]


async def test_a_link_is_read_at_once_and_never_shown(
    client: httpx.AsyncClient, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    added = await add_link(client)
    assert added.status_code == 201
    calendar = added.json()
    assert calendar == {
        "id": calendar["id"],
        "name": "Work",
        "source": "link",
        "checked_at": "2027-01-09T06:00:00Z",
        "read_at": "2027-01-09T06:00:00Z",
        "read_until": "2028-01-10",
        "failure": None,
        "unreadable_events": [],
        "created_at": "2027-01-09T06:00:00Z",
        "change_number": calendar["change_number"],
        "deleted_at": None,
    }
    assert added.headers["location"] == f"/calendars/{calendar['id']}"
    assert await fixed(client) == [("Dentist", "2027-01-09T10:00:00Z", "2027-01-09T11:00:00Z")]
    out, err = capfd.readouterr()
    assert "/calendars/link" in out
    assert "s3cret" not in out + err + caplog.text


async def test_a_link_that_does_not_work_is_refused_with_the_reason(
    client: httpx.AsyncClient, site: Site
) -> None:
    site.answer = CalendarLinkError("the calendar answered with error 404")
    refused = await add_link(client)
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        [
            {
                "type": "calendar",
                "loc": ["body", "link"],
                "msg": "the calendar answered with error 404",
            }
        ],
    )
    site.answer = b"<html>Sign in</html>"
    assert "isn't a calendar file" in (await add_link(client)).json()["detail"][0]["msg"]
    assert (await client.get("/calendars")).json() == []


async def test_a_link_to_a_private_address_is_refused(
    anon: httpx.AsyncClient, client: httpx.AsyncClient
) -> None:
    anon.headers.update(client.headers)  # `client` has a stand-in for the web
    refused = await add_link(anon, "https://169.254.169.254/latest/meta-data")
    assert refused.status_code == 422
    assert "private network" in refused.json()["detail"][0]["msg"]


async def test_a_link_that_cannot_be_stored_is_refused(client: httpx.AsyncClient) -> None:
    assert (await add_link(client, LINK + "\x00")).status_code == 422


async def test_an_event_that_cannot_be_understood_is_listed_and_kept_as_it_was(
    client: httpx.AsyncClient,
) -> None:
    calendar = await imported(client, ics(DENTIST))
    broken = DENTIST.replace("DTEND:20270109T110000Z", "DTEND:20270109T090000Z")
    response = await client.put(f"/calendars/{calendar['id']}/file", content=ics(broken))
    [problem] = response.json()["unreadable_events"]
    assert problem["title"] == "Dentist"
    assert "can't be understood" in problem["reason"]
    assert await fixed(client) == [("Dentist", "2027-01-09T10:00:00Z", "2027-01-09T11:00:00Z")]


async def test_a_bad_newer_file_changes_nothing(client: httpx.AsyncClient) -> None:
    calendar = await imported(client, ics(DENTIST))
    path = f"/calendars/{calendar['id']}"
    refused = await client.put(f"{path}/file", content=b"not a calendar")
    assert (refused.status_code, refused.json()["detail"][0]["loc"]) == (422, ["body"])
    assert (await client.get(path)).json() == calendar
    assert len(await fixed(client)) == 1


async def test_past_days_keep_what_happened(client: httpx.AsyncClient, clock: Any) -> None:
    calendar = await imported(client, ics(DENTIST))
    clock.now += timedelta(days=1)
    await client.put(f"/calendars/{calendar['id']}/file", content=ics())
    assert len(await fixed(client)) == 1


async def test_a_deleted_calendar_takes_its_events_with_it(client: httpx.AsyncClient) -> None:
    calendar = (await add_link(client)).json()
    path = f"/calendars/{calendar['id']}"
    deleted = (await client.delete(path)).json()
    assert deleted["deleted_at"] is not None
    assert deleted["change_number"] > calendar["change_number"]
    assert (await client.delete(path)).json() == deleted
    assert (await client.get(path)).json() == deleted
    assert (await client.get("/calendars")).json() == []
    assert await fixed(client) == []
    assert (await client.put(f"{path}/file", content=ics(DENTIST))).status_code == 409
    # The link can be added again, as a new calendar.
    assert (await add_link(client)).status_code == 201
    assert len(await fixed(client)) == 1


async def test_a_calendar_from_a_link_cannot_get_a_file(client: httpx.AsyncClient) -> None:
    calendar = (await add_link(client)).json()
    response = await client.put(f"/calendars/{calendar['id']}/file", content=ics())
    assert response.status_code == 409


async def test_an_id_used_for_another_calendar_is_refused(client: httpx.AsyncClient) -> None:
    calendar = await imported(client, ics(DENTIST))
    assert (await upload(client, ics(), id=calendar["id"])).status_code == 409


async def test_awkward_events_are_stored(client: httpx.AsyncClient) -> None:
    now = datetime(2027, 1, 9, tzinfo=UTC)
    midnight = f"UID:m\nDTSTART:{now:%Y%m%dT%H%M%SZ}\nSUMMARY:At midnight"
    forever = "UID:f\nDTSTART:00030101T000000Z\nDTEND:20280101T000000Z\nSUMMARY:" + "x" * 300
    ages = "UID:a\nDTSTART;VALUE=DATE:19000101\nDTEND;VALUE=DATE:22000101"
    await imported(client, ics(midnight, forever, ages))
    plan = await day_plan(client)
    assert [c["title"] for c in plan["commitments"]] == ["x" * 199 + "…", "At midnight"]
    assert [e["title"] for e in plan["all_day_events"]] == ["(no title)"]


async def test_an_account_has_a_limited_number_of_calendars(client: httpx.AsyncClient) -> None:
    calendars = [await imported(client, ics(DENTIST.replace("dentist", str(n)))) for n in range(20)]
    for refused in (await upload(client, ics()), await add_link(client)):
        assert refused.status_code == 409
        assert "at most 20 imported calendars" in refused.json()["detail"]
    # What is there can still be sent again and replaced, and removing one makes room.
    assert (await upload(client, ics(DENTIST.replace("dentist", "0")))).status_code == 200
    path = f"/calendars/{calendars[0]['id']}"
    assert (await client.put(f"{path}/file", content=ics(DENTIST))).status_code == 200
    assert (await client.delete(path)).status_code == 200
    assert (await add_link(client)).status_code == 201


async def test_an_account_has_a_limited_number_of_events(
    client: httpx.AsyncClient, clock: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("assistant_planner.calendars.MAX_EVENTS_OF_ACCOUNT", 5)

    def daily(count: int) -> bytes:
        return ics(f"{DENTIST}\nRRULE:FREQ=DAILY;COUNT={count}")

    first = await imported(client, daily(3))
    path = f"/calendars/{first['id']}/file"
    second = await imported(client, ics(DENTIST))
    for refused in (await upload(client, daily(2)), await client.put(path, content=daily(5))):
        assert refused.status_code == 409
        assert "more than 5 events together" in refused.json()["detail"]
    assert len(await fixed(client)) == 2
    assert (await client.get(path.removesuffix("/file"))).json() == first
    assert (await client.get(f"/calendars/{second['id']}")).json() == second
    # The new events take the place of the old ones, so only the past ones count as well.
    clock.now += timedelta(days=1)
    assert (await client.put(path, content=daily(4))).status_code == 200
    assert (await client.put(path, content=daily(5))).status_code == 409


async def test_only_a_few_calendars_are_read_at_once(client: httpx.AsyncClient) -> None:
    imports = [
        asyncio.create_task(upload(client, ics(DENTIST.replace("dentist", str(n)))))
        for n in range(6)
    ]
    most = 0
    while not all(each.done() for each in imports):
        most = max(most, len(active_children()))
        await asyncio.sleep(0.005)
    assert [(await each).status_code for each in imports] == [201] * 6
    assert 1 <= most <= 2


async def test_a_file_that_is_too_big_is_refused(client: httpx.AsyncClient) -> None:
    assert (await upload(client, bytes(MAX_CALENDAR_BYTES + 1))).status_code == 413


@pytest.mark.parametrize("name", ["", "x" * 201, "Not storable \x00"])
async def test_a_calendar_needs_a_sensible_name(client: httpx.AsyncClient, name: str) -> None:
    assert (await upload(client, ics(), name=name)).status_code == 422
    response = await client.post("/calendars/link", json={"name": name, "link": LINK})
    assert response.status_code == 422


async def test_unknown_calendars_are_404(client: httpx.AsyncClient) -> None:
    path = f"/calendars/{uuid4()}"
    assert (await client.get(path)).status_code == 404
    assert (await client.delete(path)).status_code == 404
    assert (await client.put(f"{path}/file", content=ics())).status_code == 404
