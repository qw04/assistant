from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.models import Base as Accounts
from assistant_accounts.testing import ADA, CLIENT_ID, CLIENT_SECRET, StandInGoogle, signed_in
from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from assistant_journal.models import Base as Journal
from assistant_planner.models import Base as Planner
from assistant_reminders.models import Base as Reminders
from gateway.app import create_app
from gateway.settings import Settings

APP = "http://localhost:8000"
LIBRARIES = {
    "assistant_accounts": Accounts.metadata,
    "assistant_reminders": Reminders.metadata,
    "assistant_journal": Journal.metadata,
    "assistant_planner": Planner.metadata,
}


class Clock:
    """The time it is for the gateway. Tests set `now` to move it."""

    now = datetime(2027, 1, 9, 6, 0, tzinfo=UTC)  # a Saturday, before planning hours

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine(LIBRARIES, "assistant_gateway") as engine:
        yield engine


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        database_url=database_url_for_tests(),
        google_client_id=CLIENT_ID,
        google_client_secret=SecretStr(CLIENT_SECRET),
        images_folder=tmp_path / "images",
        web_folder=None,
    )


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def google() -> StandInGoogle:
    return StandInGoogle()


@pytest.fixture
async def app(
    engine: AsyncEngine, settings: Settings, clock: Clock, google: StandInGoogle
) -> FastAPI:
    await truncate(engine, *LIBRARIES.values())
    return create_app(
        settings, engine=engine, planner_clock=clock, google_transport=google.transport
    )


@pytest.fixture
async def anon(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    """A browser that isn't signed in."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=APP) as client:
        yield client


@pytest.fixture
async def client(app: FastAPI, clock: Clock) -> AsyncIterator[httpx.AsyncClient]:
    """The owner's browser. Its `headers` sign in to any other gateway on the same database."""
    cookie = await signed_in(app.state.accounts, app.state.sign_ins, ADA, clock())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=APP,
        headers={"Origin": APP, "Cookie": f"sign_in={cookie}"},
    ) as client:
        yield client
