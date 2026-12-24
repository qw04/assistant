"""The owner's categories, and filing entries into them, as a client does."""

import asyncio
from typing import Any
from uuid import uuid4

import httpx
import pytest


async def write(client: httpx.AsyncClient, text: str) -> dict[str, Any]:
    response = await client.post("/entries", json={"text": text})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def add(client: httpx.AsyncClient, name: str) -> dict[str, Any]:
    response = await client.post("/categories", json={"name": name})
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created


async def file(
    client: httpx.AsyncClient, entry: dict[str, Any], *categories: dict[str, Any]
) -> httpx.Response:
    body = {"category_ids": [category["id"] for category in categories]}
    return await client.put(f"/entries/{entry['id']}/categories", json=body)


async def names(client: httpx.AsyncClient) -> list[str]:
    return [category["name"] for category in (await client.get("/categories")).json()]


async def names_on(client: httpx.AsyncClient, entry: dict[str, Any]) -> list[str]:
    read = (await client.get(f"/entries/{entry['id']}")).json()
    return [category["name"] for category in read["categories"]]


async def texts_in(client: httpx.AsyncClient, category: dict[str, Any], **params: Any) -> list[str]:
    response = await client.get("/entries", params={"category_id": category["id"]} | params)
    assert response.status_code == 200, response.text
    return [entry["text"] for entry in response.json()]


async def test_categories_are_listed_by_name(client: httpx.AsyncClient) -> None:
    assert await names(client) == []
    for name in ("piano", "Work", "  Health   and  gym "):
        await add(client, name)
    assert await names(client) == ["Health and gym", "piano", "Work"]


async def test_two_categories_cant_have_the_same_name(client: httpx.AsyncClient) -> None:
    piano = await add(client, "Piano")
    work = await add(client, "Work")
    taken = await client.post("/categories", json={"name": "PIANO"})
    assert taken.status_code == 409
    assert taken.json()["detail"] == "you already have a category called Piano"
    path = f"/categories/{work['id']}"
    assert (await client.patch(path, json={"name": "piano"})).status_code == 409
    assert await names(client) == ["Piano", "Work"]

    await add(client, "Caf\u00e9")
    assert (await client.post("/categories", json={"name": "Cafe\u0301"})).status_code == 409

    recapitalised = await client.patch(f"/categories/{piano['id']}", json={"name": "piano"})
    assert recapitalised.status_code == 200


async def test_the_same_name_added_twice_at_once_is_kept_once(client: httpx.AsyncClient) -> None:
    responses = await asyncio.gather(
        *(client.post("/categories", json={"name": "Piano"}) for _ in range(4))
    )
    assert sorted(response.status_code for response in responses) == [201, 409, 409, 409]
    assert await names(client) == ["Piano"]


async def test_adding_a_category_can_be_retried(client: httpx.AsyncClient) -> None:
    body = {"id": str(uuid4()), "name": "Piano"}
    first = await client.post("/categories", json=body)
    second = await client.post("/categories", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json()
    assert first.headers["location"] == f"/categories/{body['id']}"
    assert (await client.get(first.headers["location"])).json() == first.json()
    assert (await client.post("/categories", json=body | {"name": "Work"})).status_code == 409

    renamed = await client.patch(f"/categories/{body['id']}", json={"name": "Music"})
    third = await client.post("/categories", json=body)
    assert (third.status_code, third.json()) == (200, renamed.json())


async def test_an_entry_can_be_in_several_categories(client: httpx.AsyncClient) -> None:
    piano, work, health = [await add(client, name) for name in ("piano", "Work", "Health")]
    entry = await write(client, "Practised, then went to the gym")
    assert entry["categories"] == []

    filed = await file(client, entry, piano, health, piano)
    assert filed.status_code == 200
    assert [category["name"] for category in filed.json()["categories"]] == ["Health", "piano"]
    assert filed.json()["change_number"] > entry["change_number"]
    assert (await client.get("/entries")).json() == [filed.json()]
    assert (await file(client, entry, health, piano)).json() == filed.json()

    await file(client, entry, work)
    assert await names_on(client, entry) == ["Work"]
    await file(client, entry)
    assert await names_on(client, entry) == []


async def test_entries_are_listed_by_category(client: httpx.AsyncClient, clock: Any) -> None:
    piano, work = await add(client, "Piano"), await add(client, "Work")
    for day, text in enumerate(("Scales", "Meeting", "Concert for work"), start=9):
        clock.now = clock.now.replace(day=day)
        entry = await write(client, text)
        await file(client, entry, *{"S": [piano], "M": [work], "C": [piano, work]}[text[0]])
    assert await texts_in(client, piano) == ["Concert for work", "Scales"]
    assert await texts_in(client, work) == ["Concert for work", "Meeting"]
    assert await texts_in(client, piano, last_day="2027-01-10") == ["Scales"]
    assert await texts_in(client, piano, limit=1) == ["Concert for work"]


async def test_a_quick_tasks_entry_shows_in_the_category_it_is_filed_in(
    client: httpx.AsyncClient,
) -> None:
    piano = await add(client, "Piano")
    task = (await client.post("/tasks", json={"title": "Practise scales"})).json()
    await file(client, {"id": task["entry_id"]}, piano)
    assert await texts_in(client, piano) == ["Practise scales"]
    assert (await client.get("/entries")).json() == []


async def test_categories_are_listed_with_how_many_entries_they_show(
    client: httpx.AsyncClient,
) -> None:
    async def counts() -> dict[str, int]:
        listed = (await client.get("/categories")).json()
        return {category["name"]: category["entry_count"] for category in listed}

    piano, work = await add(client, "Piano"), await add(client, "Work")
    assert await counts() == {"Piano": 0, "Work": 0}
    scales, concert = await write(client, "Scales"), await write(client, "Concert for work")
    task = (await client.post("/tasks", json={"title": "Buy strings"})).json()
    await file(client, scales, piano)
    await file(client, concert, piano, work)
    await file(client, {"id": task["entry_id"]}, piano)
    assert await counts() == {"Piano": 3, "Work": 1}
    assert len(await texts_in(client, piano)) == 3

    await client.delete(f"/entries/{concert['id']}")
    assert await counts() == {"Piano": 2, "Work": 0}
    await client.delete(f"/categories/{piano['id']}")
    assert await counts() == {"Work": 0}


async def test_entries_in_no_category_can_be_listed(client: httpx.AsyncClient) -> None:
    async def texts(**params: Any) -> list[str]:
        response = await client.get("/entries", params={"without_category": True} | params)
        return [entry["text"] for entry in response.json()]

    piano, work = await add(client, "Piano"), await add(client, "Work")
    await write(client, "A quiet day")
    await file(client, await write(client, "Scales"), piano)
    await file(client, await write(client, "Concert for work"), piano, work)
    await client.post("/tasks", json={"title": "Buy strings"})
    assert await texts() == ["A quiet day"]
    assert await texts(include_quick=True) == ["Buy strings", "A quiet day"]

    # A category that is deleted no longer holds anything.
    await client.delete(f"/categories/{piano['id']}")
    assert await texts() == ["Scales", "A quiet day"]


async def test_renaming_a_category_shows_on_its_entries(client: httpx.AsyncClient) -> None:
    piano = await add(client, "Piano")
    entry = await write(client, "Scales")
    await file(client, entry, piano)
    renamed = await client.patch(f"/categories/{piano['id']}", json={"name": "Music"})
    assert renamed.json()["change_number"] > piano["change_number"]
    assert await names_on(client, entry) == ["Music"]
    assert await texts_in(client, piano) == ["Scales"]


async def test_deleting_a_category_keeps_its_entries(client: httpx.AsyncClient) -> None:
    piano, work = await add(client, "Piano"), await add(client, "Work")
    entry = await write(client, "Concert for work")
    await file(client, entry, piano, work)

    path = f"/categories/{piano['id']}"
    deleted = await client.delete(path)
    assert deleted.status_code == 200
    assert deleted.json()["deleted_at"] == "2027-01-09T06:00:00Z"
    assert (await client.delete(path)).json() == deleted.json()
    assert await names(client) == ["Work"]
    assert await names_on(client, entry) == ["Work"]

    gone = await client.get("/entries", params={"category_id": piano["id"]})
    assert gone.status_code == 422
    assert (await file(client, entry, piano)).status_code == 422
    assert (await client.patch(path, json={"name": "Music"})).status_code == 409

    # Its name is free again, and the entry isn't in the new one.
    again = await add(client, "Piano")
    assert await texts_in(client, again) == []


async def test_only_real_categories_and_entries_can_be_filed(client: httpx.AsyncClient) -> None:
    piano = await add(client, "Piano")
    entry = await write(client, "Scales")
    refused = await file(client, entry, piano, {"id": str(uuid4())})
    assert refused.status_code == 422
    assert refused.json()["detail"] == "category_ids has one that is not one of your categories"
    assert await names_on(client, entry) == []

    assert (await file(client, {"id": str(uuid4())}, piano)).status_code == 404
    await client.delete(f"/entries/{entry['id']}")
    assert (await file(client, entry, piano)).status_code == 409


async def test_unknown_categories_are_not_found(client: httpx.AsyncClient) -> None:
    path = f"/categories/{uuid4()}"
    assert (await client.get(path)).status_code == 404
    assert (await client.patch(path, json={"name": "Piano"})).status_code == 404
    assert (await client.delete(path)).status_code == 404


@pytest.mark.parametrize("name", ["", "   ", "a" * 51, "a\x00b", None])
async def test_a_bad_name_is_refused(client: httpx.AsyncClient, name: str | None) -> None:
    piano = await add(client, "Piano")
    assert (await client.post("/categories", json={"name": name})).status_code == 422
    path = f"/categories/{piano['id']}"
    assert (await client.patch(path, json={"name": name})).status_code == 422
    assert await names(client) == ["Piano"]


async def test_categories_need_the_token(anon: httpx.AsyncClient) -> None:
    assert (await anon.get("/categories")).status_code == 401
