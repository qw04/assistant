from collections.abc import AsyncIterator

import pytest
from hypothesis import settings
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import migrated_engine
from assistant_journal.models import Base

# A slow CI machine must not fail a generated reading for taking too long.
settings.register_profile("assistant", deadline=None)
settings.load_profile("assistant")


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine({"assistant_journal": Base.metadata}) as engine:
        yield engine
