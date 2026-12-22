"""Adding tasks and reading day plans, as a client does."""

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_planner.store import PlannerStore

SATURDAY = "/day-plans/2027-01-09"
SUNDAY = "/day-plans/2027-01-10"


async def add(client: httpx.AsyncClient, title: str, minutes: int, **extra: Any) -> dict[str, Any]:
    response = await client.post(
        "/tasks", json={"title": title, "duration_minutes": minutes} | extra
    )
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def blocks(client: httpx.AsyncClient, path: str) -> list[tuple[str, str, str]]:
    """(title, start, end) of each block; London is on UTC in January."""
    plan = (await client.get(path)).json()
    return [(b["title"], b["starts_at"][11:16], b["ends_at"][11:16]) for b in plan["blocks"]]


async def test_a_new_task_appears_in_the_day_plan(client: httpx.AsyncClient) -> None:
    task = await add(client, "Practise scales", 60)
    assert task["unplanned_minutes"] == 0

    plan = (await client.get(SATURDAY)).json()
    [block] = plan["blocks"]
    assert block["task_id"] == task["id"]
    assert block["title"] == "Practise scales"
    assert block["starts_at"] == "2027-01-09T09:00:00Z"
    assert block["ends_at"] == "2027-01-09T10:00:00Z"
    assert (plan["day"], plan["timezone"]) == ("2027-01-09", "Europe/London")
    assert (plan["version"], plan["reason"]) == (1, "task_added")


async def test_a_day_with_nothing_planned_is_empty(client: httpx.AsyncClient) -> None:
    response = await client.get(SATURDAY)
    assert response.status_code == 200
    assert response.json() == {
        "day": "2027-01-09",
        "timezone": "Europe/London",
        "version": 0,
        "reason": None,
        "change_number": None,
        "blocks": [],
    }


async def test_a_new_task_leaves_earlier_blocks_alone(client: httpx.AsyncClient) -> None:
    await add(client, "Practise scales", 60)
    before = (await client.get(SATURDAY)).json()
    await add(client, "Tidy desk", 30)

    after = (await client.get(SATURDAY)).json()
    assert after["blocks"][0] == before["blocks"][0]  # same id, same time
    assert await blocks(client, SATURDAY) == [
        ("Practise scales", "09:00", "10:00"),
        ("Tidy desk", "10:10", "10:40"),
    ]
    assert after["version"] == 2


async def test_a_long_task_runs_over_into_the_next_day(client: httpx.AsyncClient) -> None:
    task = await add(client, "Write essay", 7 * 90 + 60)
    assert len(await blocks(client, SATURDAY)) == 7
    assert await blocks(client, SUNDAY) == [("Write essay", "09:00", "10:00")]
    assert task["unplanned_minutes"] == 0


async def test_time_that_does_not_fit_is_reported_and_planned_later(
    client: httpx.AsyncClient, clock: Any
) -> None:
    task = await add(client, "Learn sonata", 7 * 7 * 90 + 60)
    assert task["unplanned_minutes"] == 60

    clock.now += timedelta(days=1)  # one more day comes into view
    await add(client, "Tidy desk", 30)
    assert (await client.get(f"/tasks/{task['id']}")).json()["unplanned_minutes"] == 0
    assert await blocks(client, "/day-plans/2027-01-16") == [
        ("Learn sonata", "09:00", "10:00"),
        ("Tidy desk", "10:10", "10:40"),
    ]


async def test_a_block_that_just_ended_still_gets_its_break(
    client: httpx.AsyncClient, clock: Any
) -> None:
    await add(client, "Practise scales", 60)
    clock.now = datetime(2027, 1, 9, 10, 2, tzinfo=UTC)
    await add(client, "Tidy desk", 30)
    assert (await blocks(client, SATURDAY))[1] == ("Tidy desk", "10:10", "10:40")


async def test_every_task_links_to_an_entry(client: httpx.AsyncClient) -> None:
    quick = await add(client, "Practise scales", 60)
    entry = await client.get(f"/entries/{quick['entry_id']}")
    assert entry.json()["text"] == "Practise scales"

    written = (await client.post("/entries", json={"text": "Lesson went well. Book more."})).json()
    linked = await add(client, "Book lessons", 25, entry_id=written["id"])
    assert linked["entry_id"] == written["id"]

    body = {"title": "Lost", "duration_minutes": 25, "entry_id": str(uuid4())}
    refused = await client.post("/tasks", json=body)
    assert refused.status_code == 422
    assert refused.json()["detail"] == "entry_id is not one of your entries"
    assert len((await client.get("/tasks")).json()) == 2


async def test_retrying_with_the_same_id_changes_nothing(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "title": "Practise scales", "duration_minutes": 60}
    first = await client.post("/tasks", json=body)
    plan = (await client.get(SATURDAY)).json()
    second = await client.post("/tasks", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json()["id"] == body["id"]
    assert second.json() == first.json()
    assert (await client.get(SATURDAY)).json() == plan

    for changed in ({"title": "Other"}, {"duration_minutes": 61}):
        assert (await client.post("/tasks", json=body | changed)).status_code == 409


async def test_a_refused_task_leaves_no_entry_behind(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    entry = (await client.post("/entries", json={"text": "Lesson went well"})).json()
    body = {"id": str(uuid4()), "title": "Practise scales", "duration_minutes": 60}
    await client.post("/tasks", json=body | {"entry_id": entry["id"]})
    assert (await client.post("/tasks", json=body)).status_code == 409
    # Entries can't be listed over HTTP yet, so count them in the database.
    async with engine.connect() as conn:
        assert await conn.scalar(text("SELECT count(*) FROM journal.entries")) == 1


async def test_a_title_can_be_corrected_after_a_failed_attempt(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"id": str(uuid4()), "title": "Practise scals", "duration_minutes": 60}
    with monkeypatch.context() as patch:
        patch.setattr(PlannerStore, "add_task", AsyncMock(side_effect=ConnectionError))
        with pytest.raises(ConnectionError):  # the entry is saved, the task is not
            await client.post("/tasks", json=body)

    task = await client.post("/tasks", json=body | {"title": "Practise scales"})
    assert task.status_code == 201
    entry = (await client.get(f"/entries/{task.json()['entry_id']}")).json()
    assert entry["text"] == "Practise scales"


async def test_entries_accept_client_made_ids(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "text": "Lesson went well"}
    first = await client.post("/entries", json=body)
    second = await client.post("/entries", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.headers["location"] == f"/entries/{body['id']}"
    assert second.json() == first.json()
    assert (await client.post("/entries", json=body | {"text": "Other"})).status_code == 409


async def test_records_carry_a_change_number_and_a_deleted_marker(
    client: httpx.AsyncClient,
) -> None:
    first = await add(client, "Practise scales", 60)
    second = await add(client, "Tidy desk", 30)
    plan = (await client.get(SATURDAY)).json()
    entry = (await client.get(f"/entries/{first['entry_id']}")).json()
    assert second["change_number"] > first["change_number"] > 0
    assert plan["change_number"] == second["change_number"]
    for record in (first, second, entry, *plan["blocks"]):
        assert record["change_number"] > 0
        assert record["deleted_at"] is None


async def test_tasks_added_at_once_do_not_overlap(client: httpx.AsyncClient) -> None:
    await asyncio.gather(*(add(client, f"task {n}", 30) for n in range(5)))
    plan = (await client.get(SATURDAY)).json()
    assert plan["version"] == 5
    starts = [b["starts_at"][11:16] for b in plan["blocks"]]
    assert starts == ["09:00", "09:40", "10:20", "11:00", "11:40"]


@pytest.mark.parametrize(
    "bad",
    [
        {"title": "", "duration_minutes": 30},
        {"title": "No duration"},
        {"title": "Not storable \x00", "duration_minutes": 30},
        {"title": "Zero", "duration_minutes": 0},
        {"title": "Too long", "duration_minutes": 6001},
        {"title": "Unknown field", "duration_minutes": 30, "colour": "red"},
    ],
)
async def test_invalid_tasks_are_rejected(client: httpx.AsyncClient, bad: dict[str, Any]) -> None:
    assert (await client.post("/tasks", json=bad)).status_code == 422


async def test_unknown_records_are_404(client: httpx.AsyncClient) -> None:
    assert (await client.get(f"/tasks/{uuid4()}")).status_code == 404
    assert (await client.get(f"/entries/{uuid4()}")).status_code == 404


@pytest.mark.parametrize("path", ["/tasks", "/entries/x", SATURDAY])
async def test_the_planner_needs_the_api_token(anon: httpx.AsyncClient, path: str) -> None:
    assert (await anon.get(path)).status_code == 401
