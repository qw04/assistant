"""Bring every domain library's schema up to date.

python -m gateway.migrate   # uses DATABASE_URL
"""

import asyncio
import os

from assistant_database.engine import make_engine
from assistant_database.migrations import upgrade

LIBRARIES = ("assistant_accounts", "assistant_reminders", "assistant_journal", "assistant_planner")


async def migrate(database_url: str) -> None:
    engine = make_engine(database_url)
    try:
        for library in LIBRARIES:
            await upgrade(engine, library)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(migrate(os.environ["DATABASE_URL"]))
