from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import migrated_engine
from tests.libraries import LIBRARIES

pytest.register_assert_rewrite("tests.simulated_week")  # so its asserts say what differed


@pytest.fixture(scope="module")
async def engine() -> AsyncIterator[AsyncEngine]:
    """An empty database for each file."""
    async with migrated_engine(LIBRARIES) as engine:
        yield engine
