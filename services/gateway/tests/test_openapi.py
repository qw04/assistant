import json

import httpx
import pytest

from gateway import openapi


async def test_the_description_is_the_one_the_gateway_serves(
    anon: httpx.AsyncClient, capsys: pytest.CaptureFixture[str]
) -> None:
    openapi.main()
    printed = json.loads(capsys.readouterr().out)
    assert printed == (await anon.get("/openapi.json")).json()
    assert "/reminders" in printed["paths"]
