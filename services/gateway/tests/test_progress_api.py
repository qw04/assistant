"""Listing entries by whether they still have something to do, as a client does."""

from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_reminders.store import ReminderStore

TASK = {"kind": "task", "title": "Practise the slow movement"}
REMINDER = {"kind": "reminder", "title": "Ring the tuner", "due_at": "2027-01-11T09:00:00Z"}
EITHER = pytest.mark.parametrize("details", [TASK, REMINDER], ids=["task", "reminder"])


async def post(client: httpx.AsyncClient, path: str, body: Any = None) -> dict[str, Any]:
    response = await client.post(path, json=body)
    assert response.is_success, response.text
    answer: dict[str, Any] = response.json()
    return answer


async def write(client: httpx.AsyncClient, text: str) -> str:
    entry_id: str = (await post(client, "/entries", {"text": text}))["id"]
    return entry_id


async def suggest(client: httpx.AsyncClient, entry_id: str, details: dict[str, Any]) -> str:
    """Add a possible action to an entry that has the text "Lesson"."""
    body = {"sentence": "Lesson", "details": details}
    action_id: str = (await post(client, f"/entries/{entry_id}/actions", body))["id"]
    return action_id


async def make(client: httpx.AsyncClient, entry_id: str, details: dict[str, Any]) -> str:
    """Make a task or reminder from an entry. Returns its address."""
    action_id = await suggest(client, entry_id, details)
    made_id = (await post(client, f"/actions/{action_id}/confirm"))["made_id"]
    return f"/{details['kind']}s/{made_id}"


async def texts(client: httpx.AsyncClient, progress: str, **params: Any) -> list[str]:
    response = await client.get("/entries", params={"progress": progress} | params)
    assert response.status_code == 200, response.text
    return [entry["text"] for entry in response.json()]


async def progress_of(client: httpx.AsyncClient, text: str = "Lesson") -> str:
    """The one filter that lists the entry."""
    [found] = [
        progress
        for progress in ("nothing_to_do", "open", "all_done")
        if text in await texts(client, progress, include_quick=True)
    ]
    return found


@EITHER
async def test_an_entry_is_open_from_a_waiting_action_until_what_it_made_is_done(
    client: httpx.AsyncClient, details: dict[str, Any]
) -> None:
    entry_id = await write(client, "Lesson")
    assert await progress_of(client) == "nothing_to_do"
    action_id = await suggest(client, entry_id, details)
    assert await progress_of(client) == "open"
    made_id = (await post(client, f"/actions/{action_id}/confirm"))["made_id"]
    assert await progress_of(client) == "open"
    await post(client, f"/{details['kind']}s/{made_id}/complete")
    assert await progress_of(client) == "all_done"


async def test_an_entry_of_a_repeating_task_is_open_until_it_is_stopped(
    client: httpx.AsyncClient,
) -> None:
    entry_id = await write(client, "Lesson")
    # It starts so far ahead that it has no tasks yet.
    repeating = {"title": "Scales", "repeats": "daily", "first_day": "2027-03-01"}
    created = await post(client, "/repeating-tasks", repeating | {"entry_id": entry_id})
    assert await progress_of(client) == "open"
    await client.delete(f"/repeating-tasks/{created['id']}")
    assert await progress_of(client) == "nothing_to_do"


async def test_a_lapsed_task_doesnt_keep_an_entry_open(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    entry_id = await write(client, "Lesson")
    scales = {"title": "Scales", "repeats": "daily", "first_day": "2027-01-09"}
    created = await post(
        client, "/repeating-tasks", scales | {"entry_id": entry_id, "duration_minutes": 60}
    )
    # The planner service runs the next day, when the first one still has no time.
    repeating = RepeatingTaskStore(make_sessions(engine))
    assert (await repeating.keep_up("me", datetime(2027, 1, 10, 6, tzinfo=UTC))).lapsed == 1
    await client.delete(f"/repeating-tasks/{created['id']}")
    assert [task["status"] for task in (await client.get("/tasks")).json()] == ["lapsed"]
    assert await progress_of(client) == "nothing_to_do"


async def test_cancelled_and_deleted_ones_dont_keep_an_entry_open(
    client: httpx.AsyncClient,
) -> None:
    entry_id = await write(client, "Lesson")
    await post(client, f"{await make(client, entry_id, TASK)}/cancel")
    await client.delete(await make(client, entry_id, TASK))
    await post(client, f"{await make(client, entry_id, REMINDER)}/cancel")
    assert await progress_of(client) == "nothing_to_do"
    await post(client, f"{await make(client, entry_id, TASK)}/complete")
    assert await progress_of(client) == "all_done"


async def test_a_dismissed_action_leaves_nothing_to_do(client: httpx.AsyncClient) -> None:
    action_id = await suggest(client, await write(client, "Lesson"), TASK)
    await post(client, f"/actions/{action_id}/dismiss")
    assert await progress_of(client) == "nothing_to_do"


async def test_one_open_thing_keeps_an_entry_open(client: httpx.AsyncClient) -> None:
    entry_id = await write(client, "Lesson")
    task = await make(client, entry_id, TASK)
    reminder = await make(client, entry_id, REMINDER)
    await post(client, f"{task}/complete")
    assert await progress_of(client) == "open"
    await post(client, f"{reminder}/complete")
    assert await progress_of(client) == "all_done"


async def test_a_reminder_that_fired_is_open_until_it_is_answered(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    reminder = await make(client, await write(client, "Lesson"), REMINDER)

    async def publish(_: object) -> None:
        """Nobody listens."""

    due = datetime(2027, 1, 11, 9, tzinfo=UTC)
    assert await ReminderStore(make_sessions(engine)).fire_due(due, 10, publish, "trace") == 1
    assert await progress_of(client) == "open"
    await post(client, f"{reminder}/complete")
    assert await progress_of(client) == "all_done"


async def test_progress_works_together_with_days_categories_and_pages(
    client: httpx.AsyncClient, clock: Any
) -> None:
    category_id = (await post(client, "/categories", {"name": "Piano"}))["id"]
    entries = {}
    for day in (9, 10, 11):
        clock.now = datetime(2027, 1, day, 12, tzinfo=UTC)
        for text in (f"Lesson {day}", f"Thought {day}"):
            entries[text] = await write(client, text)
        await suggest(client, entries[f"Lesson {day}"], TASK)
    for text in ("Lesson 9", "Thought 9", "Lesson 10"):
        await client.put(
            f"/entries/{entries[text]}/categories", json={"category_ids": [category_id]}
        )

    assert await texts(client, "open", first_day="2027-01-10") == ["Lesson 11", "Lesson 10"]
    assert await texts(client, "open", category_id=category_id) == ["Lesson 10", "Lesson 9"]
    assert await texts(client, "open", category_id=category_id, last_day="2027-01-09") == [
        "Lesson 9"
    ]
    assert await texts(client, "nothing_to_do", category_id=category_id) == ["Thought 9"]
    assert await texts(client, "all_done", category_id=category_id) == []
    assert await texts(client, "open", limit=1) == ["Lesson 11"]
    assert await texts(client, "open", limit=1, before=entries["Lesson 11"]) == ["Lesson 10"]


async def test_quick_tasks_entries_are_left_out_unless_asked_for(
    client: httpx.AsyncClient,
) -> None:
    await post(client, "/tasks", {"title": "Buy strings"})
    assert await texts(client, "open") == []
    assert await texts(client, "open", include_quick=True) == ["Buy strings"]


async def test_a_deleted_entry_is_not_listed(client: httpx.AsyncClient) -> None:
    entry_id = await write(client, "Lesson")
    await make(client, entry_id, TASK)
    await client.delete(f"/entries/{entry_id}")
    assert await texts(client, "open") == []


async def test_an_unknown_progress_is_refused(client: httpx.AsyncClient) -> None:
    assert (await client.get("/entries", params={"progress": "maybe"})).status_code == 422
