from collections.abc import AsyncIterator

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.models import Base as Accounts
from assistant_database.testing import migrated_engine
from assistant_journal.models import Base as Journal
from assistant_planner.models import Base as Planner
from assistant_reminders.models import Base as Reminders

pytest.register_assert_rewrite("tests.simulated_week")  # so its asserts say what differed


@pytest.fixture(scope="module")
async def engine() -> AsyncIterator[AsyncEngine]:
    """An empty database for each file."""
    libraries = {
        "assistant_accounts": Accounts.metadata,
        "assistant_reminders": Reminders.metadata,
        "assistant_journal": Journal.metadata,
        "assistant_planner": Planner.metadata,
    }
    async with migrated_engine(libraries) as engine:
        yield engine
