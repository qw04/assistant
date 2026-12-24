"""Run with: uvicorn scheduler.app:create_app --factory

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
from assistant_reminders.store import ReminderStore
from scheduler.loop import Scheduler
from scheduler.publish import log_event
from scheduler.settings import Settings

log = structlog.get_logger()


def create_app(
    settings: Settings | None = None, engine: AsyncEngine | None = None, start_loop: bool = True
) -> FastAPI:
    settings = settings or Settings.model_validate({})  # fields come from the environment
    configure_logging(settings.log_level)
    owns_engine = engine is None
    db = engine or make_engine(settings.database_url, settings.database_password_file)
    scheduler = Scheduler(
        ReminderStore(make_sessions(db)),
        publish=log_event,
        batch_size=settings.batch_size,
        interval_seconds=settings.poll_interval_seconds,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        stop = asyncio.Event()
        task = asyncio.create_task(scheduler.run(stop)) if start_loop else None
        log.info("scheduler.started", interval_seconds=settings.poll_interval_seconds)
        yield
        stop.set()
        if task is not None:
            await task
        if owns_engine:
            await db.dispose()

    app = FastAPI(title="Assistant scheduler", version="0.1.0", lifespan=lifespan)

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
