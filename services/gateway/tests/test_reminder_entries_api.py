"""Quick reminders that come from a journal entry, as a client makes them."""

from typing import Any
from uuid import uuid4

import httpx

REMINDER = {"title": "Ring the tuner", "due_at": "2027-01-09T09:00:00Z"}


async def write(client: httpx.AsyncClient) -> str:
    response = await client.post("/entries", json={"text": "The piano is out of tune"})
    entry_id: str = response.json()["id"]
    return entry_id


async def remind(client: httpx.AsyncClient, key: str | None = None, **extra: Any) -> httpx.Response:
    headers = {} if key is None else {"Idempotency-Key": key}
    return await client.post("/reminders", json=REMINDER | extra, headers=headers)


async def test_a_quick_reminder_can_link_to_an_entry(client: httpx.AsyncClient) -> None:
    entry_id = await write(client)
    linked = await remind(client, entry_id=entry_id)
    assert linked.status_code == 201, linked.text
    assert linked.json()["entry_id"] == entry_id
    day = (await client.get("/day-plans/2027-01-09")).json()
    assert [reminder["entry_id"] for reminder in day["reminders"]] == [entry_id]


async def test_one_made_directly_needs_no_entry(client: httpx.AsyncClient) -> None:
    assert (await remind(client)).json()["entry_id"] is None
    assert (await client.get("/entries", params={"include_quick": True})).json() == []


async def test_the_entry_must_be_yours_and_not_deleted(client: httpx.AsyncClient) -> None:
    entry_id = await write(client)
    await client.delete(f"/entries/{entry_id}")
    for unusable in (entry_id, str(uuid4())):
        assert (await remind(client, entry_id=unusable)).status_code == 422
    assert (await client.get("/reminders")).json() == []


async def test_a_retry_works_even_if_the_entry_was_deleted_since(client: httpx.AsyncClient) -> None:
    entry_id = await write(client)
    first = await remind(client, key="one", entry_id=entry_id)
    await client.delete(f"/entries/{entry_id}")
    second = await remind(client, key="one", entry_id=entry_id)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == first.json()


async def test_a_key_used_for_another_entry_is_refused(client: httpx.AsyncClient) -> None:
    await remind(client, key="one", entry_id=await write(client))
    assert (await remind(client, key="one", entry_id=await write(client))).status_code == 409
