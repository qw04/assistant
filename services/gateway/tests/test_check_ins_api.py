"""Checking in on blocks, real times per activity, and when that makes a day out of date."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

SATURDAY = "/day-plans/2027-01-09"
SUNDAY = "/day-plans/2027-01-10"


def at(hour: int, minute: int = 0) -> datetime:
    """A time on the Saturday; London is on UTC in January."""
    return datetime(2027, 1, 9, hour, minute, tzinfo=UTC)


async def add(client: httpx.AsyncClient, title: str, **details: Any) -> dict[str, Any]:
    response = await client.post("/tasks", json={"title": title, "duration_minutes": 60} | details)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def submit(
    client: httpx.AsyncClient,
    version: int,
    *blocks: tuple[dict[str, Any], str, str],
    path: str = SATURDAY,
) -> dict[str, Any]:
    day = path[-10:]
    sent = [
        {"task_id": task["id"], "starts_at": f"{day}T{start}:00Z", "ends_at": f"{day}T{end}:00Z"}
        for task, start, end in blocks
    ]
    response = await client.put(path, json={"day": day, "base_version": version, "blocks": sent})
    assert response.status_code == 200, response.text
    plan: dict[str, Any] = response.json()
    return plan


async def read(client: httpx.AsyncClient, path: str, **params: str) -> Any:
    response = await client.get(path, params=params)
    assert response.status_code == 200, response.text
    return response.json()


async def check_in(
    client: httpx.AsyncClient, block: dict[str, Any], outcome: str, minutes: int | None = None
) -> dict[str, Any]:
    body = {"outcome": outcome} | ({} if minutes is None else {"actual_minutes": minutes})
    response = await client.put(f"/blocks/{block['id']}/check-in", json=body)
    assert response.status_code == 200, response.text
    recorded: dict[str, Any] = response.json()
    return recorded


async def test_a_task_can_name_its_activity(client: httpx.AsyncClient) -> None:
    task = await add(client, "Scales", activity="  piano   practice ")
    assert task["activity"] == "piano practice"
    path = f"/tasks/{task['id']}"
    assert (await client.patch(path, json={"activity": "music"})).json()["activity"] == "music"
    assert (await client.patch(path, json={"activity": None})).json()["activity"] is None
    assert (await add(client, "Tidy desk"))["activity"] is None
    for bad in ("", "  ", "x" * 101, "nul \x00"):
        assert (await client.patch(path, json={"activity": bad})).status_code == 422


async def test_an_activity_is_part_of_what_a_retry_must_repeat(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "title": "Scales", "activity": "piano practice"}
    first = await client.post("/tasks", json=body)
    assert (await client.post("/tasks", json=body)).json() == first.json()
    assert (await client.post("/tasks", json=body | {"activity": "music"})).status_code == 409


async def test_a_check_in_shows_on_its_block(client: httpx.AsyncClient, clock: Any) -> None:
    task = await add(client, "Scales")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    assert block["check_in"] is None

    clock.now = at(10)
    recorded = await check_in(client, block, "done", 55)
    assert recorded == {
        "outcome": "done",
        "actual_minutes": 55,
        "recorded_at": "2027-01-09T10:00:00Z",
        "change_number": recorded["change_number"],
    }
    plan = await read(client, SATURDAY)
    assert plan["blocks"] == [
        block
        | {
            "check_in": recorded,
            "minutes_over": -5,
            "change_number": recorded["change_number"],
        }
    ]
    assert recorded["change_number"] > block["change_number"]
    assert (plan["version"], plan["out_of_date"]) == (1, False)
    # Only the owner closes a task: a check-in can be corrected, a closed task can't reopen.
    assert (await read(client, f"/tasks/{task['id']}"))["status"] == "open"


async def test_a_day_shows_each_blocks_planned_and_real_time(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales = await add(client, "Scales", duration_minutes=240)
    starts = ("09:00", "11:00", "13:00", "15:00")
    ends = ("10:00", "11:45", "14:00", "16:00")
    blocks = [(scales, start, end) for start, end in zip(starts, ends, strict=True)]
    longer, shorter, missed, _unanswered = (await submit(client, 0, *blocks))["blocks"]
    clock.now = at(16)
    await check_in(client, longer, "need_more_time", 70)
    await check_in(client, shorter, "done", 30)
    await check_in(client, missed, "didnt_start")

    day = (await read(client, SATURDAY))["blocks"]
    assert [(b["planned_minutes"], b["minutes_over"]) for b in day] == [
        (60, 10),
        (45, -15),
        (60, None),
        (60, None),
    ]


async def test_real_times_are_read_back_per_activity(client: httpx.AsyncClient, clock: Any) -> None:
    scales = await add(client, "Scales", activity="piano practice")
    pieces = await add(client, "Pieces", activity="Piano practice")
    run = await add(client, "Run", activity="running")
    plan = await submit(
        client,
        0,
        (scales, "09:00", "10:00"),
        (pieces, "11:00", "12:00"),
        (run, "13:00", "14:00"),
        (scales, "15:00", "16:00"),
        (scales, "17:00", "18:00"),
    )
    clock.now = at(18)
    first, second, third, missed, _unanswered = plan["blocks"]
    await check_in(client, second, "done", 45)
    await check_in(client, first, "need_more_time", 65)
    await check_in(client, third, "done", 30)
    await check_in(client, missed, "didnt_start")

    assert await read(client, "/real-times", activity=" PIANO practice") == [
        {
            "block_id": first["id"],
            "task_id": scales["id"],
            "title": "Scales",
            "starts_at": "2027-01-09T09:00:00Z",
            "planned_minutes": 60,
            "actual_minutes": 65,
            "outcome": "need_more_time",
        },
        {
            "block_id": second["id"],
            "task_id": pieces["id"],
            "title": "Pieces",
            "starts_at": "2027-01-09T11:00:00Z",
            "planned_minutes": 60,
            "actual_minutes": 45,
            "outcome": "done",
        },
    ]
    assert await read(client, "/real-times", activity="swimming") == []


async def test_a_check_in_can_be_corrected_and_the_history_keeps_both(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales", activity="piano practice")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    history = f"/blocks/{block['id']}/check-ins"
    assert await read(client, history) == []

    clock.now = at(10)
    first = await check_in(client, block, "done", 55)
    clock.now = at(20)
    assert await check_in(client, block, "done", 55) == first  # a repeat adds nothing
    corrected = await check_in(client, block, "done", 40)
    assert corrected["recorded_at"] == "2027-01-09T20:00:00Z"
    assert await read(client, history) == [first, corrected]
    [real] = await read(client, "/real-times", activity="piano practice")
    assert real["actual_minutes"] == 40

    await check_in(client, block, "didnt_start")
    assert await read(client, "/real-times", activity="piano practice") == []
    assert len(await read(client, history)) == 3


async def test_a_missed_block_marks_the_day_and_gives_its_task_no_time(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales", deadline="2027-01-09T20:00:00Z")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    clock.now = at(10)
    await check_in(client, block, "didnt_start")

    plan = await read(client, SATURDAY)
    assert plan["out_of_date"] is True
    assert plan["out_of_date_reasons"] == [
        {
            "reason": "missed_block",
            "message": '"Scales" didn\'t start',
            "block_id": block["id"],
        }
    ]
    assert [b["id"] for b in plan["blocks"]] == [block["id"]]  # nothing moved
    assert (plan["version"], plan["reason"]) == (2, "checked_in")
    inputs = await read(client, f"{SATURDAY}/inputs")
    assert [t["unplanned_minutes"] for t in inputs["waiting_tasks"]] == [60]
    [item] = await read(client, "/attention")
    assert item["reasons"] == ["no_time", "misses_deadline"]

    again = await submit(client, 2, (task, "09:00", "10:00"), (task, "14:00", "15:00"))
    assert (again["out_of_date"], again["version"]) == (False, 3)
    assert await read(client, "/attention") == []


async def test_a_missed_block_does_not_count_when_the_rest_is_planned(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales", duration_minutes=40)
    [block] = (await submit(client, 0, (task, "09:00", "09:25")))["blocks"]
    clock.now = at(10)
    # 15 minutes are left, unless the block was missed: then it is all 40 again.
    await check_in(client, block, "didnt_start")
    rest = {
        "task_id": task["id"],
        "starts_at": "2027-01-10T09:00:00Z",
        "ends_at": "2027-01-10T09:15:00Z",
    }
    body = {"day": "2027-01-10", "base_version": 0, "blocks": [rest]}
    refused = await client.put(SUNDAY, json=body)
    assert [p["msg"] for p in refused.json()["detail"]] == ["must be at least 25 minutes long"]
    await check_in(client, block, "done", 25)
    assert (await client.put(SUNDAY, json=body)).status_code == 200


@pytest.mark.parametrize(
    ("minutes", "run_into"),
    [(70, []), (71, ["Desk"]), (140, ["Desk"]), (141, ["Desk", "Essay"])],
)
async def test_an_overrun_into_another_block_marks_the_day(
    client: httpx.AsyncClient, clock: Any, minutes: int, run_into: list[str]
) -> None:
    scales, desk, essay = [await add(client, t) for t in ("Scales", "Desk", "Essay")]
    plan = await submit(
        client, 0, (scales, "09:00", "10:00"), (desk, "10:10", "11:10"), (essay, "11:20", "12:20")
    )
    clock.now = at(12)
    await check_in(client, plan["blocks"][0], "need_more_time", minutes)

    ids = {b["title"]: b["id"] for b in plan["blocks"]}
    after = await read(client, SATURDAY)
    assert after["out_of_date"] is bool(run_into)
    assert after["out_of_date_reasons"] == [
        {
            "reason": "overrun",
            "message": f'"Scales" took {minutes} minutes and ran into "{title}"',
            "block_id": ids["Scales"],
            "overrun_block_id": ids[title],
        }
        for title in run_into
    ]


async def test_correcting_a_check_in_can_make_the_plan_hold_again(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    plan = await submit(client, 0, (scales, "09:00", "10:00"), (desk, "10:10", "11:10"))
    clock.now = at(10, 30)
    await check_in(client, plan["blocks"][0], "done", 90)
    assert (await read(client, SATURDAY))["out_of_date"] is True
    await check_in(client, plan["blocks"][0], "done", 60)
    assert (await read(client, SATURDAY))["out_of_date"] is False


async def test_only_a_new_plan_settles_a_missed_block(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    plan = await submit(client, 0, (scales, "09:00", "10:00"), (desk, "14:00", "15:00"))
    clock.now = at(10)
    await check_in(client, plan["blocks"][0], "didnt_start")
    # Closing a task writes a version too, but nobody looked at the day.
    await client.post(f"/tasks/{desk['id']}/cancel")
    marked = await read(client, SATURDAY)
    assert (marked["version"], marked["out_of_date"]) == (3, True)

    # Sending the plan as it stands says that it still holds.
    kept = await submit(client, 3, (scales, "09:00", "10:00"))
    assert (kept["version"], kept["out_of_date"]) == (4, False)
    assert kept["blocks"] == marked["blocks"]
    assert await submit(client, 3, (scales, "09:00", "10:00")) == kept  # a retry
    assert await submit(client, 4, (scales, "09:00", "10:00")) == kept


async def test_a_plan_made_without_seeing_a_missed_block_does_not_settle_it(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    seen = await submit(client, 0, (scales, "09:00", "10:00"), (desk, "14:00", "15:00"))
    clock.now = at(10)
    await check_in(client, seen["blocks"][0], "didnt_start")

    moved = {
        "day": "2027-01-09",
        "base_version": seen["version"],
        "blocks": [
            {k: seen["blocks"][0][k] for k in ("task_id", "starts_at", "ends_at")},
            {
                "task_id": desk["id"],
                "starts_at": "2027-01-09T16:00:00Z",
                "ends_at": "2027-01-09T17:00:00Z",
            },
        ],
    }
    assert (await client.put(SATURDAY, json=moved)).status_code == 409
    # A late retry of the plan as it was finds it saved, and still out of date.
    late = await submit(client, 1, (scales, "09:00", "10:00"), (desk, "14:00", "15:00"))
    assert late["out_of_date"] is True


async def test_a_check_in_makes_a_version_only_if_it_changes_whether_the_plan_holds(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    plan = await submit(client, 0, (scales, "09:00", "10:00"), (desk, "10:10", "11:10"))
    clock.now = at(12)
    versions = []
    for outcome, minutes in [
        ("done", 60),
        ("done", 65),
        ("done", 90),  # into Desk
        ("done", 85),  # still into Desk
        ("didnt_start", None),
        ("done", 60),
    ]:
        await check_in(client, plan["blocks"][0], outcome, minutes)
        versions.append((await read(client, SATURDAY))["version"])
    assert versions == [1, 1, 2, 2, 3, 4]


async def test_a_correction_after_planning_again_is_checked_afresh(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Scales"), await add(client, "Desk")
    blocks = ((scales, "09:00", "10:00"), (desk, "10:10", "11:10"))
    plan = await submit(client, 0, *blocks)
    clock.now = at(12)
    await check_in(client, plan["blocks"][0], "done", 90)
    assert (await submit(client, 2, *blocks))["out_of_date"] is False
    await check_in(client, plan["blocks"][0], "done", 85)
    assert (await read(client, SATURDAY))["out_of_date"] is True


async def test_a_block_can_be_checked_in_early_but_not_before_it_starts(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    path = f"/blocks/{block['id']}/check-in"
    clock.now = at(9)
    early = await client.put(path, json={"outcome": "didnt_start"})
    assert (early.status_code, early.json()["detail"]) == (409, "the block hasn't started yet")
    clock.now = at(9, 20)
    await check_in(client, block, "done", 20)


async def test_a_block_that_left_the_plan_cannot_be_checked_in(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    await submit(client, 1)
    clock.now = at(10)
    done = {"outcome": "done", "actual_minutes": 60}
    dropped = await client.put(f"/blocks/{block['id']}/check-in", json=done)
    assert dropped.status_code == 409
    assert dropped.json()["detail"] == "the block is no longer in a day plan"
    assert (await client.put(f"/blocks/{uuid4()}/check-in", json=done)).status_code == 404
    assert (await client.get(f"/blocks/{uuid4()}/check-ins")).status_code == 404


async def test_a_block_of_a_finished_task_can_still_be_checked_in(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Scales", activity="piano practice")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    clock.now = at(9, 40)
    await client.post(f"/tasks/{task['id']}/complete")
    await check_in(client, block, "done", 40)
    [real] = await read(client, "/real-times", activity="piano practice")
    assert real["actual_minutes"] == 40


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"outcome": "done"},
        {"outcome": "need_more_time", "actual_minutes": None},
        {"outcome": "didnt_start", "actual_minutes": 5},
        {"outcome": "done", "actual_minutes": 0},
        {"outcome": "done", "actual_minutes": 1441},
        {"outcome": "skipped", "actual_minutes": 5},
        {"outcome": "done", "actual_minutes": 5, "mood": "good"},
    ],
)
async def test_unclear_check_ins_are_rejected(
    client: httpx.AsyncClient, clock: Any, bad: dict[str, Any]
) -> None:
    task = await add(client, "Scales")
    [block] = (await submit(client, 0, (task, "09:00", "10:00")))["blocks"]
    clock.now = at(10)
    assert (await client.put(f"/blocks/{block['id']}/check-in", json=bad)).status_code == 422


async def test_unusable_activities_find_no_real_times(client: httpx.AsyncClient) -> None:
    assert (await client.get("/real-times")).status_code == 422
    assert (await client.get("/real-times", params={"activity": "\x00"})).status_code == 422


async def test_check_ins_need_the_api_token(anon: httpx.AsyncClient) -> None:
    path = f"/blocks/{uuid4()}/check-in"
    assert (await anon.put(path, json={"outcome": "didnt_start"})).status_code == 401
    assert (await anon.get(f"{path}s")).status_code == 401
    assert (await anon.get("/real-times", params={"activity": "x"})).status_code == 401
