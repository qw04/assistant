"""The real gateway on the test database, for the web app's browser tests.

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

from assistant_database.testing import database_url_for_tests, migrated_engine, truncate
from gateway.app import create_app
from gateway.settings import Settings
from tests.libraries import LIBRARIES


async def main() -> None:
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
