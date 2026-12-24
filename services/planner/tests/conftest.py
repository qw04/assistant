from collections.abc import AsyncIterator
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from assistant_accounts.models import Base as Accounts
from assistant_accounts.store import AccountStore
from assistant_database.engine import make_sessions
from assistant_database.testing import migrated_engine, truncate
from assistant_planner.models import Base as Planner
from assistant_planner.repeating_store import RepeatingTaskStore
from assistant_planner.store import PlannerStore
from assistant_reminders.models import Base as Reminders
from assistant_reminders.store import ReminderStore

LIBRARIES = {
    "assistant_accounts": Accounts.metadata,
    "assistant_reminders": Reminders.metadata,
    "assistant_planner": Planner.metadata,
}


@pytest.fixture(scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with migrated_engine(LIBRARIES) as engine:
        yield engine


@pytest.fixture
async def sessions(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    await truncate(engine, *LIBRARIES.values())
    return make_sessions(engine)


@pytest.fixture
def accounts(sessions: async_sessionmaker[AsyncSession]) -> AccountStore:
    return AccountStore(sessions, first_id="me")


@pytest.fixture
def plans(sessions: async_sessionmaker[AsyncSession]) -> PlannerStore:
    return PlannerStore(sessions)


@pytest.fixture
def repeating(sessions: async_sessionmaker[AsyncSession]) -> RepeatingTaskStore:
    return RepeatingTaskStore(sessions)


@pytest.fixture
def reminders(sessions: async_sessionmaker[AsyncSession]) -> ReminderStore:
    return ReminderStore(sessions)


@pytest.fixture
async def let_me_in(accounts: AccountStore) -> None:
    """The service works for whoever has an account. The first one gets the id "me"."""
    await accounts.let_in("ada@example.com", datetime.now(UTC))
