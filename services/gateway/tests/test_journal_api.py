"""Writing, browsing, editing and deleting journal entries, as a client does."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest


async def write(client: httpx.AsyncClient, text: str, **extra: Any) -> dict[str, Any]:
    response = await client.post("/entries", json={"text": text} | extra)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def add_task(client: httpx.AsyncClient, title: str, **extra: Any) -> dict[str, Any]:
    response = await client.post("/tasks", json={"title": title} | extra)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def texts(client: httpx.AsyncClient, **params: Any) -> list[str]:
    response = await client.get("/entries", params=params)
    assert response.status_code == 200, response.text
    return [entry["text"] for entry in response.json()]


async def test_entries_are_listed_newest_first(client: httpx.AsyncClient, clock: Any) -> None:
    assert await texts(client) == []
    for text in ("Monday", "Tuesday", "Wednesday"):
        await write(client, text)
        clock.now += timedelta(days=1)
    assert await texts(client) == ["Wednesday", "Tuesday", "Monday"]


async def test_older_entries_come_a_page_at_a_time(client: httpx.AsyncClient, clock: Any) -> None:
    for number in range(5):
        await write(client, str(number))
        clock.now += timedelta(minutes=number // 3)  # some are written at the same moment
    first = (await client.get("/entries", params={"limit": 2})).json()
    await write(client, "Written while reading")
    await client.delete(f"/entries/{first[-1]['id']}")
    second = (await client.get("/entries", params={"limit": 2, "before": first[-1]["id"]})).json()
    third = (await client.get("/entries", params={"limit": 2, "before": second[-1]["id"]})).json()
    assert [len(page) for page in (first, second, third)] == [2, 2, 1]
    assert {entry["text"] for page in (first, second, third) for entry in page} == set("01234")


async def test_entries_can_be_limited_to_days_in_the_owners_time_zone(
    client: httpx.AsyncClient, clock: Any
) -> None:
    for moment in (
        datetime(2027, 1, 9, 18, 29, tzinfo=UTC),  # 23:59 on the 9th in India
        datetime(2027, 1, 9, 18, 30, tzinfo=UTC),  # midnight, so the 10th there
        datetime(2027, 1, 10, 18, 30, tzinfo=UTC),  # the 11th there
    ):
        clock.now = moment
        await write(client, moment.isoformat()[8:16])
    assert await texts(client, first_day="2027-01-10") == ["10T18:30"]

    await client.patch("/settings", json={"timezone": "Asia/Kolkata"})
    assert await texts(client, first_day="2027-01-10") == ["10T18:30", "09T18:30"]
    assert await texts(client, last_day="2027-01-10") == ["09T18:30", "09T18:29"]
    assert await texts(client, first_day="2027-01-10", last_day="2027-01-10") == ["09T18:30"]


async def test_one_line_entries_of_quick_tasks_are_left_out_unless_asked_for(
    client: httpx.AsyncClient, clock: Any
) -> None:
    written = await write(client, "Lesson went well")
    clock.now += timedelta(minutes=1)
    task = await add_task(client, "Practise scales")
    clock.now += timedelta(minutes=1)
    body = {"title": "Stretch", "repeats": "daily", "first_day": "2027-01-09"}
    assert (await client.post("/repeating-tasks", json=body)).status_code == 201

    assert await texts(client) == ["Lesson went well"]
    assert await texts(client, include_quick=True) == [
        "Stretch",
        "Practise scales",
        "Lesson went well",
    ]
    quick = (await client.get(f"/entries/{task['entry_id']}")).json()
    assert (written["kind"], quick["kind"]) == ("written", "quick")


async def test_editing_an_entry_makes_a_new_version_of_its_text(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Lesson went wel")
    assert entry["text_version"] == 1

    edited = await client.patch(f"/entries/{entry['id']}", json={"text": "Lesson went well"})
    assert edited.status_code == 200
    assert (edited.json()["text"], edited.json()["text_version"]) == ("Lesson went well", 2)
    assert edited.json()["change_number"] > entry["change_number"]
    assert edited.json()["created_at"] == entry["created_at"]
    assert (await client.get(f"/entries/{entry['id']}")).json() == edited.json()

    again = await client.patch(f"/entries/{entry['id']}", json={"text": "Lesson went well"})
    assert again.json() == edited.json()


async def test_retrying_a_create_still_works_after_an_edit(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "text": "Lesson went wel"}
    await client.post("/entries", json=body)
    edited = await client.patch(f"/entries/{body['id']}", json={"text": "Lesson went well"})
    retried = await client.post("/entries", json=body)
    assert retried.status_code == 200
    assert retried.json() == edited.json()


async def test_writing_more_in_a_quick_tasks_entry_shows_it_in_the_journal(
    client: httpx.AsyncClient,
) -> None:
    body = {"id": str(uuid4()), "title": "Practise scales"}
    task = await add_task(client, **body)
    text = "Practise scales, slowly this time"
    edited = await client.patch(f"/entries/{task['entry_id']}", json={"text": text})
    assert edited.json()["kind"] == "written"
    assert await texts(client) == [text]
    assert (await client.post("/tasks", json=body)).json() == task


async def test_deleting_an_entry_keeps_its_tasks(client: httpx.AsyncClient, clock: Any) -> None:
    entry = await write(client, "Book more lessons")
    task = await add_task(client, "Book lessons", entry_id=entry["id"])

    deleted = await client.delete(f"/entries/{entry['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] == "2027-01-09T06:00:00Z"
    assert deleted.json()["change_number"] > entry["change_number"]
    assert await texts(client) == []

    assert (await client.get("/tasks")).json() == [task]
    assert (await client.get(f"/entries/{task['entry_id']}")).json() == deleted.json()

    clock.now += timedelta(hours=1)
    assert (await client.delete(f"/entries/{entry['id']}")).json() == deleted.json()


async def test_a_deleted_entry_cant_be_edited_or_given_new_tasks(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book more lessons")
    body = {"id": str(uuid4()), "title": "Book lessons", "entry_id": entry["id"]}
    await client.post("/tasks", json=body)
    await client.delete(f"/entries/{entry['id']}")

    edited = await client.patch(f"/entries/{entry['id']}", json={"text": "Never mind"})
    assert (edited.status_code, edited.json()["detail"]) == (409, "the entry is deleted")
    refused = await client.post("/tasks", json={"title": "Another", "entry_id": entry["id"]})
    assert (refused.status_code, refused.json()["detail"]) == (422, "that entry is deleted")

    # The task was made before, so this is only a retry.
    assert (await client.post("/tasks", json=body)).status_code == 200


async def test_an_unknown_entry_is_not_found(client: httpx.AsyncClient) -> None:
    path = f"/entries/{uuid4()}"
    assert (await client.patch(path, json={"text": "Hello"})).status_code == 404
    assert (await client.delete(path)).status_code == 404


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 201},
        {"before": str(uuid4())},
        {"first_day": "2027-01-10", "last_day": "2027-01-09"},
        {"first_day": "0001-01-01"},
        {"last_day": "9999-12-31"},
    ],
)
async def test_a_list_that_makes_no_sense_is_refused(
    client: httpx.AsyncClient, params: dict[str, Any]
) -> None:
    assert (await client.get("/entries", params=params)).status_code == 422


@pytest.mark.parametrize("body", [{}, {"text": "  "}, {"text": None}, {"text": "a", "kind": "b"}])
async def test_a_bad_edit_is_refused(client: httpx.AsyncClient, body: dict[str, Any]) -> None:
    entry = await write(client, "Lesson went well")
    assert (await client.patch(f"/entries/{entry['id']}", json=body)).status_code == 422
    assert (await client.get(f"/entries/{entry['id']}")).json() == entry
