"""Letting people in with the command, and the settings that signing in needs."""

import asyncio
from typing import Any

import httpx
import pytest
from pydantic import SecretStr, ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine

from assistant_accounts.google import GooglePerson
from assistant_accounts.store import AccountStore
from assistant_database.engine import make_sessions
from assistant_database.testing import database_url_for_tests
from gateway.app import create_app
from gateway.let_in import let_in, main
from gateway.settings import Settings

ADA = GooglePerson("1001", "ada@example.com", email_confirmed=True, name=None)


async def test_the_command_lets_people_in(
    anon: httpx.AsyncClient, settings: Settings, engine: AsyncEngine, clock: Any
) -> None:
    assert "first account" in await let_in(settings, " Ada@Example.com ", undo=False)
    assert "already" in await let_in(settings, "ada@example.com", undo=False)
    assert await let_in(settings, "bob@example.com", undo=False) == "They can now sign in."
    accounts = AccountStore(make_sessions(engine), first_id="me")
    assert await accounts.account_of(ADA, clock()) == "me"


async def test_the_command_says_what_it_did_but_not_for_whom(
    anon: httpx.AsyncClient, settings: Settings, capsys: pytest.CaptureFixture[str]
) -> None:
    # In a thread, because the command starts an event loop of its own.
    await asyncio.to_thread(main, ["ada@example.com"], settings)
    said = capsys.readouterr().out
    assert said.startswith("They can now sign in.")
    assert "ada" not in said


async def test_a_mistyped_address_is_taken_back(
    anon: httpx.AsyncClient, settings: Settings, engine: AsyncEngine, clock: Any
) -> None:
    await let_in(settings, "ada@example.com", undo=False)
    assert await let_in(settings, "ada@example.com", undo=True) == "They can no longer sign in."
    assert "first account" in await let_in(settings, "ada@example.com", undo=False)
    await AccountStore(make_sessions(engine), first_id="me").account_of(ADA, clock())
    for email in ("ada@example.com", "eve@example.com"):  # signed in already, never let in
        with pytest.raises(SystemExit, match="Nothing changed"):
            await let_in(settings, email, undo=True)


async def test_the_saved_data_waits_for_the_right_address_even_if_others_were_let_in(
    anon: httpx.AsyncClient, settings: Settings, engine: AsyncEngine, clock: Any
) -> None:
    await let_in(settings, "dada@example.com", undo=False)
    await let_in(settings, "bob@example.com", undo=False)
    await let_in(settings, "dada@example.com", undo=True)
    assert "all the data" in await let_in(settings, "ada@example.com", undo=False)
    assert await AccountStore(make_sessions(engine), first_id="me").account_of(ADA, clock()) == "me"


@pytest.mark.parametrize("email", ["ada", "ada@example", "a b@example.com", f"{'a' * 320}@x.com"])
async def test_the_address_must_be_one(
    anon: httpx.AsyncClient, settings: Settings, email: str
) -> None:
    with pytest.raises(SystemExit, match="isn't an email address"):
        await let_in(settings, email, undo=False)


async def test_without_a_registration_with_google_the_rest_works(
    engine: AsyncEngine, settings: Settings
) -> None:
    unset = {"google_client_id": "", "google_client_secret": SecretStr("")}
    app = create_app(settings.model_copy(update=unset), engine=engine)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost:8000"
    ) as client:
        for address in ("/auth/google", "/auth/google/callback"):
            refused = await client.get(address)
            assert "problem=not-set-up" in refused.headers["Location"]
        assert (await client.get("/healthz")).status_code == 200


def settings_with(**values: str) -> Settings:
    return Settings.model_validate({"database_url": database_url_for_tests()} | values)


@pytest.mark.parametrize(
    ("given", "origin"),
    [
        ("http://localhost:8000/", "http://localhost:8000"),
        ("https://Assistant.example:443", "https://assistant.example"),
    ],
)
def test_the_apps_address_is_kept_as_browsers_write_it(given: str, origin: str) -> None:
    assert settings_with(app_address=given).app_address == origin


@pytest.mark.parametrize(
    "values",
    [
        {"app_address": "http://assistant.example"},
        {"app_address": "https://assistant.example/app"},
        {"google_client_id": "only-this"},
        {"google_client_secret": "only-this"},
        {"longest_sign_in_days": "0"},
    ],
)
def test_settings_that_would_not_work_are_refused_at_the_start(values: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        settings_with(**values)
