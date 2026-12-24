"""Bring every domain library's schema up to date, and give each service its rights there.

python -m gateway.migrate   # uses DATABASE_URL, and DATABASE_PASSWORD_FILE if it is set

It runs as the owner of the schemas (ADR 0016).
"""

import asyncio
import os
from pathlib import Path

from assistant_database.engine import make_engine
from assistant_database.migrations import upgrade
from assistant_database.users import allow_services

LIBRARIES = ("assistant_accounts", "assistant_reminders", "assistant_journal", "assistant_planner")


async def migrate(database_url: str, password_file: Path | None = None) -> None:
    engine = make_engine(database_url, password_file)
    try:
        for library in LIBRARIES:
            await upgrade(engine, library)
        await allow_services(engine)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    given = os.environ.get("DATABASE_PASSWORD_FILE")
    asyncio.run(migrate(os.environ["DATABASE_URL"], Path(given) if given else None))
