"""
Connects the frontend to the app:

    from app.frontend.setup import register_frontend
    register_frontend(app)

It serves the pages, serves their stylesheet at /app-static, and makes any page a
browser asks for while signed out go to the login page.
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request

from app.frontend import links
from app.frontend.routes import router

STATIC_DIR = Path(__file__).resolve().parent / "static"


async def send_visitors_to_login(
    request: Request, exc: StarletteHTTPException
) -> Response:
    """A signed-out browser asking for a page goes to the login page. Everything else (a script's
    fetch, an API call, any other error) gets the usual response."""
    if exc.status_code == 401 and links.wants_html(
        request.method, request.url.path, request.headers.get("accept", "")
    ):
        return RedirectResponse(
            links.login_url(request.url.path, request.url.query), status_code=303
        )
    return await http_exception_handler(request, exc)


def register_frontend(app: FastAPI) -> None:
    app.mount("/app-static", StaticFiles(directory=STATIC_DIR), name="app-static")
    app.include_router(router)
    app.add_exception_handler(StarletteHTTPException, send_visitors_to_login)  # type: ignore
