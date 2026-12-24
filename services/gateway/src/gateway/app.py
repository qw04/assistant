"""Run with: uvicorn gateway.app:create_app --factory"""

import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Any

import httpx
import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.attempts import AttemptStore
from assistant_accounts.google import Google
from assistant_accounts.sign_ins import SignInStore
from assistant_accounts.store import AccountStore
from assistant_database.engine import make_engine, make_sessions
from assistant_ical.fetching import fetch_calendar
from assistant_journal.actions import ActionStore
from assistant_journal.add_on_store import AddOnStore
from assistant_journal.add_ons import AddOn
from assistant_journal.categories import CategoryStore
from assistant_journal.files import LocalFolder
from assistant_journal.image_store import ImageStore
from assistant_journal.priority import PRIORITY
from assistant_journal.readings import ReadingStore
from assistant_journal.settings import JournalSettingsStore
from assistant_journal.store import JournalStore
from assistant_journal.suggestions import CategorySuggestionStore
from assistant_observability import configure_logging, kinds_of_error
from assistant_planner.calendars import CalendarStore, FetchCalendar
from assistant_planner.check_in_store import CheckInStore
from assistant_planner.commitment_store import CommitmentStore
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.settings_store import SettingsStore
from assistant_planner.store import PlannerStore
from assistant_reminders.store import ReminderStore
from gateway import (
    accounts,
    actions,
    add_ons,
    calendars,
    categories,
    check_ins,
    commitments,
    cookies,
    images,
    journal,
    owner_settings,
    planner,
    readings,
    reminders,
    repeating,
    suggestions,
)
from gateway.refusals import refused, without_values
from gateway.settings import Settings
from gateway.slowing import SignInLimit
from gateway.uploads import SizeLimit
from gateway.web_app import serve_web_app

log = structlog.get_logger()
ADD_ONS = (PRIORITY,)


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _google(settings: Settings, transport: httpx.AsyncBaseTransport | None) -> Google | None:
    """None until the app is registered with Google and its values are set."""
    if not settings.google_client_id:
        return None
    return Google(
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        way_back=f"{settings.app_address}/auth/google/callback",
        transport=transport,
    )


def _logged_path(path: str) -> str:
    """The address without the id of a sign-in, which stays out of the logs."""
    return "/sign-ins/..." if path.startswith("/sign-ins/") else path


def create_app(
    settings: Settings | None = None,
    engine: AsyncEngine | None = None,
    planner_clock: Callable[[], datetime] = _utc_now,
    day_planner: planner.DayPlanner | None = None,
    entry_reader: readings.EntryReader | None = None,
    fetch_calendar: FetchCalendar = fetch_calendar,
    journal_add_ons: Sequence[AddOn[Any]] = ADD_ONS,
    google_transport: httpx.AsyncBaseTransport | None = None,
) -> FastAPI:
    settings = settings or Settings.model_validate({})  # fields come from the environment
    configure_logging(settings.log_level)
    # It writes whole addresses, and the one Google sends people back to holds its answer.
    # Every request is logged below without them.
    logging.getLogger("uvicorn.access").disabled = True
    owns_engine = engine is None
    db = engine or make_engine(settings.database_url)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        log.info("gateway.started")
        yield
        if owns_engine:
            await db.dispose()

    app = FastAPI(
        title="Assistant gateway",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,  # /docs is a page built with the web app (ADR 0015)
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.engine = db
    sessions = make_sessions(db)
    app.state.accounts = AccountStore(sessions, first_id=settings.owner_user_id)
    app.state.sign_ins = SignInStore(sessions)
    app.state.attempts = AttemptStore(sessions)
    app.state.google = _google(settings, google_transport)
    app.state.sign_in_limit = SignInLimit()
    app.state.store = ReminderStore(sessions)
    app.state.journal = JournalStore(sessions)
    app.state.categories = CategoryStore(sessions)
    app.state.images = ImageStore(sessions, LocalFolder(settings.images_folder))
    app.state.add_ons = AddOnStore(sessions, journal_add_ons)
    app.state.actions = ActionStore(sessions)
    app.state.readings = ReadingStore(sessions)
    app.state.suggestions = CategorySuggestionStore(sessions)
    app.state.journal_settings = JournalSettingsStore(sessions)
    app.state.planner = PlannerStore(sessions)
    app.state.commitments = CommitmentStore(sessions)
    app.state.repeating = RepeatingTaskStore(sessions)
    app.state.owner_settings = SettingsStore(sessions)
    app.state.check_ins = CheckInStore(sessions)
    app.state.calendars = CalendarStore(sessions, fetch_calendar)
    app.state.planner_clock = planner_clock
    app.state.day_planner = day_planner
    app.state.entry_reader = entry_reader
    for module in (
        accounts,
        reminders,
        journal,
        categories,
        images,
        add_ons,
        actions,
        readings,
        suggestions,
        planner,
        repeating,
        commitments,
        calendars,
        check_ins,
        owner_settings,
    ):
        app.include_router(module.router)

    app.add_middleware(SizeLimit)

    @app.exception_handler(RequestValidationError)
    async def answer_invalid_request(request: Request, error: RequestValidationError) -> Response:
        """In place of FastAPI's own answer, which repeats what was sent."""
        return await http_exception_handler(request, refused(without_values(error.errors())))

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id", "")[:64] or uuid.uuid4().hex
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)
        try:
            response = await call_next(request)
        except Exception as error:  # caught here, because uvicorn would log its message
            log.error("http.failed", **kinds_of_error(error))
            response = PlainTextResponse("Internal Server Error", 500)
        response.headers["X-Request-ID"] = request_id
        if secret := getattr(request.state, "keep_signed_in", None):
            cookies.SIGN_IN.set(request, response, secret)
        log.info(
            "http.request",
            method=request.method,
            path=_logged_path(request.url.path),
            status=response.status_code,
        )
        return response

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

    if settings.web_folder is not None:
        serve_web_app(app, settings.web_folder)
    return app
