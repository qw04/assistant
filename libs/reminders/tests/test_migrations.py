from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_database.testing import schema_differences
from assistant_reminders.models import Base


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        assert await conn.run_sync(schema_differences, Base.metadata) == []
