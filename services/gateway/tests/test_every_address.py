"""Every address of the API is refused without a sign-in and private to its account.

A new address fails the first test until it is added to `requests`, or to `OPEN` if
someone without a sign-in is meant to use it. The other tests then cover it.
"""

import json
from collections.abc import AsyncIterator, Iterable
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, _IncludedRouter
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.routing import BaseRoute, Route

from assistant_accounts.testing import ADA, BOB, signed_in
from gateway.app import create_app
from gateway.settings import Settings

type Json = dict[str, Any]

OPEN = {
    "GET /openapi.json",
    "GET /healthz",
    "GET /readyz",
    "GET /auth/google",
    "GET /auth/google/callback",
    "POST /auth/sign-out",
}
SECRET = "Ada's own words"  # in every text that Ada saves
JPEG = b"\xff\xd8\xff\xe0 a photo"
DAY = "2027-01-09"
NINE, TEN = f"{DAY}T09:00:00Z", f"{DAY}T10:00:00Z"
READING = {"text_version": 1, "category_ids": [], "new_categories": [], "actions": []}


def calendar_of(event: str) -> bytes:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//test//EN",
        "BEGIN:VEVENT",
        "UID:1",
        "DTSTART:20270110T120000Z",
        "DTEND:20270110T130000Z",
        f"SUMMARY:{event}",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
    ]
    return "\r\n".join(lines).encode()


def requests(ids: Json, words: str = "Scales") -> dict[str, Json]:
    """What to send to each address so that it does its work on the things with these ids.

    In an order in which their owner can do all of it: what ends or removes something is last.
    """
    block = {"task_id": ids["task_id"], "starts_at": NINE, "ends_at": TEN}
    times = {"starts_at": f"{DAY}T15:00:00Z", "ends_at": f"{DAY}T16:00:00Z"}
    reminder = {"title": words, "due_at": "2099-01-09T09:00:00Z"}
    ring = {"kind": "reminder", **reminder}
    link = {"name": words, "link": f"https://calendar.example/{quote(words)}.ics"}
    return {
        "GET /account": {},
        "GET /sign-ins": {},
        "GET /add-ons": {},
        "PUT /add-ons/{name}": {"json": {"on": True}},
        "GET /settings": {},
        "PATCH /settings": {"json": {"break_minutes": 5}},
        "GET /settings/journal": {},
        "PATCH /settings/journal": {"json": {"always_ask": True}},
        "GET /categories": {},
        "GET /categories/{category_id}": {},
        "POST /categories": {"json": {"name": f"{words} 2"}},
        "PATCH /categories/{category_id}": {"json": {"name": f"{words} 3"}},
        "GET /entries": {"params": {"category_id": ids["category_id"], "include_quick": True}},
        "GET /entries/{entry_id}": {},
        "POST /entries": {"json": {"text": words}},
        "GET /entries/{entry_id}/images/{image_id}": {},
        "POST /entries/{entry_id}/images": {"content": JPEG},
        "PUT /entries/{entry_id}/categories": {"json": {"category_ids": [ids["category_id"]]}},
        "PUT /entries/{entry_id}/add-ons/{name}": {"json": {"level": "high"}},
        "GET /entries/{entry_id}/reading/inputs": {},
        "GET /actions": {},
        "GET /actions/{action_id}": {},
        "POST /entries/{entry_id}/actions": {"json": {"sentence": words, "details": ring}},
        "POST /actions/{action_id}/confirm": {},
        "POST /actions/{action_id}/undo": {},
        "POST /actions/{action_id}/dismiss": {},
        "GET /category-suggestions": {},
        "POST /category-suggestions/{suggestion_id}/accept": {},
        "POST /category-suggestions/{suggestion_id}/dismiss": {},
        "GET /reminders": {},
        "GET /reminders/{reminder_id}": {},
        "GET /reminders/{reminder_id}/history": {},
        "POST /reminders": {"json": {**reminder, "entry_id": ids["entry_id"]}},
        "POST /reminders/{reminder_id}/snooze": {"json": {"until": "2099-01-10T09:00:00Z"}},
        "POST /reminders/{reminder_id}/complete": {},
        "POST /reminders/{reminder_id}/cancel": {},
        "GET /tasks": {},
        "GET /tasks/{task_id}": {},
        "GET /attention": {},
        "POST /tasks": {"json": {"title": words, "entry_id": ids["entry_id"]}},
        "PATCH /tasks/{task_id}": {"json": {"title": f"{words} 2"}},
        "GET /repeating-tasks": {},
        "GET /repeating-tasks/{repeating_task_id}": {},
        "POST /repeating-tasks": {
            "json": {
                "title": words,
                "repeats": "daily",
                "first_day": DAY,
                "entry_id": ids["entry_id"],
            }
        },
        "GET /commitments": {},
        "GET /commitments/{commitment_id}": {},
        "POST /commitments": {"json": {"title": words, **times}},
        "PATCH /commitments/{commitment_id}": {"json": {"title": f"{words} 2"}},
        "PUT /commitments/{commitment_id}/skipped-days/{day}": {},
        "DELETE /commitments/{commitment_id}/skipped-days/{day}": {},
        "GET /calendars": {},
        "GET /calendars/{calendar_id}": {},
        "POST /calendars/file": {"params": {"name": words}, "content": calendar_of(words)},
        "POST /calendars/link": {"json": link},
        "PUT /calendars/{calendar_id}/file": {"content": calendar_of(words)},
        "GET /day-plans": {"params": {"first_day": DAY, "last_day": "2027-01-10"}},
        "GET /day-plans/{day}": {},
        "GET /day-plans/{day}/inputs": {},
        "GET /day-plans/{day}/versions": {},
        "PUT /day-plans/{day}": {
            "json": {"day": DAY, "base_version": ids["version"], "blocks": [block]}
        },
        "POST /day-plans/{day}/restore": {"json": {"version": 1, "base_version": ids["version"]}},
        "POST /day-plans/{day}/plan": {},
        "POST /blocks/{block_id}/pin": {},
        "POST /blocks/{block_id}/unpin": {},
        "PUT /blocks/{block_id}/check-in": {"json": {"outcome": "done", "actual_minutes": 50}},
        "GET /blocks/{block_id}/check-ins": {},
        "GET /real-times": {"params": {"activity": SECRET}},
        "POST /tasks/{task_id}/complete": {},
        "POST /tasks/{task_id}/cancel": {},
        "PUT /entries/{entry_id}/reading": {
            "json": READING | {"category_ids": [ids["category_id"]]}
        },
        "POST /entries/{entry_id}/read": {},
        "PATCH /entries/{entry_id}": {"json": {"text": f"{words} 2"}},
        "DELETE /entries/{entry_id}/add-ons/{name}": {},
        "DELETE /entries/{entry_id}/images/{image_id}": {},
        "DELETE /tasks/{task_id}": {},
        "DELETE /repeating-tasks/{repeating_task_id}": {},
        "DELETE /commitments/{commitment_id}": {},
        "DELETE /calendars/{calendar_id}": {},
        "DELETE /categories/{category_id}": {},
        "DELETE /entries/{entry_id}": {},
        "DELETE /sign-ins/{sign_in_id}": {},
        "POST /sign-ins/end-others": {},
    }


async def send(
    browser: httpx.AsyncClient, address: str, ids: Json, words: str = SECRET
) -> httpx.Response:
    method, path = address.split(" ")
    return await browser.request(method, path.format(**ids), **requests(ids, words)[address])


async def make(browser: httpx.AsyncClient, method: str, path: str, **sent: Any) -> Any:
    response = await browser.request(method, path, **sent)
    assert response.is_success, f"{path}: {response.text}"
    return response.json()


async def save_one_of_everything(ada: httpx.AsyncClient) -> Json:
    """Everything an account can have, with `SECRET` in its text. The ids, by their names."""
    sentence, title = {"sentence": SECRET}, {"title": SECRET}
    due = {"due_at": "2099-01-09T09:00:00Z"}
    category = await make(ada, "POST", "/categories", json={"name": SECRET})
    entry = await make(ada, "POST", "/entries", json={"text": SECRET})
    path = f"/entries/{entry['id']}"
    reading = READING | {
        "category_ids": [category["id"]],
        "new_categories": [f"{SECRET} too"],
        "actions": [sentence | {"details": {"kind": "reminder"} | title | due, "add_now": False}],
    }
    read = await make(ada, "PUT", f"{path}/reading", json=reading)
    image = await make(ada, "POST", f"{path}/images", content=JPEG)
    await make(ada, "PUT", f"{path}/add-ons/priority", json={"level": "low"})
    reminder = await make(ada, "POST", "/reminders", json=title | due)
    details = {"duration_minutes": 60, "activity": SECRET}
    task = await make(ada, "POST", "/tasks", json=title | details)
    repeating = await make(
        ada, "POST", "/repeating-tasks", json=title | {"repeats": "daily", "first_day": DAY}
    )
    commitment = await make(
        ada,
        "POST",
        "/commitments",
        json=title | {"starts_at": TEN, "ends_at": f"{DAY}T11:00:00Z", "repeats": "weekly"},
    )
    calendar = await make(
        ada, "POST", "/calendars/file", params={"name": SECRET}, content=calendar_of(SECRET)
    )
    block = {"task_id": task["id"], "starts_at": NINE, "ends_at": TEN}
    plan = await make(
        ada, "PUT", f"/day-plans/{DAY}", json={"day": DAY, "base_version": 0, "blocks": [block]}
    )
    sign_ins = await make(ada, "GET", "/sign-ins")
    return {
        "category_id": category["id"],
        "entry_id": entry["id"],
        "image_id": image["id"],
        "action_id": read["actions"][0]["id"],
        "suggestion_id": read["suggested_categories"][0]["id"],
        "reminder_id": reminder["id"],
        "task_id": task["id"],
        "repeating_task_id": repeating["id"],
        "commitment_id": commitment["id"],
        "calendar_id": calendar["id"],
        "block_id": plan["blocks"][0]["id"],
        "sign_in_id": next(each["id"] for each in sign_ins if not each["current"]),
        "version": 1,
        "day": DAY,
        "name": "priority",
    }


@pytest.fixture
async def shared_app(app: FastAPI, engine: AsyncEngine, settings: Settings, clock: Any) -> FastAPI:
    """With code in both slots, so that every address does its work."""

    async def plan(_inputs: object) -> object:
        return {"day": DAY, "base_version": 1, "blocks": []}

    async def read(_inputs: object) -> object:
        return READING

    async def fetch(_link: str) -> bytes:
        return calendar_of("Lunch")

    return create_app(
        settings,
        engine=engine,
        planner_clock=clock,
        day_planner=plan,
        entry_reader=read,
        fetch_calendar=fetch,
    )


@pytest.fixture
async def ada(shared_app: FastAPI, clock: Any) -> AsyncIterator[httpx.AsyncClient]:
    stores = shared_app.state
    await signed_in(stores.accounts, stores.sign_ins, ADA, clock())  # on another device
    cookie = await signed_in(stores.accounts, stores.sign_ins, ADA, clock())
    async with browser_with(shared_app, cookie) as browser:
        yield browser


@pytest.fixture
async def bob(
    ada: httpx.AsyncClient, shared_app: FastAPI, clock: Any
) -> AsyncIterator[httpx.AsyncClient]:
    stores = shared_app.state
    await signed_in(stores.accounts, stores.sign_ins, BOB, clock())  # on another device
    cookie = await signed_in(stores.accounts, stores.sign_ins, BOB, clock())
    async with browser_with(shared_app, cookie) as browser:
        yield browser


def browser_with(app: FastAPI, cookie: str) -> httpx.AsyncClient:
    address = app.state.settings.app_address
    cookies = httpx.Cookies()
    # The name httpx gives to localhost, so that a new cookie takes the place of this one.
    cookies.set("sign_in", cookie, domain="localhost.local")
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=address,
        headers={"Origin": address},
        cookies=cookies,
    )


def unknown(ids: Json) -> Json:
    """Ids that nothing has."""
    return {name: str(uuid4()) if name.endswith("_id") else id_ for name, id_ in ids.items()}


NOTHING = unknown(
    dict.fromkeys(
        [
            *("category_id", "entry_id", "image_id", "action_id", "suggestion_id", "reminder_id"),
            *("task_id", "repeating_task_id", "commitment_id", "calendar_id", "block_id"),
            "sign_in_id",
        ],
        "",
    )
    | {"version": 0, "day": DAY, "name": "priority"}
)


def addresses(routes: Iterable[BaseRoute]) -> set[str]:
    """Also those left out of the API's description. Fails on a kind of route it doesn't know."""
    found: set[str] = set()
    for route in routes:
        if isinstance(route, _IncludedRouter):
            assert not route.include_context.prefix, "add the prefix to the addresses below"
            found |= addresses(route.original_router.routes)
        else:
            assert isinstance(route, Route | APIRoute), route
            found |= {f"{method} {route.path}" for method in (route.methods or set()) - {"HEAD"}}
    return found


def test_every_address_is_covered_here(app: FastAPI) -> None:
    assert addresses(app.routes) == OPEN | requests(NOTHING).keys()


async def test_without_a_sign_in_every_address_is_refused(anon: httpx.AsyncClient) -> None:
    old_token, made_up = {"Authorization": "Bearer dev-token"}, {"Cookie": "sign_in=made-up"}
    for headers in ({}, old_token, made_up):
        anon.headers.update({"Origin": "http://localhost:8000", **headers})
        for address in requests(NOTHING):
            response = await send(anon, address, NOTHING)
            assert (response.status_code, response.json()) == (
                401,
                {"detail": "not signed in"},
            ), address


async def test_no_address_shows_or_changes_what_another_account_has(
    ada: httpx.AsyncClient, bob: httpx.AsyncClient
) -> None:
    adas = await save_one_of_everything(ada)
    reads = [address for address in requests(adas) if address.startswith("GET ")]
    before = {address: (await send(ada, address, adas)).text for address in reads}

    for address in requests(adas):
        made_up = unknown(adas) | {"version": 0}
        for_adas = await send(bob, address, adas | {"version": 0}, "Scales")
        for_nothing = await send(bob, address, made_up, "Arpeggios")
        # The same answer as for something that isn't there, so Bob can't tell that it is.
        assert for_adas.status_code == for_nothing.status_code, f"{address}: {for_adas.text}"
        if not for_adas.is_success or address in reads:
            assert without(adas, for_adas) == without(made_up, for_nothing), address
        assert SECRET not in for_adas.text, address

    everything = [await send(bob, address, unknown(adas), "Scales") for address in reads]
    shown_to_bob = "".join(response.text for response in everything)
    for name, value in adas.items():
        assert not name.endswith("_id") or value not in shown_to_bob, name
    assert SECRET not in shown_to_bob
    assert ADA.email not in shown_to_bob
    assert {address: (await send(ada, address, adas)).text for address in reads} == before


async def test_one_id_of_another_account_among_your_own_is_refused(
    ada: httpx.AsyncClient, bob: httpx.AsyncClient
) -> None:
    """Such as filing your own entry under someone else's category."""
    adas, bobs = await save_one_of_everything(ada), await save_one_of_everything(bob)
    mixed = 0
    for address in requests(bobs):
        used = [name for name in bobs if name.endswith("_id") and uses(address, bobs, name)]
        for name in used if len(used) > 1 else []:
            for_adas = await send(bob, address, bobs | {name: adas[name]})
            made_up = bobs | {name: str(uuid4())}
            for_nothing = await send(bob, address, made_up)
            assert for_adas.status_code in (404, 422), f"{address} with {name}: {for_adas.text}"
            assert for_adas.text.replace(adas[name], "") == for_nothing.text.replace(
                made_up[name], ""
            ), f"{address} with {name}"
            mixed += 1
    assert mixed >= 6


def uses(address: str, ids: Json, name: str) -> bool:
    return f"{{{name}}}" in address or ids[name] in json.dumps(requests(ids)[address], default=repr)


def without(ids: Json, response: httpx.Response) -> str:
    text = response.text
    for name, value in ids.items():
        if name.endswith("_id"):
            text = text.replace(value, name)
    return text


async def test_the_owner_of_it_all_can_use_every_address(
    ada: httpx.AsyncClient,
) -> None:
    """Else the test above could pass because nobody can."""
    adas = await save_one_of_everything(ada)
    for address in requests(adas):
        response = await send(ada, address, adas)
        # 409 also means that it was found, but has been answered, changed or not started.
        assert response.is_success or response.status_code == 409, f"{address}: {response.text}"


@pytest.mark.parametrize(
    ("address", "name"),
    [
        ("POST /entries", "entry_id"),
        ("POST /categories", "category_id"),
        ("POST /tasks", "task_id"),
        ("POST /repeating-tasks", "repeating_task_id"),
        ("POST /commitments", "commitment_id"),
    ],
)
async def test_an_id_that_another_account_used_says_only_that_it_is_taken(
    ada: httpx.AsyncClient, bob: httpx.AsyncClient, address: str, name: str
) -> None:
    adas = await save_one_of_everything(ada)
    method, path = address.split(" ")
    body = requests(NOTHING)[address]["json"] | {"id": adas[name]}
    body.pop("entry_id", None)
    refused = await bob.request(method, path, json=body)
    assert refused.status_code == 409
    assert "was already used for a different" in refused.json()["detail"]
    assert SECRET not in json.dumps(refused.json())
