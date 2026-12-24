from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.models import Base
from assistant_database.testing import schema_differences


async def test_migrations_match_the_models(engine: AsyncEngine) -> None:
    async with engine.connect() as conn:
        assert await conn.run_sync(schema_differences, Base.metadata) == []
