from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncEngine

from gateway.app import create_app
from gateway.settings import Settings
from gateway.web_app import WebAppNotBuiltError

PAGE = "<!doctype html><title>Assistant</title>"


@pytest.fixture
def web_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "web"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(PAGE)
    (folder / "assets" / "index-abc123.js").write_text("start()")
    (tmp_path / "secret.txt").write_text("not part of the app")
    return folder


@pytest.fixture
async def browser(
    engine: AsyncEngine, settings: Settings, web_folder: Path
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings.model_copy(update={"web_folder": web_folder}), engine=engine)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


@pytest.mark.parametrize("address", ["/", "/app"])
async def test_the_bare_address_leads_to_the_app(browser: httpx.AsyncClient, address: str) -> None:
    response = await browser.get(address, follow_redirects=True)
    assert response.url.path == "/app/"
    assert response.text == PAGE


@pytest.mark.parametrize("address", ["/app/journal", "/app/reminders", "/app/journal/some/entry"])
async def test_every_page_opens_from_its_own_address(
    browser: httpx.AsyncClient, address: str
) -> None:
    response = await browser.get(address)
    assert response.status_code == 200
    assert response.text == PAGE
    # A new version of the app must show at the next visit.
    assert response.headers["cache-control"] == "no-cache"


async def test_built_files_are_kept_by_the_browser(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/app/assets/index-abc123.js")
    assert response.text == "start()"
    assert "immutable" in response.headers["cache-control"]


async def test_a_missing_built_file_is_not_answered_with_the_page(
    browser: httpx.AsyncClient,
) -> None:
    assert (await browser.get("/app/assets/index-old.js")).status_code == 404


async def test_only_the_apps_own_files_are_served(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/app/%2e%2e/secret.txt")
    assert "not part of the app" not in response.text


async def test_the_browser_may_load_nothing_from_another_address(
    browser: httpx.AsyncClient,
) -> None:
    for address in ("/app/", "/app/assets/index-abc123.js"):
        headers = (await browser.get(address)).headers
        assert "default-src 'self'" in headers["content-security-policy"]
        assert "frame-ancestors 'none'" in headers["content-security-policy"]
        assert headers["x-content-type-options"] == "nosniff"


async def test_the_docs_load_nothing_from_another_address(browser: httpx.AsyncClient) -> None:
    response = await browser.get("/docs")
    assert response.headers["location"] == "/app/api-docs.html"


async def test_the_api_keeps_its_addresses(browser: httpx.AsyncClient) -> None:
    assert (await browser.get("/reminders")).status_code == 401
    assert (await browser.get("/healthz")).json() == {"status": "ok"}


async def test_without_a_built_app_only_the_api_is_served(anon: httpx.AsyncClient) -> None:
    assert (await anon.get("/app/")).status_code == 404
    assert (await anon.get("/healthz")).status_code == 200


def test_a_folder_without_the_built_app_stops_the_start(tmp_path: Path) -> None:
    settings = Settings(
        database_url="postgresql+asyncpg://unused",
        web_folder=tmp_path,
    )
    with pytest.raises(WebAppNotBuiltError, match=r"index\.html"):
        create_app(settings)
