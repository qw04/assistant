"""Answering the possible actions found in journal entries, as a client does."""

import asyncio
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest

from assistant_journal.models import Importance as ActionImportance
from assistant_planner.lifecycle import Importance as TaskImportance
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore

TEXT = "Lesson went well. I should practise the slow movement. The tuner opens at nine."
PRACTISE: dict[str, Any] = {
    "sentence": "I should practise the slow movement.",
    "details": {
        "kind": "task",
        "title": "Practise the slow movement",
        "duration_minutes": 45,
        "deadline": "2027-01-15T18:00:00Z",
        "importance": "high",
        "activity": "piano practice",
    },
}
RING: dict[str, Any] = {
    "sentence": "The tuner opens at nine.",
    "details": {
        "kind": "reminder",
        "title": "Ring the tuner",
        "notes": "Ask about the pedal",
        "due_at": "2027-01-11T09:00:00Z",
    },
}
EITHER = pytest.mark.parametrize("suggested", [PRACTISE, RING], ids=["task", "reminder"])


@pytest.fixture
async def entry_id(client: httpx.AsyncClient) -> str:
    written: str = (await client.post("/entries", json={"text": TEXT})).json()["id"]
    return written


async def suggest(
    client: httpx.AsyncClient, entry_id: str, body: dict[str, Any], **extra: Any
) -> dict[str, Any]:
    response = await client.post(f"/entries/{entry_id}/actions", json=body | extra)
    assert response.status_code == 201, response.text
    action: dict[str, Any] = response.json()
    return action


async def confirm(
    client: httpx.AsyncClient, action: dict[str, Any], details: dict[str, Any] | None = None
) -> httpx.Response:
    body = None if details is None else {"details": details}
    return await client.post(f"/actions/{action['id']}/confirm", json=body)


async def dismiss(client: httpx.AsyncClient, action: dict[str, Any]) -> httpx.Response:
    return await client.post(f"/actions/{action['id']}/dismiss")


async def listed(client: httpx.AsyncClient, path: str) -> list[dict[str, Any]]:
    response = await client.get(path)
    assert response.status_code == 200, response.text
    rows: list[dict[str, Any]] = response.json()
    return rows


async def made(client: httpx.AsyncClient) -> list[str]:
    """The titles of every task and reminder there is."""
    rows = [*await listed(client, "/tasks"), *await listed(client, "/reminders")]
    return [row["title"] for row in rows]


async def test_possible_actions_wait_in_a_list_with_their_sentence(
    client: httpx.AsyncClient, entry_id: str, clock: Any
) -> None:
    first = await suggest(client, entry_id, PRACTISE)
    clock.now += timedelta(minutes=1)
    second = await suggest(client, entry_id, RING)
    assert first["sentence"] == "I should practise the slow movement."
    assert first["details"] == PRACTISE["details"]
    assert second["details"] == RING["details"]
    assert (first["entry_id"], first["status"], first["made_id"]) == (entry_id, "waiting", None)
    assert await listed(client, "/actions") == [first, second]
    assert (await client.get(f"/actions/{first['id']}")).json() == first
    assert await made(client) == []


async def test_confirming_makes_the_task(client: httpx.AsyncClient, entry_id: str) -> None:
    action = await suggest(client, entry_id, PRACTISE)
    confirmed = await confirm(client, action)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "confirmed"
    [task] = await listed(client, "/tasks")
    assert (task["id"], task["entry_id"]) == (confirmed.json()["made_id"], entry_id)
    assert {"kind": "task"} | {key: task[key] for key in PRACTISE["details"] if key != "kind"} == (
        PRACTISE["details"]
    )
    assert await listed(client, "/actions") == []


async def test_confirming_makes_the_quick_reminder(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    action = await suggest(client, entry_id, RING)
    confirmed = (await confirm(client, action)).json()
    [reminder] = await listed(client, "/reminders")
    assert (reminder["id"], reminder["entry_id"]) == (confirmed["made_id"], entry_id)
    assert (reminder["title"], reminder["notes"], reminder["due_at"]) == (
        "Ring the tuner",
        "Ask about the pedal",
        "2027-01-11T09:00:00Z",
    )
    [created] = await listed(client, f"/reminders/{reminder['id']}/history")
    assert created["action"] == "created"
    assert await listed(client, "/tasks") == []


async def test_changes_made_while_confirming_are_used(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    action = await suggest(client, entry_id, PRACTISE)
    confirmed = await confirm(client, action, {"kind": "task", "title": "Slow movement, bar 20"})
    [task] = await listed(client, "/tasks")
    assert (task["title"], task["duration_minutes"]) == ("Slow movement, bar 20", None)
    assert confirmed.json()["details"]["title"] == "Slow movement, bar 20"


async def test_a_task_can_be_changed_into_a_reminder(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    action = await suggest(client, entry_id, PRACTISE)
    assert (await confirm(client, action, RING["details"])).status_code == 200
    assert await listed(client, "/tasks") == []
    assert len(await listed(client, "/reminders")) == 1


async def test_a_dismissed_action_makes_nothing_and_stays_dismissed(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    action = await suggest(client, entry_id, PRACTISE)
    dismissed = await dismiss(client, action)
    assert (dismissed.status_code, dismissed.json()["status"]) == (200, "dismissed")
    assert (await dismiss(client, action)).json() == dismissed.json()  # a retry
    assert (await confirm(client, action)).status_code == 409
    assert await listed(client, "/actions") == []
    assert await made(client) == []


@EITHER
async def test_a_confirmed_action_cant_be_answered_again(
    client: httpx.AsyncClient, entry_id: str, suggested: dict[str, Any]
) -> None:
    action = await suggest(client, entry_id, suggested)
    confirmed = await confirm(client, action)
    assert (await dismiss(client, action)).status_code == 409
    changed = suggested["details"] | {"title": "Something else"}
    assert (await confirm(client, action, changed)).status_code == 409
    for retry in (None, suggested["details"]):
        again = await confirm(client, action, retry)
        assert (again.status_code, again.json()) == (200, confirmed.json())
    assert await made(client) == [suggested["details"]["title"]]


async def test_an_old_view_cant_confirm_other_details(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    action = await suggest(client, entry_id, RING)
    later = RING["details"] | {"due_at": "2027-01-11T10:00:00Z"}
    confirmed = (await confirm(client, action, later)).json()
    assert (await confirm(client, action, action["details"])).status_code == 409
    assert (await confirm(client, action)).json() == confirmed  # what it holds now
    [reminder] = await listed(client, "/reminders")
    assert reminder["due_at"] == "2027-01-11T10:00:00Z"


def test_an_action_can_have_every_importance_a_task_can() -> None:
    assert [i.value for i in ActionImportance] == [i.value for i in TaskImportance]


async def crash(*_: Any, **__: Any) -> None:
    raise RuntimeError("crashed")


@EITHER
@pytest.mark.parametrize("before_making", [True, False])
async def test_a_retry_after_a_crash_makes_exactly_one(
    client: httpx.AsyncClient,
    entry_id: str,
    suggested: dict[str, Any],
    before_making: bool,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    action = await suggest(client, entry_id, suggested)
    changed = suggested["details"] | {"title": "As I changed it"}
    with monkeypatch.context() as patch:
        if before_making:
            patch.setattr(PlannerStore, "add_task", crash)
            patch.setattr(ReminderStore, "make", crash)
        else:
            patch.setattr("assistant_journal.actions.ActionStore.finish", crash)
        with pytest.raises(RuntimeError, match="crashed"):
            await confirm(client, action, changed)
    assert await made(client) == ([] if before_making else ["As I changed it"])

    # It still shows, can't be answered differently, and outlives its entry.
    [unfinished] = await listed(client, "/actions")
    assert (unfinished["status"], unfinished["made_id"]) == ("confirming", None)
    assert (await dismiss(client, action)).status_code == 409
    assert (await confirm(client, action, suggested["details"])).status_code == 409
    await client.delete(f"/entries/{entry_id}")
    assert await listed(client, "/actions") == [unfinished]

    finished = await confirm(client, action)
    assert (finished.status_code, finished.json()["status"]) == (200, "confirmed")
    assert await made(client) == ["As I changed it"]


@EITHER
async def test_a_retry_leaves_what_was_done_to_it_since(
    client: httpx.AsyncClient,
    entry_id: str,
    suggested: dict[str, Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    action = await suggest(client, entry_id, suggested)
    with monkeypatch.context() as patch:
        patch.setattr("assistant_journal.actions.ActionStore.finish", crash)
        with pytest.raises(RuntimeError, match="crashed"):
            await confirm(client, action)
    if suggested is PRACTISE:
        [task] = await listed(client, "/tasks")
        await client.patch(f"/tasks/{task['id']}", json={"title": "Edited"})
    else:
        [reminder] = await listed(client, "/reminders")
        until = {"until": "2099-01-01T09:00:00Z"}
        await client.post(f"/reminders/{reminder['id']}/snooze", json=until)
    before = [*await listed(client, "/tasks"), *await listed(client, "/reminders")]

    assert (await confirm(client, action)).json()["status"] == "confirmed"
    assert [*await listed(client, "/tasks"), *await listed(client, "/reminders")] == before


@EITHER
async def test_two_devices_answering_at_once_make_one(
    client: httpx.AsyncClient, entry_id: str, suggested: dict[str, Any]
) -> None:
    action = await suggest(client, entry_id, suggested)
    answers = await asyncio.gather(*(confirm(client, action) for _ in range(5)))
    assert [answer.status_code for answer in answers] == [200] * 5
    assert await made(client) == [suggested["details"]["title"]]


async def test_a_deleted_entry_gets_no_new_tasks(client: httpx.AsyncClient, entry_id: str) -> None:
    waiting = await suggest(client, entry_id, PRACTISE)
    await client.delete(f"/entries/{entry_id}")
    assert await listed(client, "/actions") == []
    assert (await confirm(client, waiting)).status_code == 409
    another = await client.post(f"/entries/{entry_id}/actions", json=RING)
    assert another.status_code == 409
    assert await made(client) == []


async def test_deleting_an_entry_keeps_what_its_actions_made(
    client: httpx.AsyncClient, entry_id: str
) -> None:
    for suggested in (PRACTISE, RING):
        await confirm(client, await suggest(client, entry_id, suggested))
    await client.delete(f"/entries/{entry_id}")
    assert await made(client) == ["Practise the slow movement", "Ring the tuner"]


async def test_adding_an_action_can_be_retried(client: httpx.AsyncClient, entry_id: str) -> None:
    body = PRACTISE | {"id": str(uuid4())}
    path = f"/entries/{entry_id}/actions"
    first, second = await client.post(path, json=body), await client.post(path, json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json()
    different = body | {"details": RING["details"]}
    assert (await client.post(path, json=different)).status_code == 409

    # Once answered, with changes, and with the entry changed, a late retry is still a retry.
    await confirm(client, first.json(), {"kind": "task", "title": "Changed"})
    await client.patch(f"/entries/{entry_id}", json={"text": "Rewritten"})
    late = await client.post(path, json=body)
    assert (late.status_code, late.json()["status"]) == (200, "confirmed")


@pytest.mark.parametrize(
    "bad",
    [
        PRACTISE | {"sentence": "I never wrote this."},
        PRACTISE | {"sentence": ""},
        PRACTISE | {"details": {"kind": "task"}},
        PRACTISE | {"details": {"kind": "reminder", "title": "No time"}},
        PRACTISE | {"details": {"kind": "reminder", "title": "x", "due_at": "2027-01-09T09:00"}},
        PRACTISE | {"details": RING["details"] | {"duration_minutes": 5}},
        PRACTISE | {"details": RING["details"] | {"notes": "nul \x00"}},
        PRACTISE | {"details": {"kind": "event", "title": "x"}},
    ],
)
async def test_bad_actions_are_refused(
    client: httpx.AsyncClient, entry_id: str, bad: dict[str, Any]
) -> None:
    assert (await client.post(f"/entries/{entry_id}/actions", json=bad)).status_code == 422
    assert await listed(client, "/actions") == []


async def test_unknown_ids_are_not_found(client: httpx.AsyncClient) -> None:
    missing = {"id": str(uuid4())}
    assert (await client.get(f"/actions/{missing['id']}")).status_code == 404
    assert (await confirm(client, missing)).status_code == 404
    assert (await dismiss(client, missing)).status_code == 404
    assert (await client.post(f"/entries/{uuid4()}/actions", json=PRACTISE)).status_code == 404


async def test_changes_are_numbered_for_syncing(client: httpx.AsyncClient, entry_id: str) -> None:
    action = await suggest(client, entry_id, PRACTISE)
    confirmed = (await confirm(client, action)).json()
    assert confirmed["change_number"] > action["change_number"]
    assert (await confirm(client, action)).json()["change_number"] == confirmed["change_number"]
