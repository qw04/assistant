from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.models import Base
from assistant_database.testing import migrated_engine


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine({"assistant_accounts": Base.metadata}) as engine:
        yield engine
