"""The real gateway on a test database of its own, for the web app's browser tests.

python -m tests.web_gateway   # Playwright starts it; see web/playwright.config.ts

It serves the app built for tests, and adds addresses the real gateway doesn't have:
POST /test/empty takes everything out of the database, so each test starts with nothing.
POST /test/sign-in lets Ada in, or Bob, and signs in the browser that sends it.
GET /test/google is where signing in leads, instead of to Google's own page.
POST /test/work has the planner and the scheduler do once what they otherwise do every few
seconds: give blocks their reminders, read calendars again and fire the reminders that are due.
POST /test/calendar-link sets what every calendar link leads to, or with null that it is gone.
POST /test/clock sets the time it is for the API, which stays until the next /test/empty.
Nobody is signed out by it, however far it moves.
POST /test/cut-short/<action id> saves the answer "confirm" or "undo" and stops there, as a
crash would before the task or reminder is made or removed.
"""

import asyncio
import os
from datetime import UTC, datetime
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID

import httpx
import uvicorn
from fastapi import Body, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import AwareDatetime, SecretStr
from sqlalchemy import make_url, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts import google as real_google
from assistant_accounts.testing import (
    ADA,
    BOB,
    CLIENT_ID,
    CLIENT_SECRET,
    Person,
    StandInGoogle,
    signed_in,
)
from assistant_database.engine import make_engine, make_sessions
from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from assistant_events import ReminderDue
from assistant_ical.fetching import fetch_calendar
from assistant_journal.actions import ActionStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from gateway import cookies
from gateway.app import create_app
from gateway.auth import Owner
from gateway.settings import Settings
from gateway.slowing import SignInLimit
from planner.loop import CalendarRefresh, ReminderSync
from scheduler.loop import Scheduler
from tests.libraries import LIBRARIES


async def use_own_database() -> None:
    """Beside the one pytest uses, so that both can run at the same time."""
    pytests = make_url(database_url_for_tests())
    own = f"{pytests.database}_web"
    engine = make_engine(database_url_for_tests())
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        found = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": own})
        if not found:
            await conn.execute(text(f'CREATE DATABASE "{own}"'))
    await engine.dispose()
    os.environ["TEST_DATABASE_URL"] = pytests.set(database=own).render_as_string(
        hide_password=False
    )


EVE = Person("1003", "eve@example.com", "Eve")
"""Has a Google account, but nobody let her in."""


async def empty_the_database(engine: AsyncEngine) -> None:
    """Again if a page of the last test was still loading: Postgres then may stop either one."""
    for _ in range(5):
        try:
            return await truncate(engine, *LIBRARIES.values())
        except DBAPIError as error:
            if "deadlock detected" not in str(error):
                raise
    raise RuntimeError("the last test's pages never stopped loading")


async def _tell_nobody(event: ReminderDue) -> None:
    """Nothing in the tests listens for what fires."""


class StandInCalendars:
    """Answers every calendar link in place of the internet, which tests don't reach."""

    def __init__(self) -> None:
        self.content: str | None = None

    async def fetch(self, link: str) -> bytes:
        """As the real one does it, but for the lookup and the connection."""
        return await fetch_calendar(link, self._look_up, httpx.MockTransport(self._answer))

    async def _look_up(self, _host: str, _port: int) -> list[str]:
        return ["93.184.215.14"]

    def _answer(self, _request: httpx.Request) -> httpx.Response:
        if self.content is None:
            return httpx.Response(404)
        return httpx.Response(200, stream=httpx.ByteStream(self.content.encode()))


async def main() -> None:
    await use_own_database()
    port = int(os.environ["PORT"])
    address = f"http://localhost:{port}"
    google = StandInGoogle()
    calendars = StandInCalendars()
    real_google.SIGN_IN_PAGE = f"{address}/test/google"
    with TemporaryDirectory() as images:
        settings = Settings(
            database_url=database_url_for_tests(),
            app_address=address,
            google_client_id=CLIENT_ID,
            google_client_secret=SecretStr(CLIENT_SECRET),
            images_folder=Path(images),
            web_folder=Path("web/dist-test"),
        )
        async with migrated_engine(LIBRARIES) as engine:
            set_to: datetime | None = None

            def clock() -> datetime:
                return set_to or datetime.now(UTC)

            app = create_app(
                settings,
                engine=engine,
                planner_clock=clock,
                fetch_calendar=calendars.fetch,
                google_transport=google.transport,
            )

            @app.post("/test/empty", status_code=204)
            async def empty() -> None:
                nonlocal set_to
                set_to = calendars.content = None
                await empty_the_database(engine)
                app.state.sign_in_limit = SignInLimit()

            @app.post("/test/sign-in", status_code=204)
            async def sign_in(request: Request, response: Response, who: str = "Ada") -> None:
                person = {"Ada": ADA, "Bob": BOB}[who]
                stores, browser = app.state, request.headers.get("user-agent")
                secret = await signed_in(stores.accounts, stores.sign_ins, person, clock(), browser)
                cookies.SIGN_IN.set(request, response, secret)

            @app.get("/test/google")
            async def choose_an_account(request: Request, state: str) -> HTMLResponse:
                page = str(request.url)
                ways = {person.name: google.allow(page, person) for person in (ADA, BOB, EVE)}
                ways["Cancel"] = f"/auth/google/callback?error=access_denied&state={state}"
                links = (f'<p><a href="{escape(way)}">{name}</a></p>' for name, way in ways.items())
                return HTMLResponse(f"<title>Not Google</title>{''.join(links)}")

            sessions = make_sessions(engine)
            reminders = ReminderStore(sessions)

            @app.post("/test/work", status_code=204)
            async def work(owner: Owner) -> None:
                await ReminderSync(PlannerStore(sessions), reminders, owner, clock).tick()
                await CalendarRefresh(app.state.calendars, owner, clock).tick()
                await Scheduler(reminders, _tell_nobody, clock).tick()

            @app.post("/test/calendar-link", status_code=204)
            async def set_calendar_link(
                content: Annotated[str | None, Body(embed=True)],
            ) -> None:
                calendars.content = content

            @app.post("/test/clock", status_code=204)
            async def set_clock(now: Annotated[AwareDatetime, Body(embed=True)]) -> None:
                nonlocal set_to
                set_to = now
                async with engine.begin() as conn:  # or months of jumping would sign everyone out
                    await conn.execute(
                        text(
                            "UPDATE accounts.sign_ins SET signed_in_at = :now, last_used_at = :now"
                        ),
                        {"now": now},
                    )

            @app.post("/test/cut-short/{action_id}", status_code=204)
            async def cut_short(
                action_id: UUID,
                step: Annotated[Literal["confirm", "undo"], Body(embed=True)],
                owner: Owner,
            ) -> None:
                actions: ActionStore = app.state.actions
                await (actions.confirm if step == "confirm" else actions.undo)(owner, action_id)

            await uvicorn.Server(uvicorn.Config(app, port=port, access_log=False)).serve()


if __name__ == "__main__":
    asyncio.run(main())
