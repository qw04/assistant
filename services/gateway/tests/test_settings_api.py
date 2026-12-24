"""Reading and changing the planner's settings, and what a change does to what is there."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_planner.calendars import CalendarStore
from gateway.app import create_app

SATURDAY = "2027-01-09"
SUNDAY = "2027-01-10"
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


async def change(client: httpx.AsyncClient, **settings: Any) -> dict[str, Any]:
    response = await client.patch("/settings", json=settings)
    assert response.status_code == 200, response.text
    changed: dict[str, Any] = response.json()
    return changed


async def read(client: httpx.AsyncClient, path: str) -> Any:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


async def add(client: httpx.AsyncClient, title: str = "Practise scales", minutes: int = 60) -> str:
    body = {"title": title, "duration_minutes": minutes}
    task_id: str = (await client.post("/tasks", json=body)).json()["id"]
    return task_id


async def submit(
    client: httpx.AsyncClient, version: int, *blocks: tuple[str, str, str], day: str = SATURDAY
) -> httpx.Response:
    """Each block is a task and the UTC times it starts and ends, such as 09:00."""
    body = {
        "day": day,
        "base_version": version,
        "blocks": [
            {"task_id": task, "starts_at": f"{day}T{start}Z", "ends_at": f"{day}T{end}Z"}
            for task, start, end in blocks
        ],
    }
    return await client.put(f"/day-plans/{day}", json=body)


def messages(refused: httpx.Response) -> list[str]:
    assert refused.status_code == 422, refused.text
    return [problem["msg"] for problem in refused.json()["detail"]]


async def broken(client: httpx.AsyncClient, day: str = SATURDAY) -> list[tuple[str, str]]:
    """Why the day is out of date: each reason and its message."""
    plan = await read(client, f"/day-plans/{day}")
    assert plan["out_of_date"] == bool(plan["out_of_date_reasons"])
    return [(r["reason"], r["message"]) for r in plan["out_of_date_reasons"]]


async def test_the_starting_values(client: httpx.AsyncClient) -> None:
    nine_to_nine = {"start": "09:00:00", "end": "21:00:00"}
    assert await read(client, "/settings") == {
        "timezone": "Europe/London",
        "planning_hours": dict.fromkeys(WEEKDAYS, nine_to_nine),
        "break_minutes": 10,
        "min_block_minutes": 25,
        "max_block_minutes": 90,
        "change_number": None,
    }


async def test_only_what_is_sent_changes(client: httpx.AsyncClient) -> None:
    before = await read(client, "/settings")
    changed = await change(
        client,
        break_minutes=0,
        planning_hours={"saturday": {"start": "10:30", "end": "12:00"}, "sunday": None},
    )
    hours = before["planning_hours"] | {
        "saturday": {"start": "10:30:00", "end": "12:00:00"},
        "sunday": None,
    }
    expected = before | {"break_minutes": 0, "planning_hours": hours}
    assert changed == expected | {"change_number": changed["change_number"]}
    assert await read(client, "/settings") == changed

    # Sending it again takes no new change number.
    assert await change(client, break_minutes=0) == changed
    later = await change(client, max_block_minutes=120)
    assert later["change_number"] > changed["change_number"]
    assert later["planning_hours"] == hours


@pytest.mark.parametrize(
    ("bad", "field"),
    [
        ({"min_block_minutes": 91}, "min_block_minutes"),
        ({"max_block_minutes": 24}, "max_block_minutes"),
        ({"min_block_minutes": 60, "max_block_minutes": 30}, "min_block_minutes"),
    ],
)
async def test_block_lengths_that_do_not_fit_together_name_a_field_that_was_sent(
    client: httpx.AsyncClient, bad: dict[str, int], field: str
) -> None:
    refused = await client.patch("/settings", json=bad)
    assert refused.status_code == 422
    assert [problem["loc"] for problem in refused.json()["detail"]] == [["body", field]]


@pytest.mark.parametrize(
    ("bad", "message"),
    [
        ({"timezone": "Mars/Olympus_Mons"}, "unknown time zone 'Mars/Olympus_Mons'"),
        ({"timezone": "../etc/passwd"}, "unknown time zone"),
        ({"timezone": "localtime"}, "unknown time zone"),
        ({"timezone": None}, "timezone can't be null"),
        ({"break_minutes": -1}, "greater than or equal to 0"),
        ({"break_minutes": None}, "break_minutes can't be null"),
        ({"min_block_minutes": 0}, "greater than or equal to 1"),
        ({"max_block_minutes": 1441}, "less than or equal to 1440"),
        ({"min_block_minutes": 91}, "the shortest block (91 minutes) must not be longer than"),
        ({"max_block_minutes": 24}, "must not be longer than the longest (24 minutes)"),
        (
            {"planning_hours": {"monday": {"start": "21:00", "end": "09:00"}}},
            "end must be after start",
        ),
        (
            {"planning_hours": {"monday": {"start": "09:00", "end": "09:00"}}},
            "end must be after start",
        ),
        (
            {"planning_hours": {"monday": {"start": "09:00:30", "end": "21:00"}}},
            "must be a whole minute",
        ),
        (
            {"planning_hours": {"monday": {"start": "09:00Z", "end": "21:00"}}},
            "must have no time zone",
        ),
        ({"planning_hours": {"funday": None}}, "Input should be 'monday', 'tuesday'"),
        ({"planning_hours": None}, "planning_hours can't be null"),
        ({}, "send at least one field to change"),
        ({"location": "Liverpool"}, "Extra inputs are not permitted"),
    ],
)
async def test_bad_values_are_refused_with_a_clear_message(
    client: httpx.AsyncClient, bad: dict[str, Any], message: str
) -> None:
    before = await read(client, "/settings")
    refused = await client.patch("/settings", json=bad)
    assert message in " ".join(messages(refused))
    assert await read(client, "/settings") == before


async def test_plans_are_checked_against_the_settings(client: httpx.AsyncClient) -> None:
    task = await add(client, minutes=300)
    await change(
        client,
        planning_hours={"saturday": {"start": "10:00", "end": "14:00"}, "sunday": None},
        break_minutes=30,
        min_block_minutes=45,
        max_block_minutes=60,
    )
    refused = await submit(
        client,
        0,
        (task, "09:00", "10:00"),
        (task, "10:20", "10:50"),
        (task, "11:30", "12:45"),
    )
    assert messages(refused) == [
        "must be inside planning hours, 2027-01-09T10:00:00+00:00 to 2027-01-09T14:00:00+00:00",
        "must be at least 45 minutes long",
        "must be at most 60 minutes long",
        "must start at least 30 minutes after a block",
    ]
    [no_hours] = messages(await submit(client, 0, (task, "10:00", "11:00"), day=SUNDAY))
    assert no_hours == "must be on a day with planning hours, and Sunday has none"
    assert (await submit(client, 0, (task, "10:00", "11:00"))).status_code == 200


async def test_a_planner_is_told_the_rules_of_the_day(client: httpx.AsyncClient) -> None:
    await change(
        client,
        planning_hours={"saturday": {"start": "10:00", "end": "14:00"}, "sunday": None},
        break_minutes=15,
    )
    assert (await read(client, f"/day-plans/{SATURDAY}/inputs"))["rules"] == {
        "hours_start": "2027-01-09T10:00:00Z",
        "hours_end": "2027-01-09T14:00:00Z",
        "break_minutes": 15,
        "min_block_minutes": 25,
        "max_block_minutes": 90,
    }
    sunday = (await read(client, f"/day-plans/{SUNDAY}/inputs"))["rules"]
    assert (sunday["hours_start"], sunday["hours_end"]) == (None, None)


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        (
            {"planning_hours": {"saturday": {"start": "10:00", "end": "21:00"}}},
            [
                '"Practise scales" must be inside planning hours, '
                "2027-01-09T10:00:00+00:00 to 2027-01-09T21:00:00+00:00"
            ],
        ),
        (
            {"planning_hours": {"saturday": None}},
            [
                '"Practise scales" must be on a day with planning hours, and Saturday has none',
                '"Tidy desk" must be on a day with planning hours, and Saturday has none',
            ],
        ),
        ({"max_block_minutes": 50}, ['"Practise scales" must be at most 50 minutes long']),
        ({"min_block_minutes": 45}, []),  # the desk takes 30 minutes in all, so that is fine
        ({"break_minutes": 20}, ['"Tidy desk" must start at least 20 minutes after a block']),
        ({"planning_hours": {"sunday": None}}, []),
    ],
)
async def test_a_change_that_breaks_a_plan_marks_the_day_and_moves_nothing(
    client: httpx.AsyncClient, changes: dict[str, Any], expected: list[str]
) -> None:
    task, desk = await add(client), await add(client, "Tidy desk", 30)
    blocks = [(task, "09:00", "10:00"), (desk, "10:10", "10:40")]
    before = (await submit(client, 0, *blocks)).json()
    assert await broken(client) == []

    await change(client, **changes)
    assert await broken(client) == [("broken_rule", message) for message in expected]
    after = await read(client, f"/day-plans/{SATURDAY}")
    assert (after["version"], after["blocks"]) == (before["version"], before["blocks"])

    # The mark means that the plan would be refused now, and goes once the rules fit again.
    again = await submit(client, 1, *blocks)
    assert (again.status_code == 200) == (expected == [])
    await change(
        client,
        planning_hours={"saturday": {"start": "09:00", "end": "21:00"}},
        max_block_minutes=90,
        break_minutes=10,
    )
    assert await broken(client) == []


async def test_blocks_that_started_or_are_pinned_are_left_out_of_the_new_rules(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, minutes=180)
    blocks = [(task, "09:00", "10:00"), (task, "10:10", "11:10"), (task, "12:00", "13:00")]
    plan = (await submit(client, 0, *blocks)).json()
    clock.now = datetime(2027, 1, 9, 10, 20, tzinfo=UTC)
    await client.post(f"/blocks/{plan['blocks'][2]['id']}/pin")

    await change(
        client,
        planning_hours={"saturday": {"start": "14:00", "end": "20:00"}},
        break_minutes=60,
        max_block_minutes=45,
    )
    assert await broken(client) == []
    # Nor do they stop the rest of the day from being planned.
    twice = await submit(client, 1, *blocks, blocks[2])
    assert messages(twice) == ["must start at least 60 minutes after a block"]
    more = await submit(client, 1, *blocks, (task, "14:00", "14:45"))
    assert more.status_code == 200, more.text
    early = await submit(client, 2, *blocks, (task, "13:59", "14:44"))
    assert messages(early) == [
        "must be inside planning hours, 2027-01-09T14:00:00+00:00 to 2027-01-09T20:00:00+00:00",
        "must start at least 60 minutes after a block",
    ]


async def test_a_change_of_zone_moves_planning_hours_to_its_clock_and_blocks_stay(
    client: httpx.AsyncClient,
) -> None:
    task = await add(client)
    before = (await submit(client, 0, (task, "16:00", "17:00"))).json()
    reminder = (
        await client.post("/reminders", json={"title": "Bins", "due_at": "2027-01-09T19:00:00Z"})
    ).json()

    assert (await change(client, timezone="Asia/Kolkata"))["timezone"] == "Asia/Kolkata"
    plan = await read(client, f"/day-plans/{SATURDAY}")
    assert plan["timezone"] == "Asia/Kolkata"
    assert plan["blocks"] == before["blocks"]
    assert await broken(client) == [  # 21:30 to 22:30 in India
        (
            "broken_rule",
            '"Practise scales" must be inside planning hours, '
            "2027-01-09T09:00:00+05:30 to 2027-01-09T21:00:00+05:30",
        )
    ]
    # 19:00 in London is 00:30 on Sunday in India.
    assert plan["reminders"] == []
    assert (await read(client, f"/day-plans/{SUNDAY}"))["reminders"] == [reminder]
    assert (await submit(client, 1, (task, "03:30", "04:30"))).status_code == 422  # in the past
    assert (await submit(client, 1, (task, "14:00", "15:00"))).status_code == 200


async def test_a_block_left_in_the_next_day_by_a_change_of_zone_still_takes_its_time(
    client: httpx.AsyncClient,
) -> None:
    await change(client, planning_hours={"sunday": {"start": "00:00", "end": "21:00"}})
    task = await add(client, minutes=120)
    assert (await submit(client, 0, (task, "19:00", "20:00"))).status_code == 200
    await change(client, timezone="Asia/Kolkata")  # now 00:30 to 01:30 on Sunday
    body: dict[str, Any] = {
        "day": SUNDAY,
        "base_version": 0,
        "blocks": [
            {
                "task_id": task,
                "starts_at": "2027-01-09T19:30:00Z",
                "ends_at": "2027-01-09T20:30:00Z",
            }
        ],
    }
    path = f"/day-plans/{SUNDAY}"
    too_close = [
        'must be at least 10 minutes from "Practise scales" in the plan for 2027-01-09, '
        "2027-01-10T00:30:00+05:30 to 2027-01-10T01:30:00+05:30"
    ]
    assert messages(await client.put(path, json=body)) == too_close
    [shown] = (await read(client, f"{path}/inputs"))["current"]["blocks_of_other_days"]
    assert (shown["day"], shown["starts_at"]) == (SATURDAY, "2027-01-09T19:00:00Z")
    [planned] = body["blocks"]
    planned |= {"starts_at": "2027-01-09T20:09:00Z", "ends_at": "2027-01-09T21:09:00Z"}
    assert messages(await client.put(path, json=body)) == too_close
    planned |= {"starts_at": "2027-01-09T20:10:00Z", "ends_at": "2027-01-09T21:10:00Z"}
    assert (await client.put(path, json=body)).status_code == 200

    # Pinned, it is still said to clash with something fixed at that time.
    [block] = (await read(client, f"/day-plans/{SATURDAY}"))["blocks"]
    await client.post(f"/blocks/{block['id']}/pin")
    flight = {
        "title": "Flight",
        "starts_at": "2027-01-09T19:00:00Z",
        "ends_at": "2027-01-09T22:00:00Z",
    }
    await client.post("/commitments", json=flight)
    assert await broken(client) == [("commitment_clash", '"Practise scales" overlaps "Flight"')]
    assert (await read(client, f"/day-plans/{SATURDAY}"))["commitments"] == []


async def deadlines(client: httpx.AsyncClient) -> dict[str, str | None]:
    return {task["occurs_on"]: task["deadline"] for task in await read(client, "/tasks")}


async def test_repeating_tasks_follow_a_change_of_zone(client: httpx.AsyncClient) -> None:
    daily = {
        "title": "Practise scales",
        "duration_minutes": 60,
        "repeats": "daily",
        "first_day": SATURDAY,
        "deadline_time": "20:30",
    }
    await client.post("/repeating-tasks", json=daily)
    await client.post(
        "/repeating-tasks",
        json=daily | {"title": "Stretch", "repeats": "weekly", "deadline_time": None},
    )
    scales = [t for t in await read(client, "/tasks") if t["title"] == "Practise scales"]
    renamed, moved, done, gone, *_ = [f"/tasks/{t['id']}" for t in scales]
    await client.patch(renamed, json={"title": "Practise arpeggios"})
    await client.patch(moved, json={"deadline": "2027-01-10T12:00:00Z"})
    await client.post(f"{done}/complete")
    await client.patch(gone, json={"deadline": None})
    before = {t["id"]: t for t in await read(client, "/tasks")}

    changed = await change(client, timezone="Asia/Kolkata")
    after = {t["id"]: t for t in await read(client, "/tasks")}
    assert [after[t["id"]]["deadline"] for t in scales] == [
        "2027-01-09T15:00:00Z",  # 20:30 in India, though its title was changed
        "2027-01-10T12:00:00Z",  # the owner's own choice
        "2027-01-11T20:30:00Z",  # finished
        None,
        "2027-01-13T15:00:00Z",
        "2027-01-14T15:00:00Z",
        "2027-01-15T15:00:00Z",
    ]
    numbered = {key for key, t in after.items() if t["change_number"] == changed["change_number"]}
    assert numbered == {key for key, t in after.items() if t["deadline"] != before[key]["deadline"]}

    await change(client, timezone="Europe/London")
    back = {t["id"]: t["deadline"] for t in await read(client, "/tasks")}
    assert back == {key: t["deadline"] for key, t in before.items()}


async def test_deadlines_that_passed_stay_as_they_were(
    client: httpx.AsyncClient, clock: Any
) -> None:
    daily = {
        "title": "Practise scales",
        "duration_minutes": 60,
        "repeats": "daily",
        "first_day": SATURDAY,
        "deadline_time": "20:30",
    }
    await client.post("/repeating-tasks", json=daily)
    clock.now = datetime(2027, 1, 9, 21, 0, tzinfo=UTC)
    await change(client, timezone="Asia/Kolkata")
    assert {day: at for day, at in (await deadlines(client)).items() if day <= SUNDAY} == {
        SATURDAY: "2027-01-09T20:30:00Z",
        SUNDAY: "2027-01-10T15:00:00Z",
    }


@pytest.mark.parametrize(
    ("now", "zones", "deadline"),
    [
        # Passed in India, but still to come once back in London.
        ("16:00", ["Asia/Kolkata", "Europe/London"], "2027-01-09T20:30:00Z"),
        # Passed in London, but 16:00 in New York.
        ("21:00", ["America/New_York"], "2027-01-10T01:30:00Z"),
    ],
)
async def test_a_deadline_still_to_come_on_the_new_clock_counts_again(
    client: httpx.AsyncClient, clock: Any, now: str, zones: list[str], deadline: str
) -> None:
    daily = {"title": "Practise scales", "repeats": "daily", "first_day": SATURDAY}
    await client.post("/repeating-tasks", json=daily | {"deadline_time": "20:30"})
    clock.now = datetime.fromisoformat(f"{SATURDAY}T{now}Z")
    for zone in zones:
        await change(client, timezone=zone)
    assert (await deadlines(client))[SATURDAY] == deadline


async def test_a_day_is_not_marked_for_a_rule_that_did_not_change(
    client: httpx.AsyncClient,
) -> None:
    await change(client, break_minutes=5)
    task = await add(client, minutes=15)
    await submit(client, 0, (task, "09:00", "09:15"))
    await client.patch(f"/tasks/{task}", json={"duration_minutes": 60})
    assert await broken(client) == []


async def test_the_block_that_can_move_is_the_one_said_to_break_the_rule(
    client: httpx.AsyncClient,
) -> None:
    first, second = await add(client), await add(client, "Tidy desk")
    plan = await submit(client, 0, (first, "09:00", "10:00"), (second, "10:10", "11:10"))
    await client.post(f"/blocks/{plan.json()['blocks'][1]['id']}/pin")
    await change(client, break_minutes=20)
    assert await broken(client) == [
        ("broken_rule", '"Practise scales" must end at least 20 minutes before the next block')
    ]


async def test_an_imported_time_without_a_zone_is_read_again_in_the_new_one(
    client: httpx.AsyncClient, engine: AsyncEngine, clock: Any
) -> None:
    lines = [
        "BEGIN:VCALENDAR",
        "BEGIN:VEVENT",
        "UID:lunch",
        "DTSTART:20270110T130000",
        "DTEND:20270110T140000",
        "SUMMARY:Lunch",
        "END:VEVENT",
        "BEGIN:VEVENT",
        "UID:call",
        "DTSTART:20270110T100000Z",
        "DTEND:20270110T110000Z",
        "SUMMARY:Call",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    imported = await client.post(
        "/calendars/file", params={"name": "Mine"}, content="\r\n".join(lines).encode()
    )
    assert imported.status_code == 201, imported.text

    async def sunday() -> list[tuple[str, str]]:
        fixed = (await read(client, f"/day-plans/{SUNDAY}"))["commitments"]
        return [(c["title"], c["starts_at"][11:16]) for c in fixed]

    assert await sunday() == [("Call", "10:00"), ("Lunch", "13:00")]
    await change(client, timezone="Asia/Kolkata")
    # The planner service does this within a minute, without waiting for the hour to pass.
    calendars = CalendarStore(make_sessions(engine))
    for due in await calendars.due("me", clock.now + timedelta(minutes=1)):
        await calendars.read_again(due, clock.now + timedelta(minutes=1))
    assert await sunday() == [("Lunch", "07:30"), ("Call", "10:00")]
    assert await calendars.due("me", clock.now + timedelta(minutes=2)) == []


async def test_each_owner_has_their_own_settings(
    client: httpx.AsyncClient, engine: AsyncEngine, clock: Any, settings: Any
) -> None:
    await change(client, break_minutes=45)
    other = create_app(
        settings.model_copy(update={"owner_user_id": str(uuid4())}),
        engine=engine,
        planner_clock=clock,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=other), base_url="http://test", headers=client.headers
    ) as theirs:
        assert (await read(theirs, "/settings"))["break_minutes"] == 10
