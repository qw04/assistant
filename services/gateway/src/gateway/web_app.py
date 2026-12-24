"""Serves the built web app under /app, beside the API (ADR 0015)."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException
from starlette.responses import Response
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

# The browser itself refuses anything from another company's address.
_POLICY = "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"
_API_DOCS = "api-docs.html"
_HEADERS = {
    "Content-Security-Policy": _POLICY,
    "Referrer-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
}


class WebAppNotBuiltError(Exception):
    """The folder set for the web app doesn't hold a built one."""


class _WebApp(StaticFiles):
    """The built files. Any other address is a page of the app, which finds it itself."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        is_built_file = path.startswith("assets/")  # their names change with their content
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            if error.status_code != 404 or is_built_file:
                raise
            response = await super().get_response("index.html", scope)
        response.headers.update(_HEADERS)
        if path == _API_DOCS:  # its icons are written into its style sheet
            response.headers["Content-Security-Policy"] = f"{_POLICY}; img-src 'self' data:"
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if is_built_file else "no-cache"
        )
        return response


def serve_web_app(app: FastAPI, folder: Path) -> None:
    if not (folder / "index.html").is_file():
        raise WebAppNotBuiltError(f"no index.html in {folder}: run `npm run build` in web/")

    @app.get("/", include_in_schema=False)
    async def open_the_app() -> RedirectResponse:
        return RedirectResponse("/app/")

    @app.get("/docs", include_in_schema=False)
    async def open_the_docs() -> RedirectResponse:
        return RedirectResponse(f"/app/{_API_DOCS}")

    app.mount("/app", _WebApp(directory=folder, html=True), name="web_app")
