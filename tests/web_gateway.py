"""The real gateway on a test database of its own, for the web app's browser tests.

python -m tests.web_gateway   # Playwright starts it; see web/playwright.config.ts

It serves the app built for tests, and adds four addresses the real gateway doesn't have:
POST /test/empty takes everything out of the database, so each test starts with nothing.
POST /test/work has the planner and the scheduler do once what they otherwise do every few
seconds: give blocks their reminders, and fire the reminders that are due.
POST /test/clock sets the time it is for the API, which stays until the next /test/empty.
POST /test/cut-short/<action id> saves the answer "confirm" or "undo" and stops there, as a
crash would before the task or reminder is made or removed.
"""

import asyncio
import os
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from uuid import UUID

import uvicorn
from fastapi import Body
from pydantic import AwareDatetime, SecretStr
from sqlalchemy import make_url, text

from assistant_database.engine import make_engine, make_sessions
from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from assistant_events import ReminderDue
from assistant_journal.actions import ActionStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from gateway.app import create_app
from gateway.auth import Owner
from gateway.settings import Settings
from planner.loop import ReminderSync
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


async def _tell_nobody(event: ReminderDue) -> None:
    """Nothing in the tests listens for what fires."""


async def main() -> None:
    await use_own_database()
    with TemporaryDirectory() as images:
        settings = Settings(
            database_url=database_url_for_tests(),
            api_token=SecretStr(os.environ["API_TOKEN"]),
            images_folder=Path(images),
            web_folder=Path("web/dist-test"),
        )
        async with migrated_engine(LIBRARIES) as engine:
            set_to: datetime | None = None

            def clock() -> datetime:
                return set_to or datetime.now(UTC)

            app = create_app(settings, engine=engine, planner_clock=clock)

            @app.post("/test/empty", status_code=204)
            async def empty() -> None:
                nonlocal set_to
                set_to = None
                await truncate(engine, *LIBRARIES.values())

            sessions = make_sessions(engine)
            reminders = ReminderStore(sessions)

            @app.post("/test/work", status_code=204)
            async def work(owner: Owner) -> None:
                await ReminderSync(PlannerStore(sessions), reminders, owner, clock).tick()
                await Scheduler(reminders, _tell_nobody, clock).tick()

            @app.post("/test/clock", status_code=204)
            async def set_clock(now: Annotated[AwareDatetime, Body(embed=True)]) -> None:
                nonlocal set_to
                set_to = now

            @app.post("/test/cut-short/{action_id}", status_code=204)
            async def cut_short(
                action_id: UUID,
                step: Annotated[Literal["confirm", "undo"], Body(embed=True)],
                owner: Owner,
            ) -> None:
                actions: ActionStore = app.state.actions
                await (actions.confirm if step == "confirm" else actions.undo)(owner, action_id)

            port = int(os.environ["PORT"])
            await uvicorn.Server(uvicorn.Config(app, port=port, access_log=False)).serve()


if __name__ == "__main__":
    asyncio.run(main())
