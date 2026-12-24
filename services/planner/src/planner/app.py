"""Run with: uvicorn planner.app:create_app --factory

The HTTP side only serves health checks; the work is in the background loops.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.store import AccountStore
from assistant_database.engine import make_engine, make_sessions
from assistant_observability import configure_logging
from assistant_planner.calendars import CalendarStore
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from planner.loop import CalendarRefresh, EveryAccount, ReminderSync, RepeatingTasks
from planner.settings import Settings

log = structlog.get_logger()

EVERY_MINUTE = 60.0  # in seconds


def create_app(
    settings: Settings | None = None, engine: AsyncEngine | None = None, start_loop: bool = True
) -> FastAPI:
    settings = settings or Settings.model_validate({})  # fields come from the environment
    configure_logging(settings.log_level)
    owns_engine = engine is None
    db = engine or make_engine(settings.database_url)
    sessions = make_sessions(db)
    accounts = AccountStore(sessions, first_id=settings.owner_user_id)
    plans, reminders = PlannerStore(sessions), ReminderStore(sessions)
    calendars, repeating = CalendarStore(sessions), RepeatingTaskStore(sessions)

    async def everyone() -> set[str]:
        # The API token's owner has work to do before anyone is let in (ADR 0014).
        return {settings.owner_user_id, *await accounts.ids()}

    # Apart, so a slow calendar never holds up reminders.
    runners = (
        EveryAccount(
            everyone,
            lambda owner: ReminderSync(plans, reminders, owner),
            settings.poll_interval_seconds,
        ),
        EveryAccount(everyone, lambda owner: CalendarRefresh(calendars, owner), EVERY_MINUTE),
        EveryAccount(everyone, lambda owner: RepeatingTasks(repeating, owner), EVERY_MINUTE),
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        loops = [asyncio.create_task(runner.run(stop)) for runner in runners if start_loop]
        log.info("planner.started", interval_seconds=settings.poll_interval_seconds)
        yield
        stop.set()
        await asyncio.gather(*loops)
        if owns_engine:
            await db.dispose()

    app = FastAPI(title="Assistant planner", version="0.1.0", lifespan=lifespan)

    @app.get("/healthz", tags=["health"])
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz", tags=["health"], response_model=None)
    async def readyz() -> dict[str, str] | JSONResponse:
        try:
            async with db.connect() as conn:
                await conn.execute(text("SELECT 1"))
        except Exception:
            log.exception("readyz.database_unreachable")
            return JSONResponse({"status": "database unreachable"}, status_code=503)
        return {"status": "ready"}

    return app
