from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from assistant_reminders.store import ReminderStore
from assistant_reminders.testing import migrated_engine, truncate


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine() as engine:
        yield engine


@pytest.fixture
async def store(engine: AsyncEngine) -> ReminderStore:
    await truncate(engine)
    return ReminderStore(async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession))
