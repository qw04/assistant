from collections.abc import AsyncIterator

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from assistant_reminders.models import Base
from gateway.app import create_app
from gateway.settings import Settings

TOKEN = "test-token"


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine({"assistant_reminders": Base.metadata}) as engine:
        yield engine


@pytest.fixture
def settings() -> Settings:
    return Settings(database_url=database_url_for_tests(), api_token=SecretStr(TOKEN))


@pytest.fixture
async def anon(engine: AsyncEngine, settings: Settings) -> AsyncIterator[httpx.AsyncClient]:
    await truncate(engine, Base.metadata)
    app = create_app(settings, engine=engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.fixture
def client(anon: httpx.AsyncClient) -> httpx.AsyncClient:
    anon.headers["Authorization"] = f"Bearer {TOKEN}"
    return anon
