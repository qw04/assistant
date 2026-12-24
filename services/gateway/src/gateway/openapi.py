"""Print the API's own description, from which the web app's types are generated.

python -m gateway.openapi   # needs no database and no settings
"""

import json
import sys

from pydantic import SecretStr

from gateway.app import create_app
from gateway.settings import Settings


def main() -> None:
    unused = Settings(
        database_url="postgresql+asyncpg://unused", api_token=SecretStr("unused"), web_folder=None
    )
    json.dump(create_app(unused).openapi(), sys.stdout)


if __name__ == "__main__":
    main()
