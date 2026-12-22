from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_events import ReminderDue
from assistant_reminders.store import ReminderStore

SOON = (datetime.now(UTC) + timedelta(hours=1)).isoformat()


def body(**overrides: Any) -> dict[str, Any]:
    return {"title": "Practise left-hand arpeggios", "due_at": SOON} | overrides


@pytest.mark.parametrize("auth", [None, "Bearer wrong", "Basic test-token"])
async def test_reminders_need_the_api_token(anon: httpx.AsyncClient, auth: str | None) -> None:
    headers = {"Authorization": auth} if auth else {}
    response = await anon.get("/reminders", headers=headers)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"


async def test_create_get_and_list(client: httpx.AsyncClient) -> None:
    created = await client.post("/reminders", json=body())
    assert created.status_code == 201
    reminder = created.json()
    assert reminder["status"] == "scheduled"
    assert "timezone" not in reminder  # it is shown in the one the owner has set
    assert created.headers["location"] == f"/reminders/{reminder['id']}"

    fetched = await client.get(f"/reminders/{reminder['id']}")
    assert fetched.json() == reminder
    listed = await client.get("/reminders")
    assert listed.json() == [reminder]


async def test_create_with_the_same_idempotency_key_returns_the_first(
    client: httpx.AsyncClient,
) -> None:
    headers = {"Idempotency-Key": "abc-123"}
    first = await client.post("/reminders", json=body(), headers=headers)
    second = await client.post("/reminders", json=body(), headers=headers)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == first.json()
    conflict = await client.post("/reminders", json=body(title="Other"), headers=headers)
    assert conflict.status_code == 409


@pytest.mark.parametrize(
    "bad",
    [
        body(title=""),
        body(title="x" * 201),
        body(due_at="2027-01-09T09:00:00"),  # no offset: ambiguous
        body(timezone="Asia/Kolkata"),  # a reminder has none of its own
        {"due_at": SOON},
    ],
)
async def test_invalid_reminders_are_rejected(
    client: httpx.AsyncClient, bad: dict[str, Any]
) -> None:
    assert (await client.post("/reminders", json=bad)).status_code == 422


async def test_lifecycle_actions(client: httpx.AsyncClient) -> None:
    rid = (await client.post("/reminders", json=body())).json()["id"]
    later = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    snoozed = await client.post(f"/reminders/{rid}/snooze", json={"until": later})
    assert snoozed.status_code == 200
    assert datetime.fromisoformat(snoozed.json()["due_at"]) == datetime.fromisoformat(later)

    done = await client.post(f"/reminders/{rid}/complete")
    assert done.json()["status"] == "completed"

    again = await client.post(f"/reminders/{rid}/cancel")
    assert again.status_code == 409
    assert again.json()["detail"] == "cannot cancel a reminder that is completed"


async def test_snooze_must_be_in_the_future(client: httpx.AsyncClient) -> None:
    rid = (await client.post("/reminders", json=body())).json()["id"]
    past = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    assert (await client.post(f"/reminders/{rid}/snooze", json={"until": past})).status_code == 422


async def test_unknown_reminder_is_404(client: httpx.AsyncClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await client.get(f"/reminders/{missing}")).status_code == 404
    assert (await client.post(f"/reminders/{missing}/complete")).status_code == 404


async def test_list_filters_by_status(client: httpx.AsyncClient) -> None:
    a = (await client.post("/reminders", json=body(title="a"))).json()["id"]
    await client.post("/reminders", json=body(title="b"))
    await client.post(f"/reminders/{a}/complete")
    listed = await client.get("/reminders", params={"status": "scheduled"})
    assert [r["title"] for r in listed.json()] == ["b"]


async def ignore(_event: ReminderDue) -> None:
    """Stands in for the scheduler's publisher."""


async def test_snoozing_a_fired_reminder_keeps_the_record_of_when_it_fired(
    client: httpx.AsyncClient, engine: AsyncEngine
) -> None:
    rid = (await client.post("/reminders", json=body())).json()["id"]
    fired_at = datetime.fromisoformat(SOON) + timedelta(seconds=3)
    store = ReminderStore(make_sessions(engine))
    assert await store.fire_due(now=fired_at, limit=10, publish=ignore, trace_id="t") == 1
    later = datetime.fromisoformat(SOON) + timedelta(days=1)
    await client.post(f"/reminders/{rid}/snooze", json={"until": later.isoformat()})
    await client.post(f"/reminders/{rid}/complete")

    response = await client.get(f"/reminders/{rid}/history")
    assert response.status_code == 200
    history = response.json()
    assert [r["action"] for r in history] == ["created", "fired", "snoozed", "completed"]
    assert datetime.fromisoformat(history[1]["occurred_at"]) == fired_at
    due_times = [datetime.fromisoformat(r["due_at"]) for r in history]
    assert due_times == [datetime.fromisoformat(SOON)] * 2 + [later] * 2


async def actions_in_history(client: httpx.AsyncClient, reminder_id: str) -> list[str]:
    response = await client.get(f"/reminders/{reminder_id}/history")
    return [record["action"] for record in response.json()]


@pytest.mark.parametrize(
    ("finish", "recorded"), [("complete", "completed"), ("cancel", "cancelled")]
)
async def test_retried_requests_add_no_second_record(
    client: httpx.AsyncClient, finish: str, recorded: str
) -> None:
    headers = {"Idempotency-Key": "abc-123"}
    later = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    for _ in range(2):
        rid = (await client.post("/reminders", json=body(), headers=headers)).json()["id"]
    for _ in range(2):
        await client.post(f"/reminders/{rid}/snooze", json={"until": later})
    for _ in range(2):
        assert (await client.post(f"/reminders/{rid}/{finish}")).status_code == 200
    assert await actions_in_history(client, rid) == ["created", "snoozed", recorded]


async def test_a_refused_action_is_not_recorded(client: httpx.AsyncClient) -> None:
    rid = (await client.post("/reminders", json=body())).json()["id"]
    await client.post(f"/reminders/{rid}/complete")
    assert (await client.post(f"/reminders/{rid}/cancel")).status_code == 409
    assert await actions_in_history(client, rid) == ["created", "completed"]


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_history_cannot_be_edited(client: httpx.AsyncClient, method: str) -> None:
    rid = (await client.post("/reminders", json=body())).json()["id"]
    response = await client.request(method, f"/reminders/{rid}/history", json=[])
    assert response.status_code == 405
    assert await actions_in_history(client, rid) == ["created"]


async def test_history_of_an_unknown_reminder_is_404(client: httpx.AsyncClient) -> None:
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await client.get(f"/reminders/{missing}/history")).status_code == 404
