"""Editing, finishing, cancelling and deleting tasks, as a client does."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

import httpx
import pytest

SATURDAY = "/day-plans/2027-01-09"
SUNDAY = "/day-plans/2027-01-10"


async def add(client: httpx.AsyncClient, title: str, minutes: int = 60) -> str:
    response = await client.post("/tasks", json={"title": title, "duration_minutes": minutes})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


async def submit(
    client: httpx.AsyncClient, path: str, version: int, *blocks: tuple[str, str, str]
) -> httpx.Response:
    """Submit (task id, start, end) blocks; London is on UTC in January."""
    day = path[-10:]
    sent = [
        {"task_id": task, "starts_at": f"{day}T{start}:00Z", "ends_at": f"{day}T{end}:00Z"}
        for task, start, end in blocks
    ]
    return await client.put(path, json={"day": day, "base_version": version, "blocks": sent})


async def read(client: httpx.AsyncClient, path: str) -> dict[str, Any]:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


async def blocks(client: httpx.AsyncClient, path: str) -> list[tuple[str, str]]:
    return [(b["title"], b["starts_at"][11:16]) for b in (await read(client, path))["blocks"]]


@pytest.mark.parametrize(("step", "status"), [("complete", "completed"), ("cancel", "cancelled")])
async def test_closing_a_task_frees_the_blocks_that_have_not_started(
    client: httpx.AsyncClient, clock: Any, step: str, status: str
) -> None:
    scales, desk = await add(client, "Practise scales", 180), await add(client, "Tidy desk")
    await submit(
        client,
        SATURDAY,
        0,
        (scales, "09:00", "10:00"),
        (desk, "11:00", "12:00"),
        (scales, "14:00", "15:00"),
    )
    await submit(client, SUNDAY, 0, (scales, "09:00", "10:00"))
    before = await read(client, SATURDAY)
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)

    closed = (await client.post(f"/tasks/{scales}/{step}")).json()
    assert closed["status"] == status
    assert closed["unplanned_minutes"] == 0  # it needs no more time

    saturday, sunday = await read(client, SATURDAY), await read(client, SUNDAY)
    assert saturday["blocks"] == before["blocks"][:2]
    assert sunday["blocks"] == []
    for plan in (saturday, sunday):
        assert (plan["version"], plan["reason"]) == (2, f"task_{status}")
        assert plan["change_number"] == closed["change_number"]


@pytest.mark.parametrize("step", ["complete", "cancel"])
async def test_closing_a_task_again_changes_nothing(
    client: httpx.AsyncClient, clock: Any, step: str
) -> None:
    task = await add(client, "Practise scales", 120)
    await submit(client, SATURDAY, 0, (task, "09:00", "10:00"), (task, "14:00", "15:00"))
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)
    first = await client.post(f"/tasks/{task}/{step}")
    plan = await read(client, SATURDAY)
    clock.now = datetime(2027, 1, 9, 10, 30, tzinfo=UTC)
    again = await client.post(f"/tasks/{task}/{step}")
    assert (first.status_code, again.status_code) == (200, 200)
    assert again.json() == first.json()
    assert await read(client, SATURDAY) == plan


async def test_closing_a_task_in_no_plan_writes_no_version(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales")
    assert (await client.post(f"/tasks/{task}/complete")).status_code == 200
    assert (await read(client, SATURDAY))["version"] == 0
    assert (await read(client, f"{SATURDAY}/inputs"))["waiting_tasks"] == []


@pytest.mark.parametrize(
    ("done", "then", "message"),
    [
        ("cancel", "complete", "cannot complete a task that is cancelled"),
        ("complete", "cancel", "cannot cancel a task that is completed"),
    ],
)
async def test_a_closed_task_cannot_be_closed_the_other_way(
    client: httpx.AsyncClient, done: str, then: str, message: str
) -> None:
    task = await add(client, "Practise scales")
    await client.post(f"/tasks/{task}/{done}")
    before = await read(client, f"/tasks/{task}")
    refused = await client.post(f"/tasks/{task}/{then}")
    assert (refused.status_code, refused.json()["detail"]) == (409, message)
    assert await read(client, f"/tasks/{task}") == before


async def test_changing_a_duration_leaves_blocks_alone_and_shows_the_difference(
    client: httpx.AsyncClient,
) -> None:
    task = await add(client, "Practise scales", 60)
    await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))
    plan = await read(client, SATURDAY)

    for minutes, missing, left_over in [(90, 30, 0), (45, 0, 15), (60, 0, 0)]:
        response = await client.patch(f"/tasks/{task}", json={"duration_minutes": minutes})
        assert response.status_code == 200, response.text
        edited = response.json()
        assert (edited["title"], edited["duration_minutes"]) == ("Practise scales", minutes)
        assert (edited["unplanned_minutes"], edited["extra_minutes"]) == (missing, left_over)
        assert await read(client, f"/tasks/{task}") == edited
        assert await read(client, SATURDAY) == plan


async def test_a_new_title_shows_in_the_day_plan(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scals", 60)
    await submit(client, SATURDAY, 0, (task, "09:00", "10:00"))
    edited = (await client.patch(f"/tasks/{task}", json={"title": " Practise scales "})).json()
    assert (edited["title"], edited["duration_minutes"]) == ("Practise scales", 60)
    assert await blocks(client, SATURDAY) == [("Practise scales", "09:00")]


async def test_repeating_an_edit_changes_nothing(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    before = await read(client, f"/tasks/{task}")
    body = {"title": "Practise arpeggios", "duration_minutes": 30}
    first = await client.patch(f"/tasks/{task}", json=body)
    again = await client.patch(f"/tasks/{task}", json=body)
    assert first.json()["change_number"] > before["change_number"]
    assert again.json() == first.json()


@pytest.mark.parametrize(("step", "status"), [("complete", "completed"), ("cancel", "cancelled")])
async def test_a_closed_task_cannot_be_edited(
    client: httpx.AsyncClient, step: str, status: str
) -> None:
    task = await add(client, "Practise scales")
    closed = (await client.post(f"/tasks/{task}/{step}")).json()
    refused = await client.patch(f"/tasks/{task}", json={"title": "Other"})
    assert refused.status_code == 409
    assert refused.json()["detail"] == f"cannot edit a task that is {status}"
    assert await read(client, f"/tasks/{task}") == closed


@pytest.mark.parametrize(
    "bad",
    [
        {},
        {"title": None},
        {"title": " "},
        {"title": "x" * 201},
        {"title": "Not storable \x00"},
        {"duration_minutes": None},
        {"duration_minutes": 0},
        {"duration_minutes": 6001},
        {"status": "completed"},
    ],
)
async def test_invalid_edits_are_rejected(client: httpx.AsyncClient, bad: dict[str, Any]) -> None:
    task = await add(client, "Practise scales")
    assert (await client.patch(f"/tasks/{task}", json=bad)).status_code == 422


async def test_a_deleted_task_is_marked_and_no_longer_listed_or_planned(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Practise scales", 180), await add(client, "Tidy desk")
    await submit(client, SATURDAY, 0, (scales, "09:00", "10:00"), (scales, "14:00", "15:00"))
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)

    deleted = await client.delete(f"/tasks/{scales}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] == "2027-01-09T09:30:00Z"
    assert await read(client, f"/tasks/{scales}") == deleted.json()
    assert [t["id"] for t in (await client.get("/tasks")).json()] == [desk]
    waiting = (await read(client, f"{SUNDAY}/inputs"))["waiting_tasks"]
    assert [t["id"] for t in waiting] == [desk]

    plan = await read(client, SATURDAY)
    assert (plan["version"], plan["reason"]) == (2, "task_deleted")
    assert await blocks(client, SATURDAY) == [("Practise scales", "09:00")]

    clock.now = datetime(2027, 1, 9, 10, 30, tzinfo=UTC)
    assert (await client.delete(f"/tasks/{scales}")).json() == deleted.json()
    assert await read(client, SATURDAY) == plan


async def test_a_closed_task_can_still_be_deleted(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales")
    await client.post(f"/tasks/{task}/complete")
    deleted = (await client.delete(f"/tasks/{task}")).json()
    assert deleted["status"] == "completed"
    assert deleted["deleted_at"] is not None


async def test_nothing_else_can_be_done_to_a_deleted_task(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales")
    deleted = (await client.delete(f"/tasks/{task}")).json()
    for step, response in [
        ("edit", await client.patch(f"/tasks/{task}", json={"title": "Other"})),
        ("complete", await client.post(f"/tasks/{task}/complete")),
        ("cancel", await client.post(f"/tasks/{task}/cancel")),
    ]:
        assert response.status_code == 409
        assert response.json()["detail"] == f"cannot {step} a task that is deleted"
    assert await read(client, f"/tasks/{task}") == deleted


async def test_only_open_tasks_are_accepted_in_a_plan(client: httpx.AsyncClient) -> None:
    done, dropped, gone = [await add(client, title) for title in ("Done", "Dropped", "Gone")]
    await client.post(f"/tasks/{done}/complete")
    await client.post(f"/tasks/{dropped}/cancel")
    await client.delete(f"/tasks/{gone}")
    refused = await submit(
        client,
        SATURDAY,
        0,
        (done, "09:00", "10:00"),
        (dropped, "11:00", "12:00"),
        (gone, "14:00", "15:00"),
    )
    assert refused.status_code == 422
    assert [(p["loc"][2:], p["msg"]) for p in refused.json()["detail"]] == [
        ([0], "must be for an open task, and this one is completed"),
        ([1], "must be for an open task, and this one is cancelled"),
        ([2], "must be for an open task, and this one is deleted"),
    ]


async def test_a_started_block_of_a_closed_task_stays_when_the_day_is_planned_again(
    client: httpx.AsyncClient, clock: Any
) -> None:
    scales, desk = await add(client, "Practise scales"), await add(client, "Tidy desk")
    await submit(client, SATURDAY, 0, (scales, "09:00", "10:00"))
    clock.now = datetime(2027, 1, 9, 9, 30, tzinfo=UTC)
    await client.post(f"/tasks/{scales}/complete")
    planned = await submit(
        client, SATURDAY, 1, (scales, "09:00", "10:00"), (desk, "11:00", "12:00")
    )
    assert planned.status_code == 200, planned.text


async def test_changing_an_unknown_task_is_404(client: httpx.AsyncClient) -> None:
    path = f"/tasks/{uuid4()}"
    for response in [
        await client.patch(path, json={"title": "Other"}),
        await client.post(f"{path}/complete"),
        await client.post(f"{path}/cancel"),
        await client.delete(path),
    ]:
        assert response.status_code == 404
        assert response.json()["detail"] == "task not found"


@pytest.mark.parametrize("edit", [{"title": "Practise arpeggios"}, {"duration_minutes": 90}])
async def test_a_late_retry_of_adding_a_task_finds_it_after_an_edit(
    client: httpx.AsyncClient, edit: dict[str, Any]
) -> None:
    body = {"id": str(uuid4()), "title": "Practise scales", "duration_minutes": 60}
    await client.post("/tasks", json=body)
    edited = (await client.patch(f"/tasks/{body['id']}", json=edit)).json()
    again = await client.post("/tasks", json=body)
    assert again.status_code == 200
    assert again.json() == edited
    other = await client.post("/tasks", json=body | {"title": "Something else"})
    assert other.status_code == 409
