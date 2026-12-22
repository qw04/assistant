"""Deadlines, importance, pinned blocks and what needs attention, as a client sees them."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

SATURDAY = "/day-plans/2027-01-09"
SUNDAY = "/day-plans/2027-01-10"


async def add(client: httpx.AsyncClient, title: str, **details: Any) -> dict[str, Any]:
    response = await client.post("/tasks", json={"title": title} | details)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def submit(
    client: httpx.AsyncClient,
    path: str,
    version: int,
    *blocks: tuple[dict[str, Any], str, str],
) -> httpx.Response:
    """Submit (task, start, end) blocks; London is on UTC in January."""
    day = path[-10:]
    sent = [
        {"task_id": task["id"], "starts_at": f"{day}T{start}:00Z", "ends_at": f"{day}T{end}:00Z"}
        for task, start, end in blocks
    ]
    return await client.put(path, json={"day": day, "base_version": version, "blocks": sent})


async def read(client: httpx.AsyncClient, path: str) -> Any:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_task_needs_only_a_title(client: httpx.AsyncClient) -> None:
    task = await add(client, "Write essay")
    assert (task["duration_minutes"], task["deadline"], task["importance"]) == (None, None, None)
    assert (task["unplanned_minutes"], task["extra_minutes"]) == (None, None)


async def test_a_deadline_and_importance_are_kept(client: httpx.AsyncClient) -> None:
    body: dict[str, Any] = {
        "id": str(uuid4()),
        "title": "Write essay",
        "duration_minutes": 60,
        "deadline": "2027-01-10T18:00:00+01:00",
        "importance": "high",
    }
    task = await add(client, **body)
    assert (task["deadline"], task["importance"]) == ("2027-01-10T17:00:00Z", "high")
    assert await read(client, f"/tasks/{task['id']}") == task
    [waiting] = (await read(client, f"{SATURDAY}/inputs"))["waiting_tasks"]
    assert waiting == task

    assert (await client.post("/tasks", json=body)).json() == task
    for changed in ({"deadline": "2027-01-11T17:00:00Z"}, {"importance": "low"}):
        assert (await client.post("/tasks", json=body | changed)).status_code == 409


async def test_whoever_plans_a_day_sees_the_details_of_tasks_already_in_it(
    client: httpx.AsyncClient,
) -> None:
    essay = await add(
        client,
        "Write essay",
        duration_minutes=60,
        deadline="2027-01-09T12:00:00Z",
        importance="high",
    )
    await add(client, "Tidy desk", duration_minutes=60)
    await submit(client, SATURDAY, 0, (essay, "09:00", "10:00"))
    saturday, sunday = [await read(client, f"{day}/inputs") for day in (SATURDAY, SUNDAY)]
    assert saturday["planned_tasks"] == [await read(client, f"/tasks/{essay['id']}")]
    assert sunday["planned_tasks"] == []


async def test_a_task_can_get_its_details_later_and_lose_all_but_its_duration(
    client: httpx.AsyncClient,
) -> None:
    path = f"/tasks/{(await add(client, 'Write essay'))['id']}"
    details = {
        "duration_minutes": 60,
        "deadline": "2027-01-10T17:00:00Z",
        "importance": "low",
    }
    edited = (await client.patch(path, json=details)).json()
    assert details.items() <= edited.items()
    assert edited["unplanned_minutes"] == 60

    cleared = await client.patch(path, json={"deadline": None, "importance": None})
    assert (cleared.json()["deadline"], cleared.json()["importance"]) == (None, None)
    assert cleared.json()["duration_minutes"] == 60
    assert (await client.patch(path, json={"duration_minutes": None})).status_code == 422


@pytest.mark.parametrize(
    "bad",
    [
        {"importance": "urgent"},
        {"deadline": "2027-01-10T17:00:00"},
        {"deadline": "0001-01-01T00:00:00Z"},  # Postgres would keep these two as infinity
        {"deadline": "9999-12-31T23:59:59.999999Z"},
    ],
)
async def test_an_unclear_importance_or_deadline_is_rejected(
    client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    assert (await client.post("/tasks", json={"title": "Write essay"} | bad)).status_code == 422
    task = await add(client, "Write essay")
    assert (await client.patch(f"/tasks/{task['id']}", json=bad)).status_code == 422


async def test_a_plan_with_a_task_that_has_no_duration_is_refused(
    client: httpx.AsyncClient,
) -> None:
    essay = await add(client, "Write essay")
    refused = await submit(client, SATURDAY, 0, (essay, "09:00", "10:00"))
    assert refused.status_code == 422
    assert [(p["loc"][2:], p["msg"]) for p in refused.json()["detail"]] == [
        ([0], "must be for a task with a duration, and this one has none yet")
    ]
    assert (await read(client, SATURDAY))["version"] == 0


async def pin(client: httpx.AsyncClient, block: dict[str, Any], step: str = "pin") -> Any:
    response = await client.post(f"/blocks/{block['id']}/{step}")
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_plan_that_moves_or_drops_a_pinned_block_is_refused(
    client: httpx.AsyncClient,
) -> None:
    lesson = await add(client, "Piano lesson", duration_minutes=60)
    desk = await add(client, "Tidy desk", duration_minutes=60)
    plan = (
        await submit(client, SATURDAY, 0, (lesson, "09:00", "10:00"), (desk, "11:00", "12:00"))
    ).json()
    assert [b["pinned"] for b in plan["blocks"]] == [False, False]
    pinned = await pin(client, plan["blocks"][0])
    assert pinned == plan["blocks"][0] | {
        "pinned": True,
        "change_number": pinned["change_number"],
    }
    assert pinned["change_number"] > plan["change_number"]

    for others in [
        [(desk, "11:00", "12:00")],
        [(lesson, "09:00", "10:10"), (desk, "11:00", "12:00")],
        [(lesson, "14:00", "15:00"), (desk, "11:00", "12:00")],
        [(desk, "09:00", "10:00")],
    ]:
        refused = await submit(client, SATURDAY, 1, *others)
        assert refused.status_code == 422
        assert [(p["loc"], p["msg"]) for p in refused.json()["detail"]] == [
            (["body", "blocks"], "the block pinned at 2027-01-09T09:00:00+00:00 must stay")
        ]
    assert (await read(client, SATURDAY))["blocks"] == [pinned, plan["blocks"][1]]

    moved = await submit(client, SATURDAY, 1, (lesson, "09:00", "10:00"), (desk, "14:00", "15:00"))
    assert moved.status_code == 200, moved.text
    assert moved.json()["blocks"][0] == pinned


async def test_an_unpinned_block_can_be_moved_again(client: httpx.AsyncClient) -> None:
    task = await add(client, "Piano lesson", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    await pin(client, block)
    assert (await pin(client, block, "unpin"))["pinned"] is False
    assert (await submit(client, SATURDAY, 1, (task, "14:00", "15:00"))).status_code == 200


async def test_pinning_again_changes_nothing(client: httpx.AsyncClient) -> None:
    task = await add(client, "Piano lesson", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    assert await pin(client, block, "unpin") == block
    assert await pin(client, block) == await pin(client, block)
    assert (await read(client, SATURDAY))["version"] == 1


async def test_a_pinned_block_that_has_started_is_reported_once(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Piano lesson", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    await pin(client, block)
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)
    refused = await submit(client, SATURDAY, 1)
    assert [p["msg"] for p in refused.json()["detail"]] == [
        "the block that started at 2027-01-09T09:00:00+00:00 must stay"
    ]


async def test_closing_a_task_frees_its_pinned_block(client: httpx.AsyncClient) -> None:
    task = await add(client, "Piano lesson", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    await pin(client, block)
    await client.post(f"/tasks/{task['id']}/cancel")
    assert (await read(client, SATURDAY))["blocks"] == []


async def test_only_a_block_in_a_plan_can_be_pinned(client: httpx.AsyncClient) -> None:
    task = await add(client, "Piano lesson", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    await submit(client, SATURDAY, 1)
    for block_id, status, detail in [
        (block["id"], 409, "the block is no longer in a day plan"),
        (uuid4(), 404, "block not found"),
    ]:
        for step in ("pin", "unpin"):
            response = await client.post(f"/blocks/{block_id}/{step}")
            assert (response.status_code, response.json()["detail"]) == (status, detail)


async def attention(client: httpx.AsyncClient) -> list[tuple[str, list[str]]]:
    return [(item["task"]["title"], item["reasons"]) for item in await read(client, "/attention")]


async def test_the_list_shows_what_the_plan_does_not_cover(client: httpx.AsyncClient) -> None:
    covered = await add(client, "Covered", duration_minutes=60)
    await add(client, "No time", duration_minutes=60)
    partly = await add(client, "Too little time", duration_minutes=120)
    unknown = await add(client, "No duration")
    late = await add(
        client, "Late", duration_minutes=60, deadline="2027-01-09T14:00:00Z", importance="high"
    )
    await submit(
        client,
        SATURDAY,
        0,
        (covered, "09:00", "10:00"),
        (partly, "11:00", "12:00"),
        (late, "15:00", "16:00"),
    )
    assert await attention(client) == [
        ("No time", ["no_time"]),
        ("Too little time", ["too_little_time"]),
        ("No duration", ["no_duration"]),
        ("Late", ["misses_deadline"]),
    ]
    items = await read(client, "/attention")
    assert items[2]["task"] == unknown
    assert items[3]["task"] == await read(client, f"/tasks/{late['id']}")


async def test_nothing_needs_attention_at_first(client: httpx.AsyncClient) -> None:
    assert await read(client, "/attention") == []


@pytest.mark.parametrize(
    ("deadline", "reasons"),
    [
        ("2027-01-09T16:00:00Z", []),  # just in time
        ("2027-01-09T15:59:59Z", ["misses_deadline"]),
        ("2027-01-09T12:00:00Z", ["misses_deadline"]),  # half of it is in time
        ("2027-01-09T05:00:00Z", ["misses_deadline"]),  # already past
    ],
)
async def test_a_deadline_is_missed_when_too_little_is_planned_before_it(
    client: httpx.AsyncClient, deadline: str, reasons: list[str]
) -> None:
    essay = await add(client, "Write essay", duration_minutes=120, deadline=deadline)
    await submit(client, SATURDAY, 0, (essay, "09:00", "10:00"), (essay, "15:00", "16:00"))
    assert await attention(client) == ([("Write essay", reasons)] if reasons else [])


async def test_extra_time_after_the_deadline_does_no_harm(client: httpx.AsyncClient) -> None:
    essay = await add(client, "Write essay", duration_minutes=60, deadline="2027-01-09T12:00:00Z")
    await submit(client, SATURDAY, 0, (essay, "09:00", "10:00"), (essay, "15:00", "16:00"))
    assert await attention(client) == []


async def test_an_open_task_past_its_deadline_is_shown_even_if_it_had_its_time(
    client: httpx.AsyncClient, clock: Any
) -> None:
    deadline = "2027-01-09T12:00:00Z"
    essay = await add(client, "Write essay", duration_minutes=60, deadline=deadline)
    await add(client, "Tax return", deadline=deadline)
    await submit(client, SATURDAY, 0, (essay, "09:00", "10:00"))
    assert await attention(client) == [("Tax return", ["no_duration"])]

    clock.now = datetime(2027, 1, 9, 12, 0, 1, tzinfo=UTC)
    assert await attention(client) == [
        ("Write essay", ["misses_deadline"]),
        ("Tax return", ["no_duration", "misses_deadline"]),
    ]


async def test_an_unplanned_task_with_a_deadline_has_both_reasons(
    client: httpx.AsyncClient,
) -> None:
    await add(client, "Write essay", duration_minutes=60, deadline="2027-01-20T12:00:00Z")
    assert await attention(client) == [("Write essay", ["no_time", "misses_deadline"])]


async def test_dropping_a_block_puts_its_task_back_on_the_list(client: httpx.AsyncClient) -> None:
    task = await add(client, "Write essay", duration_minutes=60)
    await submit(client, SUNDAY, 0, (task, "09:00", "10:00"))
    assert await attention(client) == []
    await submit(client, SUNDAY, 1)
    assert await attention(client) == [("Write essay", ["no_time"])]


async def test_closed_and_deleted_tasks_need_no_attention(client: httpx.AsyncClient) -> None:
    past = "2027-01-08T12:00:00Z"
    done, dropped, gone = [await add(client, t, deadline=past) for t in ("Done", "Dropped", "Gone")]
    await client.post(f"/tasks/{done['id']}/complete")
    await client.post(f"/tasks/{dropped['id']}/cancel")
    await client.delete(f"/tasks/{gone['id']}")
    assert await attention(client) == []


async def test_attention_and_pins_need_the_api_token(anon: httpx.AsyncClient) -> None:
    assert (await anon.get("/attention")).status_code == 401
    assert (await anon.post(f"/blocks/{uuid4()}/pin")).status_code == 401


async def test_a_commitment_over_a_pinned_block_blocks_new_plans_until_it_is_unpinned(
    client: httpx.AsyncClient,
) -> None:
    task = await add(client, "Practise scales", duration_minutes=60)
    [block] = (await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))).json()["blocks"]
    await pin(client, block)
    lecture = {
        "title": "Lecture",
        "starts_at": "2027-01-09T09:30:00Z",
        "ends_at": "2027-01-09T10:30:00Z",
    }
    assert (await client.post("/commitments", json=lecture)).status_code == 201
    assert (await read(client, SATURDAY))["out_of_date"] is True

    kept = await submit(client, SATURDAY, 1, (task, "09:00", "10:00"))
    assert [p["msg"] for p in kept.json()["detail"]] == [
        'must not overlap "Lecture", 2027-01-09T09:30:00+00:00 to 2027-01-09T10:30:00+00:00'
    ]
    assert (await submit(client, SATURDAY, 1, (task, "14:00", "15:00"))).status_code == 422
    await pin(client, block, "unpin")
    assert (await submit(client, SATURDAY, 1, (task, "14:00", "15:00"))).status_code == 200
