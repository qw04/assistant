from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.engine import make_sessions
from assistant_database.testing import migrated_engine, truncate
from assistant_reminders.models import Base
from assistant_reminders.store import ReminderStore


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine(
        {"assistant_reminders": Base.metadata}, "assistant_scheduler"
    ) as engine:
        yield engine


@pytest.fixture
async def store(engine: AsyncEngine) -> ReminderStore:
    await truncate(engine, Base.metadata)
    return ReminderStore(make_sessions(engine))
