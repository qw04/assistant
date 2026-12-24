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
from assistant_accounts.sign_ins import SignInStore, UsedSignIn
from assistant_accounts.store import AccountStore, LetIn
from assistant_accounts.testing import ADA, BOB, Person, StandInGoogle, signed_in
from assistant_database.testing import truncate
from gateway.app import create_app
from gateway.settings import Settings

APP = "http://localhost:8000"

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


async def go_to_google(browser: httpx.AsyncClient, then: str = "") -> str:
    response = await browser.get("/auth/google", params={"then": then})
    assert response.status_code == 303
    return response.headers["Location"]


async def sign_in(
    browser: httpx.AsyncClient, google: StandInGoogle, person: Person = ADA
) -> httpx.Response:
    return await browser.get(google.allow(await go_to_google(browser), person))


def problem(response: httpx.Response, then: str = "/app/") -> str:
    """Why someone was led back to the sign-in page, from which they can go on to `then`."""
    page = httpx.URL(response.headers["Location"])
    assert (response.status_code, page.path, page.params["then"]) == (303, "/app/sign-in", then)
    return page.params["problem"]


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
    assert (response.status_code, response.headers["Location"]) == (303, "/app/")
    assert (await browser.get("/account")).json() == {
        "id": "me",
        "email": "ada@example.com",
        "name": "Ada",
    }
    assert (await browser.post("/categories", json={"name": "Piano"})).status_code == 201


async def test_signing_in_leads_back_to_where_you_were(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    page = "/app/journal/some%20entry?sort=priority&x=1"
    response = await browser.get(google.allow(await go_to_google(browser, page), ADA))
    assert response.headers["Location"] == page


async def test_a_failed_sign_in_can_still_lead_back_to_where_you_were(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    page = "/app/journal?sort=priority&x=1"
    eve = Person("1003", "eve@example.com", "Eve")
    refused = await browser.get(google.allow(await go_to_google(browser, page), eve))
    assert problem(refused, page) == "not-let-in"


@pytest.mark.parametrize(
    "elsewhere",
    [
        "https://evil.example/app/",
        "//evil.example/app/",
        "/\\evil.example",
        "/app",
        "/auth/google",
        "/app/../docs",
        "/app/journal/%2E%2e/../docs",
        "/app/..",
        "/app/..\\docs",
        "/app/\r\nSet-Cookie: a=b",
        "/app/\x00",
        f"/app/{'a' * 500}",
    ],
)
async def test_signing_in_never_leads_out_of_the_app(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, elsewhere: str
) -> None:
    response = await browser.get(google.allow(await go_to_google(browser, elsewhere), ADA))
    assert response.headers["Location"] == "/app/"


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
    assert problem(await sign_in(browser, google, person)) == "not-let-in"
    assert (await browser.get("/account")).status_code == 401
    assert await everything_kept(engine) == before


async def test_a_linked_account_cannot_be_taken_by_someone_new_with_its_address(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(new_browser(), google)
    response = await sign_in(new_browser(), google, Person("1003", ADA.email))
    assert problem(response) == "not-let-in"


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
    assert problem(await sign_in(browser, google)) == "bad-answer"
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_not_signed_by_google_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.signing_key = StandInGoogle().signing_key
    assert problem(await sign_in(browser, google)) == "bad-answer"
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_signed_with_a_key_google_does_not_list_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.key_id = "2"
    assert problem(await sign_in(browser, google)) == "bad-answer"


async def test_google_not_knowing_the_app_is_refused(
    settings: Settings, engine: AsyncEngine, google: StandInGoogle, accounts: AccountStore
) -> None:
    wrong = settings.model_copy(update={"google_client_secret": SecretStr("wrong")})
    app = create_app(wrong, engine=engine, google_transport=google.transport)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=APP) as browser:
        assert problem(await sign_in(browser, google)) == "bad-answer"


async def test_an_answer_works_once(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    google.codes_last = True  # so it is the assistant that refuses it
    way_back = google.allow(await go_to_google(browser), ADA)
    cookies = httpx.Cookies(browser.cookies)
    assert (await browser.get(way_back)).status_code == 303
    browser.cookies = cookies
    assert problem(await browser.get(way_back)) == "over"
    assert (await browser.get("/account")).status_code == 401


async def test_an_answer_must_come_to_the_browser_that_asked(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    """Else someone could sign you in to their account without you noticing."""
    way_back = google.allow(await go_to_google(new_browser()), BOB)
    never_asked, asked_too = new_browser(), new_browser()
    await go_to_google(asked_too)
    for browser in (never_asked, asked_too):
        assert problem(await browser.get(way_back)) == "over"
        assert (await browser.get("/account")).status_code == 401


async def test_an_answer_must_come_within_ten_minutes(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore, clock: Any
) -> None:
    way_back = google.allow(await go_to_google(browser), ADA)
    clock.now += timedelta(minutes=10)
    assert problem(await browser.get(way_back)) == "over"


async def test_cancelling_at_google(browser: httpx.AsyncClient) -> None:
    state = httpx.URL(await go_to_google(browser)).params["state"]
    response = await browser.get(f"/auth/google/callback?error=access_denied&state={state}")
    assert problem(response) == "cancelled"


@pytest.mark.parametrize(
    ("failure", "why"),
    [
        (httpx.ConnectError("no route"), "no-answer"),
        (httpx.Response(503), "no-answer"),
        (httpx.Response(200, text="<html>"), "no-answer"),
        (httpx.Response(200, json=[]), "no-answer"),
        (httpx.Response(400, json={"error": "invalid_grant"}), "bad-answer"),
        (httpx.Response(200, json={"keys": []}), "bad-answer"),
    ],
)
async def test_google_failing(
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
    failure: httpx.Response | httpx.HTTPError,
    why: str,
) -> None:
    google.failure = failure
    assert problem(await sign_in(browser, google)) == why


async def test_an_account_is_known_by_googles_id_after_the_first_sign_in(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore
) -> None:
    await sign_in(new_browser(), google)
    browser = new_browser()
    await sign_in(browser, google, Person(ADA.subject, "ada@new.example", "Ada L"))
    assert (await browser.get("/account")).json() == {
        "id": "me",
        "email": "ada@new.example",
        "name": "Ada L",
    }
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
    for _ in range(2):
        clock.now += timedelta(days=29, hours=23)
        assert (await browser.get("/account")).status_code == 200
    clock.now += timedelta(days=30)
    assert (await browser.get("/account")).status_code == 401


async def use_for(days: int, browser: httpx.AsyncClient, clock: Any) -> None:
    """Uses the app every day, so that the sign-in never ends for want of use."""
    for _ in range(days):
        clock.now += timedelta(days=1)
        assert (await browser.get("/account")).status_code == 200


async def test_a_sign_in_ends_after_90_days_however_much_it_is_used(
    browser: httpx.AsyncClient,
    google: StandInGoogle,
    accounts: AccountStore,
    clock: Any,
    engine: AsyncEngine,
) -> None:
    await sign_in(browser, google)
    await use_for(89, browser, clock)
    browser.headers["User-Agent"] = "Laptop"
    clock.now += timedelta(days=1)
    assert (await browser.get("/account")).status_code == 401
    await sign_in(browser, google)
    assert [s["browser"] for s in (await browser.get("/sign-ins")).json()] == ["Laptop"]
    assert "Firefox" not in await everything_kept(engine)


async def test_a_sign_in_that_has_run_out_is_not_listed(
    new_browser: NewBrowser, google: StandInGoogle, accounts: AccountStore, clock: Any
) -> None:
    phone, laptop = new_browser("Phone"), new_browser("Laptop")
    await sign_in(phone, google)
    await use_for(80, phone, clock)
    await sign_in(laptop, google)
    await use_for(9, phone, clock)
    assert len((await laptop.get("/sign-ins")).json()) == 2
    clock.now += timedelta(days=1)
    assert [s["browser"] for s in (await laptop.get("/sign-ins")).json()] == ["Laptop"]


async def test_the_longest_sign_in_is_a_setting(
    settings: Settings,
    engine: AsyncEngine,
    google: StandInGoogle,
    accounts: AccountStore,
    clock: Any,
) -> None:
    shorter = settings.model_copy(update={"longest_sign_in_days": 7})
    app = create_app(shorter, engine=engine, planner_clock=clock, google_transport=google.transport)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=APP) as browser:
        await sign_in(browser, google)
        await use_for(6, browser, clock)
        clock.now += timedelta(days=1)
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


async def test_ending_the_others_gives_this_browser_a_new_secret(
    new_browser: NewBrowser,
    google: StandInGoogle,
    accounts: AccountStore,
    clock: Any,
) -> None:
    laptop, copy = new_browser(), new_browser()
    await sign_in(laptop, google)
    copy.cookies = httpx.Cookies(laptop.cookies)
    [before] = (await laptop.get("/sign-ins")).json()
    clock.now += timedelta(minutes=5)
    # Only the answer that changes the cookie gives one, so another can't put the old one back.
    assert "Set-Cookie" not in (await laptop.get("/account")).headers
    assert (await laptop.post("/sign-ins/end-others")).status_code == 204
    assert (await copy.get("/account")).status_code == 401
    [after] = (await laptop.get("/sign-ins")).json()
    assert (after["id"], after["signed_in_at"]) == (before["id"], before["signed_in_at"])


async def test_a_browser_signed_out_meanwhile_cannot_end_the_others(
    app: FastAPI,
    new_browser: NewBrowser,
    google: StandInGoogle,
    accounts: AccountStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    phone, laptop = new_browser(), new_browser()
    await sign_in(phone, google)
    await sign_in(laptop, google)
    sign_ins: SignInStore = app.state.sign_ins
    use = sign_ins.use

    async def use_and_sign_out(secret: str, now: datetime) -> UsedSignIn | None:
        used = await use(secret, now)
        await sign_ins.end_with_secret(secret)
        return used

    with monkeypatch.context() as patched:
        patched.setattr(sign_ins, "use", use_and_sign_out)
        assert (await laptop.post("/sign-ins/end-others")).status_code == 401
    assert (await phone.get("/account")).status_code == 200


async def test_two_who_end_the_others_at_once_do_not_both_stay(
    app: FastAPI, accounts: AccountStore, clock: Any
) -> None:
    """Such as the owner and someone with a copy of the cookie."""
    sign_ins: SignInStore = app.state.sign_ins
    secret = await signed_in(accounts, sign_ins, ADA, clock())
    renewed = await asyncio.gather(sign_ins.end_others(secret), sign_ins.end_others(secret))
    assert renewed.count(None) == 1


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
    assert "Max-Age=7776000" in cookie  # 90 days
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
        assert problem(await browser.get("/auth/google/callback")) == "over"
    clock.now += timedelta(minutes=5)
    for same_home in (browser, new_browser(address="2001:db8::2")):
        for address in ("/auth/google", "/auth/google/callback"):
            assert problem(await same_home.get(address)) == "too-often"
    for someone_else in ("2001:db8:0:1::1", "192.0.2.7", "a-socket"):
        await go_to_google(new_browser(address=someone_else))
    clock.now += timedelta(minutes=10)
    await go_to_google(browser)


async def test_the_first_account_has_everything_saved_before(
    client: httpx.AsyncClient,
    new_browser: NewBrowser,
    google: StandInGoogle,
    app: FastAPI,
    engine: AsyncEngine,
    clock: Any,
) -> None:
    await client.post("/entries", json={"text": "Tuned the piano."})
    await client.post("/tasks", json={"title": "Practise scales"})
    await client.post("/reminders", json={"title": "Ring", "due_at": "2027-01-10T09:00:00Z"})
    lists = ("/entries?include_quick=true", "/tasks", "/reminders")
    saved = [(await client.get(path)).json() for path in lists]
    assert all(saved)
    await truncate(engine, Accounts.metadata)  # as it was before there were accounts

    accounts: AccountStore = app.state.accounts
    assert await accounts.let_in(BOB.email, clock()) is LetIn.FIRST
    assert await accounts.let_in(ADA.email, clock()) is LetIn.NEW
    bobs, adas = new_browser(), new_browser()
    await sign_in(adas, google, ADA)
    await sign_in(bobs, google, BOB)
    assert [(await bobs.get(path)).json() for path in lists] == saved
    assert not any([(await adas.get(path)).json() for path in lists])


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


async def test_a_page_opened_by_someone_else_is_refused(
    browser: httpx.AsyncClient, google: StandInGoogle, accounts: AccountStore
) -> None:
    """A tab that Ada left open, once Bob has signed in to the same browser."""
    await sign_in(browser, google, BOB)
    bob = (await browser.get("/account")).json()["id"]
    opened_by_ada, opened_by_bob = {"X-Opened-By": "me"}, {"X-Opened-By": bob}
    entry = {"text": "Dear diary"}
    refused = await browser.post("/entries", json=entry, headers=opened_by_ada)
    assert refused.status_code == 412
    assert refused.json() == {"detail": "this page was opened by another account"}
    assert (await browser.get("/entries", headers=opened_by_ada)).status_code == 412
    assert (await browser.get("/entries", headers=opened_by_bob)).json() == []
    assert (await browser.post("/entries", json=entry, headers=opened_by_bob)).status_code == 201


@pytest.fixture
async def hosted(
    settings: Settings, engine: AsyncEngine, accounts: AccountStore
) -> AsyncIterator[tuple[httpx.AsyncClient, str, str]]:
    """The app at an https address, and what the cookies of Ada and Bob hold."""
    app = create_app(
        settings.model_copy(update={"app_address": "https://assistant.example"}), engine=engine
    )
    now = datetime.now(UTC)
    ada, bob = [
        await signed_in(app.state.accounts, app.state.sign_ins, person, now)
        for person in (ADA, BOB)
    ]
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url="https://assistant.example",
        headers={"Origin": "https://assistant.example"},
    ) as browser:
        yield browser, ada, bob


async def test_the_cookie_is_read_only_by_its_exact_name(
    hosted: tuple[httpx.AsyncClient, str, str],
) -> None:
    browser, ada, bob = hosted
    name = b"__Host-sign_in="
    for other in (b"\xa0" + name, b"\x1f" + name, b"__host-sign_in=", b"sign_in="):
        planted = other + bob.encode()
        alone = await browser.get("/account", headers={b"Cookie": planted})
        assert alone.status_code == 401
        beside = b"a=b;\t" + name + ada.encode() + b" ; c; " + planted
        answer = await browser.get("/account", headers={b"Cookie": beside})
        assert answer.json()["email"] == ADA.email


async def test_two_cookies_with_the_name_are_refused(
    hosted: tuple[httpx.AsyncClient, str, str],
) -> None:
    browser, ada, bob = hosted
    one, other = f"__Host-sign_in={ada}", f"__Host-sign_in={bob}"
    for headers in ([("Cookie", f"{one}; {other}")], [("Cookie", one), ("Cookie", other)]):
        for method, address in (("GET", "/account"), ("POST", "/auth/sign-out")):
            refused = await browser.request(method, address, headers=headers)
            assert refused.status_code == 400
            assert "clear the cookies" in refused.json()["detail"]
    for each in (one, other):
        assert (await browser.get("/account", headers={"Cookie": each})).status_code == 200
