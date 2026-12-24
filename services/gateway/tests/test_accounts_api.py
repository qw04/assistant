import asyncio
import logging
import re
import socket
from collections import Counter
from collections.abc import AsyncIterator, Callable
from contextlib import AsyncExitStack
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import uvicorn
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.models import Base as Accounts
from assistant_accounts.store import AccountStore, LetIn
from assistant_accounts.testing import Person, StandInGoogle
from gateway.app import create_app
from gateway.settings import Settings

APP = "http://localhost:8000"
ADA = Person("1001", "ada@example.com", "Ada")
BOB = Person("1002", "bob@example.com", "Bob")

type NewBrowser = Callable[..., httpx.AsyncClient]


@pytest.fixture
async def new_browser(app: FastAPI) -> AsyncIterator[NewBrowser]:
    """Opens a browser with cookies of its own, showing the app."""
    async with AsyncExitStack() as opened:

        def open_browser(agent: str = "Firefox", address: str = "192.0.2.1") -> httpx.AsyncClient:
            client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app, client=(address, 1)),
                base_url=APP,
                headers={"Origin": APP, "User-Agent": agent},
            )
            opened.push_async_callback(client.aclose)
            return client

        yield open_browser


@pytest.fixture
def browser(new_browser: NewBrowser) -> httpx.AsyncClient:
    return new_browser()


@pytest.fixture
async def accounts(app: FastAPI, clock: Any) -> AccountStore:
    """With Ada and then Bob let in."""
    store: AccountStore = app.state.accounts
    for person in (ADA, BOB):
        await store.let_in(person.email, clock())
    return store


async def go_to_google(browser: httpx.AsyncClient) -> str:
    response = await browser.get("/auth/google")
    assert response.status_code == 303
    return response.headers["Location"]


async def sign_in(
    browser: httpx.AsyncClient, google: StandInGoogle, person: Person = ADA
) -> httpx.Response:
    return await browser.get(google.allow(await go_to_google(browser), person))


async def everything_kept(engine: AsyncEngine) -> str:
    """All rows of the accounts schema, as text."""
    async with engine.connect() as conn:
        rows = [
            str(row)
            for table in Accounts.metadata.sorted_tables
            for row in await conn.execute(select(table))
        ]
    return "\n".join(rows)


async def test_someone_let_in_signs_in_with_google(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    assert (await browser.get("/account")).status_code == 401
    response = await sign_in(browser, google)
    assert (response.status_code, response.headers["Location"]) == (303, "/")
    assert (await browser.get("/account")).json() == {"email": "ada@example.com", "name": "Ada"}
    assert (await browser.post("/categories", json={"name": "Piano"})).status_code == 201


async def test_google_is_asked_only_for_name_and_address(browser: httpx.AsyncClient) -> None:
    page = httpx.URL(await go_to_google(browser))
    assert page.host == "accounts.google.com"
    assert page.params["scope"] == "openid email profile"
    assert page.params["redirect_uri"] == f"{APP}/auth/google/callback"


@pytest.mark.parametrize(
    "person",
    [
        Person("1003", "eve@example.com", "Eve"),
        Person("1003", ADA.email, "Eve", email_verified=False),
    ],
)
async def test_anyone_else_is_turned_away_and_forgotten(
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
    engine: AsyncEngine,
    person: Person,
) -> None:
    before = await everything_kept(engine)
    assert (await sign_in(browser, google, person)).status_code == 403
    assert (await browser.get("/account")).status_code == 401
    assert await everything_kept(engine) == before


async def test_a_linked_account_cannot_be_taken_by_someone_new_with_its_address(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(new_browser(), google)
    response = await sign_in(new_browser(), google, Person("1003", ADA.email))
    assert response.status_code == 403


HOUR_AGO = datetime.now(UTC) - timedelta(hours=1)


@pytest.mark.parametrize(
    "claims",
    [
        {"aud": "another-app"},
        {"aud": ["assistant.apps.googleusercontent.com", "another-app"]},
        {"iss": "https://accounts.example.com"},
        {"exp": HOUR_AGO},
        {"exp": None},
        {"nonce": "of-another-sign-in"},
        {"nonce": None},
        {"sub": None},
        {"email": None},
        {"email": 5},
        {"email": f"{'a' * 320}@example.com"},
    ],
    ids=str,
)
async def test_an_answer_that_is_wrong_is_refused(
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
    claims: dict[str, Any],
) -> None:
    google.claims = claims
    assert (await sign_in(browser, google)).status_code == 400
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_not_signed_by_google_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.signing_key = StandInGoogle().signing_key
    assert (await sign_in(browser, google)).status_code == 400
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_signed_with_a_key_google_does_not_list_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.key_id = "2"
    assert (await sign_in(browser, google)).status_code == 400


async def test_google_not_knowing_the_app_is_refused(
    settings: Settings, engine: AsyncEngine, google: StandInGoogle, accounts: AccountStore
) -> None:
    wrong = settings.model_copy(update={"google_client_secret": SecretStr("wrong")})
    app = create_app(wrong, engine=engine, google_transport=google.transport)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=APP) as browser:
        assert (await sign_in(browser, google)).status_code == 400


async def test_an_answer_works_once(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.codes_last = True  # so it is the assistant that refuses it
    way_back = google.allow(await go_to_google(browser), ADA)
    cookies = httpx.Cookies(browser.cookies)
    assert (await browser.get(way_back)).status_code == 303
    browser.cookies = cookies
    assert (await browser.get(way_back)).status_code == 400
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_must_come_to_the_browser_that_asked(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    """Else someone could sign you in to their account without you noticing."""
    way_back = google.allow(await go_to_google(new_browser()), BOB)
    never_asked, asked_too = new_browser(), new_browser()
    await go_to_google(asked_too)
    for browser in (never_asked, asked_too):
        assert (await browser.get(way_back)).status_code == 400
        assert (await browser.get("/account")).status_code == 401


async def test_an_answer_must_come_within_ten_minutes(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, clock: Any
) -> None:
    way_back = google.allow(await go_to_google(browser), ADA)
    clock.now += timedelta(minutes=10)
    assert (await browser.get(way_back)).status_code == 400


async def test_cancelling_at_google(browser: httpx.AsyncClient) -> None:
    state = httpx.URL(await go_to_google(browser)).params["state"]
    response = await browser.get(f"/auth/google/callback?error=access_denied&state={state}")
    assert (response.status_code, response.json()) == (
        400,
        {"detail": "the sign-in was cancelled"},
    )


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (httpx.ConnectError("no route"), 502),
        (httpx.Response(503), 502),
        (httpx.Response(200, text="<html>"), 502),
        (httpx.Response(200, json=[]), 502),
        (httpx.Response(400, json={"error": "invalid_grant"}), 400),
        (httpx.Response(200, json={"keys": []}), 400),
    ],
)
async def test_google_failing(
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
    failure: httpx.Response | httpx.HTTPError,
    status: int,
) -> None:
    google.failure = failure
    assert (await sign_in(browser, google)).status_code == status


async def test_an_account_is_known_by_googles_id_after_the_first_sign_in(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(new_browser(), google)
    browser = new_browser()
    await sign_in(browser, google, Person(ADA.subject, "ada@new.example", "Ada L"))
    assert (await browser.get("/account")).json() == {"email": "ada@new.example", "name": "Ada L"}
    assert len((await browser.get("/sign-ins")).json()) == 2


async def test_a_new_address_that_someone_else_was_let_in_by_changes_nothing(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(new_browser(), google)
    browser = new_browser()
    await sign_in(browser, google, Person(ADA.subject, BOB.email, "Ada"))
    assert (await browser.get("/account")).json()["email"] == ADA.email
    assert (await sign_in(new_browser(), google, BOB)).status_code == 303


async def test_a_sign_in_lasts_until_unused_for_30_days(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, clock: Any
) -> None:
    await sign_in(browser, google)
    for _ in range(3):
        clock.now += timedelta(days=29, hours=23)
        response = await browser.get("/account")
        assert response.status_code == 200
        assert "Max-Age=2592000" in response.headers["Set-Cookie"]
    assert "Set-Cookie" not in (await browser.get("/account")).headers
    clock.now += timedelta(days=30)
    assert (await browser.get("/account")).status_code == 401


async def test_sign_ins_unused_for_30_days_are_not_kept(
    new_browser: NewBrowser,
    google: StandInGoogle,
    accounts: AccountStore,
    clock: Any,
    engine: AsyncEngine,
) -> None:
    await sign_in(new_browser("Old phone"), google)
    clock.now += timedelta(days=30)
    browser = new_browser("Laptop")
    await sign_in(browser, google)
    assert [s["browser"] for s in (await browser.get("/sign-ins")).json()] == ["Laptop"]
    assert "Old phone" not in await everything_kept(engine)


async def test_sign_ins_are_listed_and_ended(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore, clock: Any
) -> None:
    phone, laptop, tablet = new_browser("iPhone"), new_browser("Laptop"), new_browser("iPad")
    for browser in (phone, laptop, tablet):
        await sign_in(browser, google)
        clock.now += timedelta(hours=1)
    listed = (await laptop.get("/sign-ins")).json()
    assert [(s["browser"], s["current"], s["signed_in_at"], s["last_used_at"]) for s in listed] == [
        ("Laptop", True, "2027-01-09T07:00:00Z", "2027-01-09T09:00:00Z"),
        ("iPad", False, "2027-01-09T08:00:00Z", "2027-01-09T08:00:00Z"),
        ("iPhone", False, "2027-01-09T06:00:00Z", "2027-01-09T06:00:00Z"),
    ]
    for _ in range(2):
        assert (await laptop.delete(f"/sign-ins/{listed[2]['id']}")).status_code == 204
    assert (await phone.get("/account")).status_code == 401
    assert (await tablet.get("/account")).status_code == 200


async def test_all_other_sign_ins_are_ended_at_once(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    phone, laptop, bobs = new_browser(), new_browser(), new_browser()
    for browser, person in ((phone, ADA), (laptop, ADA), (bobs, BOB)):
        await sign_in(browser, google, person)
    assert (await laptop.post("/sign-ins/end-others")).status_code == 204
    assert (await phone.get("/account")).status_code == 401
    assert (await laptop.get("/account")).status_code == 200
    assert (await bobs.get("/account")).status_code == 200


async def test_the_api_token_can_end_every_sign_in(
    client: httpx.AsyncClient,
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
) -> None:
    await sign_in(browser, google)
    assert [s["current"] for s in (await client.get("/sign-ins")).json()] == [False]
    await client.post("/sign-ins/end-others")
    assert (await browser.get("/account")).status_code == 401


async def test_nobody_sees_or_ends_the_sign_ins_of_another(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    adas, bobs = new_browser(), new_browser()
    await sign_in(adas, google)
    await sign_in(bobs, google, BOB)
    [sign_in_of_ada] = (await adas.get("/sign-ins")).json()
    assert sign_in_of_ada["id"] not in (await bobs.get("/sign-ins")).text
    await bobs.delete(f"/sign-ins/{sign_in_of_ada['id']}")
    assert (await adas.get("/account")).status_code == 200


async def test_signing_out(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(browser, google)
    cookies = httpx.Cookies(browser.cookies)
    for _ in range(2):
        assert (await browser.post("/auth/sign-out")).status_code == 204
        assert "sign_in" not in browser.cookies
    browser.cookies = cookies  # a copy of the cookie is no use either
    assert (await browser.get("/account")).status_code == 401


async def test_signing_in_again_replaces_this_browsers_sign_in(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(browser, google)
    await sign_in(browser, google)
    assert len((await browser.get("/sign-ins")).json()) == 1


async def test_the_cookie_is_hidden_from_scripts_and_only_its_hash_is_kept(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, engine: AsyncEngine
) -> None:
    response = await sign_in(browser, google)
    cookie = next(c for c in response.headers.get_list("Set-Cookie") if c.startswith("sign_in="))
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie
    assert browser.cookies["sign_in"] not in await everything_kept(engine)


async def test_over_https_the_cookies_never_travel_in_the_clear(
    settings: Settings, engine: AsyncEngine, google: StandInGoogle, accounts: AccountStore
) -> None:
    address = "https://assistant.example"
    app = create_app(
        settings.model_copy(update={"app_address": address}),
        engine=engine,
        google_transport=google.transport,
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=address
    ) as browser:
        started = await browser.get("/auth/google")
        response = await browser.get(google.allow(started.headers["Location"], ADA))
        assert (await browser.get("/account")).status_code == 200
    given = started.headers.get_list("Set-Cookie") + response.headers.get_list("Set-Cookie")
    assert len(given) == 3
    assert all(c.startswith("__Host-") and "Secure" in c and "Path=/;" in c for c in given)


@pytest.mark.parametrize("origin", ["https://evil.example", "http://localhost:8001", "null", None])
async def test_a_change_asked_for_by_another_site_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, origin: str | None
) -> None:
    await sign_in(browser, google)
    del browser.headers["Origin"]
    headers = {} if origin is None else {"Origin": origin}
    for path in ("/categories", "/auth/sign-out", "/sign-ins/end-others"):
        response = await browser.post(path, json={"name": "Piano"}, headers=headers)
        assert response.status_code == 403
    assert (await browser.get("/categories", headers=headers)).json() == []


async def test_repeated_attempts_are_slowed_down(new_browser: NewBrowser, clock: Any) -> None:
    browser = new_browser(address="2001:db8::1")
    for _ in range(10):
        await go_to_google(browser)
        assert (await browser.get("/auth/google/callback")).status_code == 400
    clock.now += timedelta(minutes=5)
    for same_home in (browser, new_browser(address="2001:db8::2")):
        response = await same_home.get("/auth/google")
        assert response.status_code == 429
        assert 600 <= int(response.headers["Retry-After"]) <= 601
        assert (await same_home.get("/auth/google/callback")).status_code == 429
    for someone_else in ("2001:db8:0:1::1", "192.0.2.7", "a-socket"):
        await go_to_google(new_browser(address=someone_else))
    clock.now += timedelta(minutes=10)
    await go_to_google(browser)


async def test_the_first_account_has_everything_saved_before(
    client: httpx.AsyncClient,
    new_browser: NewBrowser,
    google: StandInGoogle,
    app: FastAPI,
    clock: Any,
) -> None:
    await client.post("/entries", json={"text": "Tuned the piano."})
    await client.post("/tasks", json={"title": "Practise scales"})
    await client.post("/reminders", json={"title": "Ring", "due_at": "2027-01-10T09:00:00Z"})
    lists = ("/entries?include_quick=true", "/tasks", "/reminders")
    saved = [(await client.get(path)).json() for path in lists]
    assert all(saved)
    assert (await client.get("/account")).status_code == 404

    accounts: AccountStore = app.state.accounts
    assert await accounts.let_in(ADA.email, clock()) is LetIn.FIRST
    assert await accounts.let_in(BOB.email, clock()) is LetIn.NEW
    adas, bobs = new_browser(), new_browser()
    await sign_in(bobs, google, BOB)
    await sign_in(adas, google, ADA)
    assert [(await adas.get(path)).json() for path in lists] == saved
    assert not any([(await bobs.get(path)).json() for path in lists])

    await adas.post("/categories", json={"name": "Piano"})
    assert [c["name"] for c in (await client.get("/categories")).json()] == ["Piano"]


async def test_people_let_in_at_the_same_moment_are_not_both_the_first(
    app: FastAPI, clock: Any
) -> None:
    accounts: AccountStore = app.state.accounts
    emails = [f"{name}@x.example" for name in ("a", "b", "c", "d", "A") * 4]
    results = await asyncio.gather(*(accounts.let_in(email, clock()) for email in emails))
    counts = Counter(results)
    assert counts == {LetIn.FIRST: 1, LetIn.NEW: 3, LetIn.ALREADY: 16}


class Server(uvicorn.Server):
    """A real one, which says when it is up."""

    def __init__(self, new_app: Callable[[], FastAPI]) -> None:
        super().__init__(uvicorn.Config(new_app, factory=True, port=0, log_level="debug"))
        self.up = asyncio.Event()

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        self.up.set()


async def test_nothing_about_a_sign_in_reaches_the_logs_and_no_token_is_kept(
    settings: Settings,
    engine: AsyncEngine,
    google: StandInGoogle,
    accounts: AccountStore,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Through a real server, which has logs of its own."""
    server = Server(lambda: create_app(settings, engine=engine, google_transport=google.transport))
    caplog.set_level(logging.DEBUG)
    serving = asyncio.create_task(server.serve())
    await server.up.wait()
    port = server.servers[0].sockets[0].getsockname()[1]
    async with httpx.AsyncClient(
        base_url=f"http://127.0.0.1:{port}", headers={"Origin": APP}
    ) as browser:
        seen = []
        for person in (Person("1003", "eve@example.com"), ADA):
            page = await go_to_google(browser)
            way_back = httpx.URL(google.allow(page, person)).raw_path.decode()
            seen += [browser.cookies["google_attempt"], httpx.URL(page).params["state"]]
            await browser.get(way_back)
        [listed] = (await browser.get("/sign-ins")).json()
        seen += [browser.cookies["sign_in"], listed["id"]]
        await browser.delete(f"/sign-ins/{listed['id']}")
    server.should_exit = True
    await serving
    out, err = capfd.readouterr()
    logged = out + err + caplog.text
    assert "auth.signed_in" in logged
    assert "/auth/google/callback" in logged
    assert len(google.answers) == 6
    kept = await everything_kept(engine)
    for secret in (*google.answers, *seen, ADA.email, "eve@example.com"):
        assert secret not in logged
    for secret in google.answers:
        assert secret not in kept
    assert not re.search(r"[\w-]{20,}\.[\w-]{20,}\.[\w-]{20,}", logged + kept)  # no token at all
