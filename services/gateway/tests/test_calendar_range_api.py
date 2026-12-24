"""Reading many days of the calendar at once, as the app's week and month views do."""

from datetime import UTC, date, datetime, timedelta
from random import Random
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from hypothesis import HealthCheck, Phase, given, settings
from hypothesis import strategies as st
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.testing import ADA, signed_in
from assistant_database.testing import truncate
from assistant_journal.models import Base as Journal
from assistant_planner.models import Base as Planner
from assistant_reminders.models import Base as Reminders

FRIDAY, SATURDAY, SUNDAY, MONDAY = "2027-01-08", "2027-01-09", "2027-01-10", "2027-01-11"
ICS = b"""BEGIN:VCALENDAR\r
VERSION:2.0\r
BEGIN:VEVENT\r
UID:trip\r
DTSTART;VALUE=DATE:20270108\r
DTEND;VALUE=DATE:20270110\r
SUMMARY:Trip\r
END:VEVENT\r
BEGIN:VEVENT\r
UID:tickets\r
DTSTART:20270110T183000Z\r
DTEND:20270110T183000Z\r
SUMMARY:Tickets on sale\r
END:VEVENT\r
END:VCALENDAR\r
"""


async def send(client: httpx.AsyncClient, method: str, path: str, **body: Any) -> Any:
    response = await client.request(method, path, json=body or None)
    assert response.is_success, response.text
    return response.json()


async def add_task(client: httpx.AsyncClient, title: str, minutes: int = 60) -> str:
    task = await send(client, "POST", "/tasks", title=title, duration_minutes=minutes)
    return str(task["id"])


async def plan(
    client: httpx.AsyncClient, day: str, *lines: tuple[str, str, str]
) -> list[dict[str, Any]]:
    """Submit a day's first plan, with times in UTC, and return its blocks."""
    blocks = [
        {"task_id": task, "starts_at": f"{day}T{start}:00Z", "ends_at": f"{day}T{end}:00Z"}
        for task, start, end in lines
    ]
    path = f"/day-plans/{day}"
    made: list[dict[str, Any]] = (
        await send(client, "PUT", path, day=day, base_version=0, blocks=blocks)
    )["blocks"]
    return made


async def read(client: httpx.AsyncClient, first_day: str, last_day: str) -> list[dict[str, Any]]:
    response = await client.get("/day-plans", params={"first_day": first_day, "last_day": last_day})
    assert response.status_code == 200, response.text
    days: list[dict[str, Any]] = response.json()
    return days


async def one_by_one(
    client: httpx.AsyncClient, first_day: str, last_day: str
) -> list[dict[str, Any]]:
    first, last = date.fromisoformat(first_day), date.fromisoformat(last_day)
    return [
        await send(client, "GET", f"/day-plans/{first + timedelta(days=n)}")
        for n in range((last - first).days + 1)
    ]


async def test_each_day_holds_what_happens_on_it(client: httpx.AsyncClient) -> None:
    task = await add_task(client, "Practise scales")
    await plan(client, SATURDAY, (task, "09:00", "10:00"))
    await send(
        client,
        "POST",
        "/commitments",
        title="Night shift",
        starts_at=f"{SATURDAY}T22:00:00Z",
        ends_at=f"{SUNDAY}T06:00:00Z",
    )
    await send(client, "POST", "/reminders", title="Bins out", due_at=f"{MONDAY}T00:00:00Z")
    assert (await client.post("/calendars/file?name=Mine", content=ICS)).status_code == 201

    days = await read(client, FRIDAY, MONDAY)
    assert [
        (
            day["day"],
            day["version"],
            [b["title"] for b in day["blocks"]],
            [c["title"] for c in day["commitments"]],
            [e["title"] for e in day["all_day_events"]],
            [r["title"] for r in day["reminders"]],
        )
        for day in days
    ] == [
        (FRIDAY, 0, [], [], ["Trip"], []),
        (SATURDAY, 1, ["Practise scales"], ["Night shift"], ["Trip"], []),
        (SUNDAY, 0, [], ["Night shift", "Tickets on sale"], [], []),
        (MONDAY, 0, [], [], [], ["Bins out"]),
    ]


async def test_each_day_says_why_it_is_out_of_date_as_when_read_alone(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, essay, run = [await add_task(client, t, 120) for t in ("Scales", "Essay", "Run")]
    [missed, _] = await plan(
        client, SATURDAY, (scales, "09:00", "10:00"), (essay, "19:00", "20:00")
    )
    await plan(client, SUNDAY, (essay, "09:00", "10:00"))
    await plan(client, MONDAY, (run, "09:00", "10:00"), (scales, "10:30", "11:30"))
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)
    await send(client, "PUT", f"/blocks/{missed['id']}/check-in", outcome="didnt_start")
    await send(
        client,
        "POST",
        "/commitments",
        title="Dentist",
        starts_at=f"{MONDAY}T09:30:00Z",
        ends_at=f"{MONDAY}T10:15:00Z",
        repeats="weekly",
    )
    await client.post("/calendars/file?name=Mine", content=ICS)
    await send(client, "POST", "/reminders", title="Bins out", due_at=f"{SATURDAY}T18:30:00Z")
    # On this clock Saturday's last block is on Sunday, and Sunday starts as the tickets go on sale.
    await send(client, "PATCH", "/settings", timezone="Asia/Kolkata", max_block_minutes=45)

    days = await read(client, "2027-01-04", "2027-02-14")
    assert len(days) == 42
    assert days == await one_by_one(client, "2027-01-04", "2027-02-14")

    by_day = {day["day"]: day for day in days}
    reasons = {
        day: {reason["reason"] for reason in by_day[day]["out_of_date_reasons"]}
        for day in by_day
        if by_day[day]["out_of_date"]
    }
    assert reasons == {
        SATURDAY: {"missed_block", "broken_rule"},
        SUNDAY: {"broken_rule"},
        MONDAY: {"commitment_clash", "broken_rule"},
    }
    assert [b["title"] for b in by_day[SUNDAY]["blocks_of_other_days"]] == ["Essay"]
    assert [r["title"] for r in by_day[SUNDAY]["reminders"]] == ["Bins out"]
    assert [c["title"] for c in by_day[MONDAY]["commitments"]] == ["Tickets on sale", "Dentist"]
    assert [c["title"] for c in by_day["2027-02-08"]["commitments"]] == ["Dentist"]


def random_calendar(random: Random, first: date) -> bytes:
    """Events around six weeks from `first`: timed ones, some with no length, and all-day ones."""
    events = []
    for n in range(25):
        day = first + timedelta(days=random.randint(-3, 44))
        if random.random() < 0.4:
            end = day + timedelta(days=random.randint(1, 5))
            times = f"DTSTART;VALUE=DATE:{day:%Y%m%d}\nDTEND;VALUE=DATE:{end:%Y%m%d}"
        else:
            # Often exactly at midnight on one of the clocks used.
            hour = random.choice([0, 4, 5, 23, random.randint(0, 23)])
            starts = datetime(day.year, day.month, day.day, hour, tzinfo=UTC)
            ends = starts + timedelta(hours=random.choice([0, 1, 30]))
            times = f"DTSTART:{starts:%Y%m%dT%H%M%SZ}\nDTEND:{ends:%Y%m%dT%H%M%SZ}"
        events.append(f"BEGIN:VEVENT\nUID:{n}\n{times}\nSUMMARY:Event {n}\nEND:VEVENT\n")
    text = f"BEGIN:VCALENDAR\nVERSION:2.0\n{''.join(events)}END:VCALENDAR\n"
    return text.replace("\n", "\r\n").encode()


@settings(
    max_examples=4,
    deadline=None,
    derandomize=True,
    phases=[Phase.generate],
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)
@given(random=st.randoms(use_true_random=True))
async def test_generated_weeks_read_the_same_across_changes_of_clock_and_zone(
    client: httpx.AsyncClient, app: FastAPI, engine: AsyncEngine, clock: Any, random: Random
) -> None:
    await truncate(engine, Journal.metadata, Planner.metadata, Reminders.metadata)
    # The clocks change on 14 March in New York and on 28 March in London.
    first, first_day, last_day = date(2027, 3, 1), "2027-03-01", "2027-04-11"
    clock.now = datetime(2027, 3, 1, 6, tzinfo=UTC)
    # The sign-in from January has ended: nobody used it for 30 days.
    cookie = await signed_in(app.state.accounts, app.state.sign_ins, ADA, clock.now)
    client.headers["Cookie"] = f"sign_in={cookie}"
    every_hour = {"start": "00:00", "end": "23:59"}
    weekdays = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    await send(client, "PATCH", "/settings", planning_hours=dict.fromkeys(weekdays, every_hour))
    tasks = [await add_task(client, f"Task {n}", 600) for n in range(4)]
    planned = []
    for n in sorted(random.sample(range(1, 42), 15)):
        hours = random.sample([2, 5, 9, 14, 19, 21], 3)
        lines = [(random.choice(tasks), f"{h:02}:00", f"{h + 1:02}:00") for h in hours]
        planned += await plan(client, str(first + timedelta(days=n)), *lines)
    for n in range(4):
        starts = datetime(2027, 2, 20, tzinfo=UTC) + timedelta(hours=random.randint(0, 900))
        await send(
            client,
            "POST",
            "/commitments",
            title=f"Commitment {n}",
            starts_at=starts.isoformat(),
            ends_at=(starts + timedelta(hours=random.randint(1, 30))).isoformat(),
            repeats=random.choice(["weekly", None]),
        )
    for n in range(15):
        due = datetime(2027, 3, 1, tzinfo=UTC) + timedelta(hours=random.randint(0, 1100))
        await send(client, "POST", "/reminders", title=f"Reminder {n}", due_at=due.isoformat())
    calendar = await client.post(
        "/calendars/file?name=Mine", content=random_calendar(random, first)
    )
    assert calendar.status_code == 201, calendar.text
    for block in random.sample(planned, 5):
        await send(client, "POST", f"/blocks/{block['id']}/pin")

    clock.now = datetime(2027, 3, 20, 12, tzinfo=UTC)
    started = [b for b in planned if datetime.fromisoformat(b["starts_at"]) < clock.now]
    for block in random.sample(started, 5):
        answers: list[dict[str, Any]] = [
            {"outcome": "didnt_start"},
            {"outcome": "done", "actual_minutes": 400},
        ]
        answer = random.choice(answers)
        await send(client, "PUT", f"/blocks/{block['id']}/check-in", **answer)

    in_london = await read(client, first_day, last_day)
    assert in_london == await one_by_one(client, first_day, last_day)
    await send(client, "PATCH", "/settings", timezone="America/New_York", max_block_minutes=45)
    in_new_york = await read(client, first_day, last_day)
    assert in_new_york == await one_by_one(client, first_day, last_day)

    # Otherwise the comparisons above could be of empty days.
    for kind in ("blocks", "commitments", "all_day_events", "reminders", "out_of_date_reasons"):
        assert any(day[kind] for day in in_london), kind
    assert any(day["blocks_of_other_days"] for day in in_new_york)


async def test_a_very_full_calendar_gives_a_limited_answer_that_says_so(
    client: httpx.AsyncClient,
) -> None:
    task = await add_task(client, "Practise scales", 600)
    await plan(client, SUNDAY, (task, "09:00", "10:00"), (task, "10:30", "11:30"))
    dentist = f"{SUNDAY}T20:00:00Z", f"{SUNDAY}T21:00:00Z"
    await send(
        client, "POST", "/commitments", title="Dentist", starts_at=dentist[0], ends_at=dentist[1]
    )
    long = "DTSTART:20270108T000000Z\nDTEND:20270301T000000Z"
    all_day = "DTSTART;VALUE=DATE:20270108\nDTEND;VALUE=DATE:20270301"
    events = "".join(
        f"BEGIN:VEVENT\nUID:{kind[:12]}{n}\n{kind}\nSUMMARY:Event {n}\nEND:VEVENT\n"
        for kind in (long, all_day)
        for n in range(150)
    )
    content = f"BEGIN:VCALENDAR\nVERSION:2.0\n{events}END:VCALENDAR\n".replace("\n", "\r\n")
    assert (await client.post("/calendars/file?name=Full", content=content)).status_code == 201

    days = await read(client, "2027-01-07", "2027-02-17")
    assert days == await one_by_one(client, "2027-01-07", "2027-02-17")
    empty, friday, _, sunday, *_ = days
    assert empty["events_left_out"] == 0
    assert (len(friday["commitments"]), len(friday["all_day_events"])) == (100, 100)
    assert friday["events_left_out"] == 100
    # The owner's own is there, although it is the last.
    assert (len(sunday["commitments"]), sunday["events_left_out"]) == (100, 101)
    assert sunday["commitments"][-1]["title"] == "Dentist"
    assert len(sunday["out_of_date_reasons"]) == 100

    # Those left out still count.
    block = {"task_id": task, "starts_at": f"{MONDAY}T09:00:00Z", "ends_at": f"{MONDAY}T10:00:00Z"}
    refused = await client.put(
        f"/day-plans/{MONDAY}", json={"day": MONDAY, "base_version": 0, "blocks": [block]}
    )
    assert (refused.status_code, len(refused.json()["detail"])) == (422, 100)


async def test_more_days_take_no_more_database_queries(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    task = await add_task(client, "Practise scales", 600)
    for day in (SATURDAY, SUNDAY, MONDAY):
        await plan(client, day, (task, "09:00", "10:00"))
    await send(client, "PATCH", "/settings", max_block_minutes=45)  # so rules are checked again
    statements: list[str] = []

    def count(_connection: object, _cursor: object, statement: str, *_rest: object) -> None:
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", count)
    try:
        await read(client, SATURDAY, SATURDAY)
        for_one_day = len(statements)
        statements.clear()
        days = await read(client, "2027-01-04", "2027-02-14")
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", count)
    assert [day["day"] for day in days if day["out_of_date"]] == [SATURDAY, SUNDAY, MONDAY]
    assert len(statements) == for_one_day


async def test_one_day_can_be_read_as_a_range(client: httpx.AsyncClient) -> None:
    assert await read(client, SATURDAY, SATURDAY) == await one_by_one(client, SATURDAY, SATURDAY)


@pytest.mark.parametrize(
    ("first_day", "last_day", "problem"),
    [
        (SATURDAY, FRIDAY, "last_day is before first_day"),
        ("2027-01-04", "2027-02-15", "at most 42 days can be read at once"),
    ],
)
async def test_a_range_that_makes_no_sense_or_is_too_long_is_refused(
    client: httpx.AsyncClient, first_day: str, last_day: str, problem: str
) -> None:
    response = await client.get("/day-plans", params={"first_day": first_day, "last_day": last_day})
    assert (response.status_code, response.json()) == (422, {"detail": problem})


@pytest.mark.parametrize(
    "params",
    [
        {},
        {"first_day": SATURDAY},
        {"last_day": SATURDAY},
        {"first_day": "0001-01-01", "last_day": "0001-01-02"},
        {"first_day": "9999-11-30", "last_day": "9999-12-01"},
        {"first_day": "someday", "last_day": SATURDAY},
    ],
)
async def test_both_days_are_needed_and_must_be_ones_that_can_be_planned(
    client: httpx.AsyncClient, params: dict[str, str]
) -> None:
    assert (await client.get("/day-plans", params=params)).status_code == 422
