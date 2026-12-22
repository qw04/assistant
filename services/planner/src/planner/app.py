"""Run with: uvicorn planner.app:create_app --factory

The HTTP side only serves health checks; the work is the background loop.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_engine, make_sessions
from assistant_observability import configure_logging
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from planner.loop import ReminderSync
from planner.settings import Settings

log = structlog.get_logger()


def create_app(
    settings: Settings | None = None, engine: AsyncEngine | None = None, start_loop: bool = True
) -> FastAPI:
    settings = settings or Settings.model_validate({})  # fields come from the environment
    configure_logging(settings.log_level)
    owns_engine = engine is None
    db = engine or make_engine(settings.database_url)
    sessions = make_sessions(db)
    sync = ReminderSync(
        PlannerStore(sessions),
        ReminderStore(sessions),
        owner=settings.owner_user_id,
        timezone=settings.owner_timezone,
        interval_seconds=settings.poll_interval_seconds,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(sync.run(stop)) if start_loop else None
        log.info("planner.started", interval_seconds=settings.poll_interval_seconds)
        yield
        stop.set()
        if task is not None:
            await task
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
