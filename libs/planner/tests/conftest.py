from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import migrated_engine
from assistant_planner.models import Base


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine({"assistant_planner": Base.metadata}) as engine:
        yield engine
