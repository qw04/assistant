"""Repeating tasks: a task of its own for each day, waiting for a time."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.testing import ADA, signed_in
from assistant_database.engine import make_sessions
from assistant_planner.repeating_store import RepeatingTaskStore

SATURDAY = "2027-01-09"
SUNDAY = "2027-01-10"
MONDAY = "2027-01-11"

type MoveTo = Callable[[datetime], Awaitable[None]]


@pytest.fixture
def move_to(engine: AsyncEngine, client: httpx.AsyncClient, app: FastAPI, clock: Any) -> MoveTo:
    """Let time pass, with the planner service adding tasks as it does all day."""
    repeating = RepeatingTaskStore(make_sessions(engine))

    async def move(now: datetime) -> None:
        clock.now = now
        await repeating.keep_up("me", now)
        # A sign-in ends after 30 days unused, and some of these tests move by months.
        cookie = await signed_in(app.state.accounts, app.state.sign_ins, ADA, now)
        client.headers["Cookie"] = f"sign_in={cookie}"

    return move


def january(day: int, hour: int = 6) -> datetime:
    return datetime(2027, 1, day, hour, tzinfo=UTC)


async def repeat(client: httpx.AsyncClient, **details: Any) -> dict[str, Any]:
    body = {
        "title": "Practise scales",
        "duration_minutes": 60,
        "repeats": "daily",
        "first_day": SATURDAY,
    }
    response = await client.post("/repeating-tasks", json=body | details)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def read(client: httpx.AsyncClient, path: str) -> Any:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


async def by_day(client: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    tasks = {task["occurs_on"]: task for task in await read(client, "/tasks")}
    assert list(tasks) == sorted(tasks)
    return tasks


async def waiting(client: httpx.AsyncClient, day: str) -> list[str]:
    inputs = await read(client, f"/day-plans/{day}/inputs")
    return [task["occurs_on"] for task in inputs["waiting_tasks"]]


async def plan(
    client: httpx.AsyncClient, day: str, version: int, *blocks: tuple[dict[str, Any], int, int]
) -> dict[str, Any]:
    """Submit a day whose blocks each start on the hour and last some minutes."""
    sent = [
        {
            "task_id": task["id"],
            "starts_at": f"{day}T{hour:02}:00:00Z",
            "ends_at": f"{day}T{hour + minutes // 60:02}:{minutes % 60:02}:00Z",
        }
        for task, hour, minutes in blocks
    ]
    response = await client.put(
        f"/day-plans/{day}", json={"day": day, "base_version": version, "blocks": sent}
    )
    assert response.status_code == 200, response.text
    submitted: dict[str, Any] = response.json()
    return submitted


async def check_in(client: httpx.AsyncClient, block: dict[str, Any], **answer: Any) -> None:
    response = await client.put(f"/blocks/{block['id']}/check-in", json=answer)
    assert response.status_code == 200, response.text


async def test_a_daily_task_has_a_task_for_each_day_of_the_coming_week(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    created = await repeat(client, activity="piano practice", importance="high")
    tasks = await by_day(client)
    assert list(tasks) == [f"2027-01-{day:02}" for day in range(9, 16)]
    assert len({task["id"] for task in tasks.values()}) == 7
    for task in tasks.values():
        assert task["repeating_task_id"] == created["id"]
        assert task["entry_id"] == created["entry_id"]
        assert (task["title"], task["duration_minutes"]) == ("Practise scales", 60)
        assert (task["activity"], task["importance"]) == ("piano practice", "high")
        assert (task["status"], task["unplanned_minutes"]) == ("open", 60)

    await move_to(january(10))
    await move_to(january(10))  # looking again adds nothing
    assert list(await by_day(client)) == [f"2027-01-{day:02}" for day in range(9, 17)]


async def test_a_weekly_task_keeps_to_its_weekday(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client, repeats="weekly", first_day="2027-01-06")  # a Wednesday already past
    assert list(await by_day(client)) == ["2027-01-13"]
    await move_to(january(14))
    assert list(await by_day(client)) == ["2027-01-13", "2027-01-20"]


async def test_nothing_is_added_before_the_first_day(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client, first_day="2027-01-20")
    assert await by_day(client) == {}
    await move_to(january(15))
    assert list(await by_day(client)) == ["2027-01-20", "2027-01-21"]


async def test_days_that_passed_while_nothing_ran_are_not_added(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client)
    await move_to(january(25))
    days = list(await by_day(client))
    assert days == [f"2027-01-{day:02}" for day in [*range(9, 16), *range(25, 32)]]


async def test_each_task_waits_only_for_its_own_day(client: httpx.AsyncClient) -> None:
    await repeat(client)
    assert await waiting(client, SATURDAY) == [SATURDAY]
    assert await waiting(client, SUNDAY) == [SUNDAY]
    [item] = await read(client, "/attention")
    assert (item["task"]["occurs_on"], item["reasons"]) == (SATURDAY, ["no_time"])


async def test_a_weekly_task_waits_until_the_next_one(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client, repeats="weekly")
    assert await waiting(client, "2027-01-15") == [SATURDAY]
    await move_to(january(15))
    assert (await by_day(client))[SATURDAY]["status"] == "open"
    assert await waiting(client, "2027-01-16") == ["2027-01-16"]
    await move_to(january(16))
    assert (await by_day(client))[SATURDAY]["status"] == "lapsed"
    assert await waiting(client, "2027-01-16") == ["2027-01-16"]


async def test_changing_one_leaves_the_others_alone(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client)
    before = await by_day(client)
    path = f"/tasks/{before[SUNDAY]['id']}"
    changes = {"title": "Practise the concert piece", "duration_minutes": 90}
    changed = (await client.patch(path, json=changes)).json()
    await move_to(january(9, 12))
    assert await by_day(client) == before | {SUNDAY: changed}
    assert changed["title"] == "Practise the concert piece"


@pytest.mark.parametrize("step", ["cancel", "delete"])
async def test_a_skipped_one_does_not_come_back_and_the_others_stay(
    client: httpx.AsyncClient, move_to: MoveTo, step: str
) -> None:
    await repeat(client)
    before = await by_day(client)
    path = f"/tasks/{before[SUNDAY]['id']}"
    skipped = await (client.post(f"{path}/cancel") if step == "cancel" else client.delete(path))
    assert skipped.status_code == 200
    await move_to(january(9, 12))
    left = [task for task in await read(client, "/tasks") if task["occurs_on"] != SUNDAY]
    assert left == [task for day, task in before.items() if day != SUNDAY]
    assert await waiting(client, SUNDAY) == []
    assert await waiting(client, MONDAY) == [MONDAY]


async def test_missed_ones_do_not_pile_up(client: httpx.AsyncClient, move_to: MoveTo) -> None:
    await repeat(client)
    for day in range(9, 13):
        today = f"2027-01-{day:02}"
        await move_to(january(day))
        assert await waiting(client, today) == [today]
        planned = await plan(client, today, 0, ((await by_day(client))[today], 10, 60))
        await move_to(january(day, 12))
        await check_in(client, planned["blocks"][0], outcome="didnt_start")
        # It can still be planned again today.
        assert await waiting(client, today) == [today]
    await move_to(january(13))
    assert [item["task"]["occurs_on"] for item in await read(client, "/attention")] == [
        "2027-01-13"
    ]
    statuses = [task["status"] for task in (await by_day(client)).values()]
    assert statuses[:4] == ["lapsed"] * 4
    assert set(statuses[4:]) == {"open"}


async def test_ones_that_were_never_planned_do_not_pile_up(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client, duration_minutes=None)
    await move_to(january(11))
    tasks = await by_day(client)
    assert [tasks[day]["status"] for day in (SATURDAY, SUNDAY, MONDAY)] == [
        "lapsed",
        "lapsed",
        "open",
    ]
    [item] = await read(client, "/attention")
    assert (item["task"]["occurs_on"], item["reasons"]) == (MONDAY, ["no_duration"])


async def test_nothing_is_assumed_about_a_block_without_a_check_in(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client)
    planned = await plan(client, SATURDAY, 0, ((await by_day(client))[SATURDAY], 10, 60))
    await move_to(january(10))
    assert (await by_day(client))[SATURDAY]["status"] == "open"
    assert await waiting(client, SUNDAY) == [SUNDAY]

    await check_in(client, planned["blocks"][0], outcome="didnt_start")
    await move_to(january(10, 7))
    assert (await by_day(client))[SATURDAY]["status"] == "lapsed"


async def test_past_ones_with_a_deadline_do_not_pile_up(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client, deadline_time="20:30")
    for day in (9, 10):
        today = f"2027-01-{day:02}"
        await move_to(january(day))
        planned = await plan(client, today, 0, ((await by_day(client))[today], 10, 60))
    await move_to(january(10, 12))
    await check_in(client, planned["blocks"][0], outcome="done", actual_minutes=60)
    await move_to(january(11))
    [item] = await read(client, "/attention")
    assert item["task"]["occurs_on"] == MONDAY
    assert (await by_day(client))[SATURDAY]["status"] == "open"  # nothing is assumed


async def test_one_with_time_still_to_come_does_not_lapse(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client)
    saturday = (await by_day(client))[SATURDAY]
    await plan(client, SUNDAY, 0, (saturday, 10, 30))  # half of it, a day late
    await move_to(january(10))
    assert (await by_day(client))[SATURDAY]["status"] == "open"
    await move_to(january(10, 11))
    assert (await by_day(client))[SATURDAY]["status"] == "lapsed"
    # What was planned is still part of the day.
    assert len((await read(client, f"/day-plans/{SUNDAY}"))["blocks"]) == 1


async def test_a_lapsed_one_can_only_be_completed_or_deleted(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await repeat(client)
    await move_to(january(11))
    tasks = await by_day(client)
    path = f"/tasks/{tasks[SATURDAY]['id']}"
    assert (await client.patch(path, json={"title": "Later"})).status_code == 409
    assert (await client.post(f"{path}/cancel")).status_code == 409
    done = await client.post(f"{path}/complete")  # you did it, but without a plan
    assert (done.status_code, done.json()["status"]) == (200, "completed")
    assert (await client.delete(f"/tasks/{tasks[SUNDAY]['id']}")).status_code == 200
    await move_to(january(11, 7))
    assert (await by_day(client))[SATURDAY]["status"] == "completed"


async def test_deadlines_keep_to_the_clock_when_it_changes(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    """London's clocks go forward on 28 March 2027 at 01:00 and back on 31 October."""
    await move_to(datetime(2027, 3, 27, 6, tzinfo=UTC))
    created = await repeat(client, first_day="2027-03-27", deadline_time="20:30")
    assert created["deadline_time"] == "20:30:00"
    tasks = await by_day(client)
    assert tasks["2027-03-27"]["deadline"] == "2027-03-27T20:30:00Z"
    assert tasks["2027-03-28"]["deadline"] == "2027-03-28T19:30:00Z"

    await move_to(datetime(2027, 10, 30, 6, tzinfo=UTC))
    tasks = await by_day(client)
    assert tasks["2027-10-30"]["deadline"] == "2027-10-30T19:30:00Z"
    assert tasks["2027-10-31"]["deadline"] == "2027-10-31T20:30:00Z"


async def test_days_change_at_midnight_on_the_owners_clock(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    await move_to(datetime(2027, 6, 1, 6, tzinfo=UTC))
    await repeat(client, first_day="2027-06-01")
    await move_to(datetime(2027, 6, 1, 22, 59, tzinfo=UTC))  # 23:59 in London
    assert (await by_day(client))["2027-06-01"]["status"] == "open"
    await move_to(datetime(2027, 6, 1, 23, 0, tzinfo=UTC))
    tasks = await by_day(client)
    assert tasks["2027-06-01"]["status"] == "lapsed"
    assert list(tasks)[-1] == "2027-06-08"


async def test_stopping_removes_the_tasks_nothing_was_done_on(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    created = await repeat(client)
    tasks = await by_day(client)
    other = (await client.post("/tasks", json={"title": "Desk", "duration_minutes": 60})).json()
    done = tasks["2027-01-12"]
    assert (await client.post(f"/tasks/{done['id']}/complete")).status_code == 200
    started = await plan(client, SATURDAY, 0, (tasks[SATURDAY], 10, 60))
    await plan(client, SUNDAY, 0, (tasks[SUNDAY], 10, 30), (tasks[SUNDAY], 12, 30), (other, 14, 60))

    await move_to(january(9, 11))
    stopped = await client.delete(f"/repeating-tasks/{created['id']}")
    assert stopped.status_code == 200
    assert stopped.json()["deleted_at"] == "2027-01-09T11:00:00Z"
    assert (await client.delete(f"/repeating-tasks/{created['id']}")).json() == stopped.json()
    await move_to(january(10))
    left = {task["id"]: task["status"] for task in await read(client, "/tasks")}
    assert left == {tasks[SATURDAY]["id"]: "open", done["id"]: "completed", other["id"]: "open"}

    assert (await read(client, f"/day-plans/{SATURDAY}"))["blocks"] == started["blocks"]
    sunday = await read(client, f"/day-plans/{SUNDAY}")
    assert [block["title"] for block in sunday["blocks"]] == ["Desk"]
    assert (sunday["version"], sunday["reason"]) == (2, "task_deleted")
    assert await read(client, "/repeating-tasks") == []
    assert await read(client, f"/repeating-tasks/{created['id']}") == stopped.json()


async def test_one_left_after_stopping_does_not_lapse(
    client: httpx.AsyncClient, move_to: MoveTo
) -> None:
    created = await repeat(client)
    await plan(client, SATURDAY, 0, ((await by_day(client))[SATURDAY], 10, 30))
    await move_to(january(9, 11))
    await client.delete(f"/repeating-tasks/{created['id']}")
    await move_to(january(12))
    assert [task["status"] for task in await read(client, "/tasks")] == ["open"]
    assert await waiting(client, "2027-01-12") == [SATURDAY]


async def test_a_retry_adds_nothing(client: httpx.AsyncClient, clock: Any) -> None:
    created = await repeat(client, id=str(uuid4()), deadline_time="20:30")
    tasks = await by_day(client)
    clock.now = january(10)
    names = ("id", "title", "duration_minutes", "repeats", "first_day", "deadline_time")
    body = {name: created[name] for name in names}
    again = await client.post("/repeating-tasks", json=body)
    assert (again.status_code, again.json()) == (200, created)
    assert await by_day(client) == tasks
    for change in ({"repeats": "weekly"}, {"title": "Scales"}, {"deadline_time": "20:00"}):
        assert (await client.post("/repeating-tasks", json=body | change)).status_code == 409

    await client.delete(f"/repeating-tasks/{created['id']}")
    again = await client.post("/repeating-tasks", json=body)
    assert (again.status_code, again.json()["deleted_at"]) == (200, "2027-01-10T06:00:00Z")
    assert await read(client, "/tasks") == []


async def test_it_can_come_from_an_entry(client: httpx.AsyncClient) -> None:
    entry = (await client.post("/entries", json={"text": "Get better at piano"})).json()
    created = await repeat(client, entry_id=entry["id"])
    assert created["entry_id"] == entry["id"]
    quick = await repeat(client, title="Stretch")
    assert (await read(client, f"/entries/{quick['entry_id']}"))["text"] == "Stretch"
    assert [r["title"] for r in await read(client, "/repeating-tasks")] == [
        "Practise scales",
        "Stretch",
    ]


@pytest.mark.parametrize(
    "bad",
    [
        {"repeats": "yearly"},
        {"repeats": None},
        {"first_day": None},
        {"first_day": "9999-12-31"},
        {"deadline_time": "20:30Z"},
        {"deadline_time": "20:30:15"},
        {"title": ""},
        {"entry_id": str(uuid4())},
    ],
)
async def test_bad_values_are_refused(client: httpx.AsyncClient, bad: dict[str, Any]) -> None:
    body = {"title": "Practise scales", "repeats": "daily", "first_day": SATURDAY}
    assert (await client.post("/repeating-tasks", json=body | bad)).status_code == 422
    assert await read(client, "/tasks") == []


async def test_an_unknown_one_is_not_found(client: httpx.AsyncClient) -> None:
    path = f"/repeating-tasks/{uuid4()}"
    assert (await client.get(path)).status_code == 404
    assert (await client.delete(path)).status_code == 404


async def test_a_single_task_has_no_day_of_its_own(client: httpx.AsyncClient) -> None:
    task = (await client.post("/tasks", json={"title": "Desk"})).json()
    assert (task["repeating_task_id"], task["occurs_on"], task["next_on"]) == (None, None, None)
