"""What the gateway answers, and logs, when it can't do what was asked."""

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from assistant_database.testing import database_url_for_tests

PRIVATE = "Told nobody about the piano"


async def test_a_refusal_says_where_and_what_but_not_what_was_sent(
    client: httpx.AsyncClient,
) -> None:
    body = {"title": PRIVATE * 20, "duration_minutes": PRIVATE, "entry_id": PRIVATE, PRIVATE: 1}
    refused = await client.post("/tasks", json=body)
    assert refused.status_code == 422
    assert refused.json()["detail"] == [
        {
            "type": "string_too_long",
            "loc": ["body", "title"],
            "msg": "String should have at most 200 characters",
            "ctx": {"max_length": 200},
        },
        {
            "type": "int_parsing",
            "loc": ["body", "duration_minutes"],
            "msg": "Input should be a valid integer, unable to parse string as an integer",
        },
        {"type": "uuid_parsing", "loc": ["body", "entry_id"], "msg": "must be a valid UUID"},
        {"type": "extra_forbidden", "loc": ["body"], "msg": "Extra inputs are not permitted"},
    ]


@pytest.mark.parametrize(
    ("path", "body"),
    [
        ("/settings", {"timezone": PRIVATE}),
        ("/settings", {"planning_hours": {PRIVATE: {"start": PRIVATE, "end": "10:00"}}}),
        ("/settings/journal", {"always_ask": PRIVATE}),
    ],
)
async def test_a_made_up_name_or_value_isnt_repeated(
    client: httpx.AsyncClient, path: str, body: dict[str, Any]
) -> None:
    refused = await client.patch(path, json=body)
    assert refused.status_code == 422
    assert PRIVATE not in refused.text


async def test_a_made_up_name_that_is_nested_isnt_repeated(client: httpx.AsyncClient) -> None:
    entry = (await client.post("/entries", json={"text": "Scales"})).json()
    nested: Any = "low"
    for _ in range(300):
        nested = {PRIVATE: nested}
    refused = await client.put(f"/entries/{entry['id']}/add-ons/priority", json=nested)
    assert refused.status_code == 422
    assert PRIVATE not in refused.text


async def test_long_headers_or_a_long_address_are_refused(client: httpx.AsyncClient) -> None:
    allowed = await client.get("/entries", headers={"X-Long": "a" * 15_000})
    assert allowed.status_code == 200
    for refused in (
        await client.get("/entries", headers={"X-Long": "a" * 16_384}),
        await client.get(f"/entries?x={'a' * 16_384}"),
    ):
        assert refused.status_code == 431
        assert refused.json()["detail"] == "the request's address and headers are over 16 KB"


async def test_a_refusal_lists_a_limited_number_of_problems(client: httpx.AsyncClient) -> None:
    body = {"text": "Scales"} | {f"field {n}": n for n in range(1000)}
    problems = (await client.post("/entries", json=body)).json()["detail"]
    assert len(problems) == 21
    assert problems[-1] == {"type": "more", "loc": ["body"], "msg": "and 980 more problems"}


async def test_an_unexpected_error_is_logged_without_its_values(
    app: FastAPI, client: httpx.AsyncClient, capfd: pytest.CaptureFixture[str]
) -> None:
    class Broken:
        async def get(self, _owner: str) -> None:
            try:
                raise KeyError(PRIVATE)
            except KeyError as error:
                raise RuntimeError(f"can't read {PRIVATE}") from error

    app.state.owner_settings = Broken()
    failed = await client.get("/settings")
    assert (failed.status_code, failed.text) == (500, "Internal Server Error")
    logged = "".join(capfd.readouterr())
    assert PRIVATE not in logged
    [error, request] = [json.loads(line) for line in logged.splitlines()]
    assert (error["event"], error["level"]) == ("http.failed", "error")
    assert error["kinds"] == ["builtins.RuntimeError", "builtins.KeyError"]
    assert "test_refusals.py" in error["raised_at"][-1]
    assert (request["event"], request["status"]) == ("http.request", 500)
    assert error["request_id"] == request["request_id"] == failed.headers["X-Request-ID"]


async def test_the_image_starts_a_server_that_limits_headers(tmp_path: Path) -> None:
    dockerfile = Path(__file__).parents[1] / "Dockerfile"
    [command] = re.findall(r"^CMD (\[.*\])", dockerfile.read_text().replace("\\\n", ""), re.M)
    arguments = [*json.loads(command), "--host", "127.0.0.1", "--port", "0"]
    server = await asyncio.create_subprocess_exec(
        *arguments,
        cwd=tmp_path,
        env=os.environ | {"DATABASE_URL": database_url_for_tests()},
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        assert server.stderr is not None
        started = b""
        while b"running on" not in started:
            started = await server.stderr.readline()
            assert started, "it stopped"
        [port] = re.findall(rb"127\.0\.0\.1:(\d+)", started)
        assert await _first_line(int(port), header_bytes=1000) == b"HTTP/1.1 200 OK\r\n"
        assert await _first_line(int(port), header_bytes=400_000) == b"HTTP/1.1 400 Bad Request\r\n"
    finally:
        server.terminate()
        await server.wait()


async def _first_line(port: int, header_bytes: int) -> bytes:
    """What the server answers to a request with a header of this size."""
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    writer.write(b"GET /healthz HTTP/1.1\r\nHost: localhost\r\nX-Long: ")
    writer.write(b"a" * header_bytes)
    if header_bytes < 16_384:
        writer.write(b"\r\n\r\n")  # a longer one is refused without waiting for its end
    try:
        return await asyncio.wait_for(reader.readline(), timeout=10)
    finally:
        writer.close()
