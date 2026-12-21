from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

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
    assert reminder["timezone"] == "Europe/London"  # the owner's default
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
        body(timezone="Mars/Olympus_Mons"),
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
