from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_reminders.db import make_sessions
from assistant_reminders.store import ReminderStore
from assistant_reminders.testing import migrated_engine, truncate


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine() as engine:
        yield engine


@pytest.fixture
async def store(engine: AsyncEngine) -> ReminderStore:
    await truncate(engine)
    return ReminderStore(make_sessions(engine))
