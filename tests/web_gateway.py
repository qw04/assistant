"""The real gateway on a test database of its own, for the web app's browser tests.

python -m tests.web_gateway   # Playwright starts it; see web/playwright.config.ts

It serves the app built for tests, and adds one address the real gateway doesn't have:
POST /test/empty takes everything out of the database, so each test starts with nothing.
"""

import asyncio
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from pydantic import SecretStr
from sqlalchemy import make_url, text

from assistant_database.engine import make_engine
from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from gateway.app import create_app
from gateway.settings import Settings
from tests.libraries import LIBRARIES


async def use_own_database() -> None:
    """Beside the one pytest uses, so that both can run at the same time."""
    pytests = make_url(database_url_for_tests())
    own = f"{pytests.database}_web"
    engine = make_engine(database_url_for_tests())
    async with engine.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        found = await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": own})
        if not found:
            await conn.execute(text(f'CREATE DATABASE "{own}"'))
    await engine.dispose()
    os.environ["TEST_DATABASE_URL"] = pytests.set(database=own).render_as_string(
        hide_password=False
    )


async def main() -> None:
    await use_own_database()
    with TemporaryDirectory() as images:
        settings = Settings(
            database_url=database_url_for_tests(),
            api_token=SecretStr(os.environ["API_TOKEN"]),
            images_folder=Path(images),
            web_folder=Path("web/dist-test"),
        )
        async with migrated_engine(LIBRARIES) as engine:
            app = create_app(settings, engine=engine)

            @app.post("/test/empty", status_code=204)
            async def empty() -> None:
                await truncate(engine, *LIBRARIES.values())

            port = int(os.environ["PORT"])
            await uvicorn.Server(uvicorn.Config(app, port=port, access_log=False)).serve()


if __name__ == "__main__":
    asyncio.run(main())
