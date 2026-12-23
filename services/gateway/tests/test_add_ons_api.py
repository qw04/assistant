"""Add-ons, which give journal entries extra fields and a way to sort, as a client uses them."""

import asyncio
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from pydantic import BaseModel
from sqlalchemy import cast, types
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_journal.add_ons import AddOn
from assistant_journal.priority import PRIORITY
from gateway.app import create_app
from gateway.settings import Settings


class Stars(BaseModel):
    count: int


STARS = AddOn(name="stars", fields=Stars, rank=lambda value: cast(value["count"], types.Integer))


@pytest.fixture
async def with_stars(
    client: httpx.AsyncClient, engine: AsyncEngine, settings: Settings, clock: Any
) -> AsyncIterator[httpx.AsyncClient]:
    """A gateway that has a second add-on. `client` is one without it, on the same journal."""
    app = create_app(
        settings, engine=engine, planner_clock=clock, journal_add_ons=(PRIORITY, STARS)
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test", headers=client.headers
    ) as both:
        yield both


async def write(client: httpx.AsyncClient, text: str, level: str | None = None) -> dict[str, Any]:
    response = await client.post("/entries", json={"text": text})
    assert response.status_code == 201, response.text
    entry: dict[str, Any] = response.json()
    if level is not None:
        entry = (await prioritise(client, entry, level)).json()
    return entry


async def prioritise(
    client: httpx.AsyncClient, entry: dict[str, Any], level: Any
) -> httpx.Response:
    return await client.put(f"/entries/{entry['id']}/add-ons/priority", json={"level": level})


async def turn(client: httpx.AsyncClient, add_on: str, *, on: bool) -> httpx.Response:
    return await client.put(f"/add-ons/{add_on}", json={"on": on})


async def add_ons_on(client: httpx.AsyncClient, entry: dict[str, Any]) -> dict[str, Any]:
    fields: dict[str, Any] = (await client.get(f"/entries/{entry['id']}")).json()["add_ons"]
    return fields


async def texts(client: httpx.AsyncClient, **params: Any) -> list[str]:
    response = await client.get("/entries", params=params)
    assert response.status_code == 200, response.text
    return [entry["text"] for entry in response.json()]


async def make(client: httpx.AsyncClient, path: str, **body: Any) -> dict[str, Any]:
    response = await client.post(path, json=body)
    assert response.status_code in (200, 201), response.text
    made: dict[str, Any] = response.json()
    return made


async def test_the_owner_sets_changes_and_clears_a_priority(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book the hall")
    assert entry["add_ons"] == {}
    for level in ("low", "normal", "high"):
        answer = await prioritise(client, entry, level)
        assert answer.status_code == 200, answer.text
        assert answer.json()["add_ons"] == {"priority": {"level": level}}
        assert await add_ons_on(client, entry) == {"priority": {"level": level}}
    assert (await client.get("/entries")).json() == [answer.json()]

    path = f"/entries/{entry['id']}/add-ons/priority"
    for _ in range(2):  # the second is a retry
        cleared = await client.delete(path)
        assert (cleared.status_code, cleared.json()) == (200, entry)
    assert (await prioritise(client, entry, "low")).json()["add_ons"]["priority"]["level"] == "low"


async def test_an_add_on_never_changes_the_entry(client: httpx.AsyncClient) -> None:
    task = await make(client, "/tasks", title="Practise scales")
    quick = (await client.get(f"/entries/{task['entry_id']}")).json()
    prioritised = (await prioritise(client, quick, "high")).json()
    assert prioritised == quick | {"add_ons": {"priority": {"level": "high"}}}


async def test_changing_an_entry_keeps_its_priority(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book the hall", "high")
    path = f"/entries/{entry['id']}"
    edited = await client.patch(path, json={"text": "Book the big hall"})
    filed = await client.put(f"{path}/categories", json={"category_ids": []})
    deleted = await client.delete(path)
    for answer in (edited, filed, deleted):
        assert answer.json()["add_ons"] == {"priority": {"level": "high"}}


async def test_entries_are_sorted_by_priority(client: httpx.AsyncClient, clock: Any) -> None:
    for text, level in (
        ("old high", "high"),
        ("low", "low"),
        ("old none", None),
        ("normal", "normal"),
        ("new high", "high"),
        ("new none", None),
    ):
        await write(client, text, level)
        clock.now += timedelta(days=1)
    by_priority = ["new high", "old high", "normal", "low", "new none", "old none"]
    assert await texts(client, sort="priority") == by_priority
    assert await texts(client, sort="priority", last_day="2027-01-11") == [
        "old high",
        "low",
        "old none",
    ]
    assert (await texts(client))[0] == "new none"


async def test_a_sorted_list_can_be_limited_by_progress(client: httpx.AsyncClient) -> None:
    for text, level in (("low", "low"), ("high", "high"), ("idle", "high")):
        entry = await write(client, text, level)
        if text != "idle":
            await make(client, "/tasks", title="Ring the hall", entry_id=entry["id"])
    assert await texts(client, sort="priority", progress="open") == ["high", "low"]


async def test_a_sorted_list_comes_a_page_at_a_time(client: httpx.AsyncClient, clock: Any) -> None:
    for number, level in enumerate(("low", None, "high", "high", None, "high", "low")):
        await write(client, f"{number} {level}", level)
        clock.now += timedelta(minutes=number % 2)  # some are written at the same moment
    whole = (await client.get("/entries", params={"sort": "priority"})).json()
    pages: list[dict[str, Any]] = []
    params: dict[str, Any] = {"sort": "priority", "limit": 2}
    while page := (await client.get("/entries", params=params)).json():
        pages += page
        params["before"] = page[-1]["id"]
    assert pages == whole
    assert len(whole) == 7


async def test_turning_an_add_on_off_hides_it_and_keeps_its_data(
    client: httpx.AsyncClient, clock: Any
) -> None:
    assert (await client.get("/add-ons")).json() == [{"name": "priority", "on": True}]
    entry = await write(client, "Book the hall", "high")
    clock.now += timedelta(minutes=1)
    await write(client, "Later")

    for _ in range(2):  # the second is a retry
        off = await turn(client, "priority", on=False)
        assert (off.status_code, off.json()) == (200, {"name": "priority", "on": False})
    assert (await client.get("/add-ons")).json() == [off.json()]
    assert await add_ons_on(client, entry) == {}
    assert [each["add_ons"] for each in (await client.get("/entries")).json()] == [{}, {}]

    sorted_by_it = await client.get("/entries", params={"sort": "priority"})
    assert (sorted_by_it.status_code, sorted_by_it.json()["detail"]) == (
        422,
        "sort is not one of your add-ons that are on",
    )
    refused = await prioritise(client, entry, "low")
    assert (refused.status_code, refused.json()["detail"]) == (409, "the add-on is turned off")
    assert (await client.delete(f"/entries/{entry['id']}/add-ons/priority")).status_code == 409

    await turn(client, "priority", on=True)
    assert await add_ons_on(client, entry) == {"priority": {"level": "high"}}
    assert await texts(client, sort="priority") == ["Book the hall", "Later"]


async def test_add_ons_cant_touch_each_others_values(
    client: httpx.AsyncClient, with_stars: httpx.AsyncClient
) -> None:
    entry = await write(with_stars, "Book the hall", "high")
    await write(with_stars, "Later", "low")
    path = f"/entries/{entry['id']}/add-ons/stars"
    starred = (await with_stars.put(path, json={"count": 3})).json()
    assert starred["add_ons"] == {"priority": {"level": "high"}, "stars": {"count": 3}}
    assert await texts(with_stars, sort="stars") == ["Book the hall", "Later"]

    # Its fields are its own: neither add-on takes the other's.
    assert (await with_stars.put(path, json={"level": "low"})).status_code == 422
    await turn(with_stars, "priority", on=False)
    assert await add_ons_on(with_stars, entry) == {"stars": {"count": 3}}
    await turn(with_stars, "priority", on=True)
    await with_stars.delete(path)
    assert await add_ons_on(with_stars, entry) == {"priority": {"level": "high"}}

    # An add-on that the gateway no longer has isn't shown.
    await with_stars.put(path, json={"count": 3})
    assert await add_ons_on(client, entry) == {"priority": {"level": "high"}}


@pytest.mark.parametrize(
    "body", [{}, {"level": "urgent"}, {"level": None}, {"level": "low", "a": 1}]
)
async def test_a_bad_priority_is_refused(client: httpx.AsyncClient, body: Any) -> None:
    entry = await write(client, "Book the hall", "high")
    refused = await client.put(f"/entries/{entry['id']}/add-ons/priority", json=body)
    assert refused.status_code == 422
    assert refused.json()["detail"][0]["loc"][0] == "body"
    assert "url" not in refused.json()["detail"][0]
    assert await add_ons_on(client, entry) == {"priority": {"level": "high"}}


async def test_only_real_add_ons_and_entries_can_be_used(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book the hall", "high")
    unknown = f"/entries/{entry['id']}/add-ons/mood"
    assert (await client.put(unknown, json={"level": "low"})).status_code == 404
    assert (await client.delete(unknown)).status_code == 404
    assert (await turn(client, "mood", on=False)).status_code == 404
    assert (await client.get("/entries", params={"sort": "mood"})).status_code == 422
    assert (await prioritise(client, {"id": str(uuid4())}, "low")).status_code == 404

    await client.delete(f"/entries/{entry['id']}")
    refused = await prioritise(client, entry, "low")
    assert (refused.status_code, refused.json()["detail"]) == (409, "the entry is deleted")


async def test_add_ons_need_the_token(anon: httpx.AsyncClient) -> None:
    assert (await anon.get("/add-ons")).status_code == 401


async def importance(client: httpx.AsyncClient, **body: Any) -> str | None:
    task = await make(client, "/tasks", title="Ring the hall", **body)
    given: str | None = task["importance"]
    return given


async def test_a_task_starts_with_its_entrys_priority(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book the hall", "high")
    assert await importance(client, entry_id=entry["id"]) == "high"
    assert await importance(client, entry_id=entry["id"], importance="low") == "low"
    assert await importance(client) is None
    assert await importance(client, entry_id=(await write(client, "Hello"))["id"]) is None

    await turn(client, "priority", on=False)
    assert await importance(client, entry_id=entry["id"]) is None


async def test_a_repeating_task_starts_with_its_entrys_priority(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Practise more", "high")
    body = {
        "id": str(uuid4()),
        "title": "Practise",
        "repeats": "daily",
        "first_day": "2027-01-09",
        "entry_id": entry["id"],
    }
    repeating = await make(client, "/repeating-tasks", **body)
    assert repeating["importance"] == "high"
    assert {task["importance"] for task in (await client.get("/tasks")).json()} == {"high"}

    await prioritise(client, entry, "low")
    assert await make(client, "/repeating-tasks", **body) == repeating  # a retry


@pytest.mark.parametrize(("own", "expected"), [(None, "high"), ("low", "low")])
async def test_an_actions_task_starts_with_its_entrys_priority(
    client: httpx.AsyncClient, own: str | None, expected: str
) -> None:
    entry = await write(client, "Book the hall", "high")
    details = {"kind": "task", "title": "Ring the hall", "importance": own}
    body = {"sentence": "Book the hall", "details": details}
    action = await make(client, f"/entries/{entry['id']}/actions", **body)
    await make(client, f"/actions/{action['id']}/confirm")
    [task] = (await client.get("/tasks")).json()
    assert task["importance"] == expected


async def test_a_task_added_by_a_reading_starts_with_its_entrys_priority(
    client: httpx.AsyncClient,
) -> None:
    entry = await write(client, "Book the hall", "high")
    details = {"kind": "task", "title": "Ring the hall"}
    reading = {
        "text_version": 1,
        "category_ids": [],
        "new_categories": [],
        "actions": [{"sentence": "Book the hall", "details": details, "add_now": True}],
    }
    path = f"/entries/{entry['id']}/reading"
    saved = await client.put(path, json=reading)
    assert saved.status_code == 200, saved.text
    [task] = (await client.get("/tasks")).json()
    assert task["importance"] == "high"
    inputs = (await client.get(f"{path}/inputs")).json()
    for answer in (saved.json(), inputs):
        assert answer["entry"]["add_ons"] == {"priority": {"level": "high"}}


async def test_changing_a_priority_leaves_tasks_and_their_retries_alone(
    client: httpx.AsyncClient,
) -> None:
    entry = await write(client, "Book the hall", "high")
    body = {"id": str(uuid4()), "title": "Ring the hall", "entry_id": entry["id"]}
    task = await make(client, "/tasks", **body)
    await prioritise(client, entry, "low")
    assert await make(client, "/tasks", **body) == task
    await turn(client, "priority", on=False)
    assert await make(client, "/tasks", **body) == task
    assert (await client.get("/tasks")).json() == [task]


async def test_a_confirmation_cut_short_can_finish_after_the_priority_changed(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    entry = await write(client, "Book the hall", "high")
    details = {"kind": "task", "title": "Ring the hall"}
    body = {"sentence": "Book the hall", "details": details}
    action = await make(client, f"/entries/{entry['id']}/actions", **body)

    async def crash(*_: object) -> None:
        raise ConnectionError

    with monkeypatch.context() as patched:
        patched.setattr("assistant_journal.actions.ActionStore.finish", crash)
        with pytest.raises(ConnectionError):
            await client.post(f"/actions/{action['id']}/confirm")
    await prioritise(client, entry, "low")
    confirmed = await make(client, f"/actions/{action['id']}/confirm")
    assert confirmed["status"] == "confirmed"
    [task] = (await client.get("/tasks")).json()
    assert task["importance"] == "high"


async def test_a_priority_set_twice_at_once_is_kept_once(client: httpx.AsyncClient) -> None:
    entry = await write(client, "Book the hall")
    answers = await asyncio.gather(*(prioritise(client, entry, "high") for _ in range(4)))
    assert {answer.status_code for answer in answers} == {200}
    assert await texts(client, sort="priority") == ["Book the hall"]
