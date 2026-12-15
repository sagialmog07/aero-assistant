"""The production entry point: the web app and the API at one address (D9, D11).

The API is mounted under `/api`, agents connect at the addresses their protocols fix (D22),
and the built frontend is served from every other path.
In development this file is not used: Vite serves the pages and forwards `/api` instead.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.responses import Response
from starlette.routing import Mount
from starlette.staticfiles import StaticFiles
from starlette.types import Lifespan, Scope

from app import worker
from app.agents.server import AgentApp
from app.api.request_log import RequestLog, configure_logging
from app.api.security_headers import SecurityHeaders
from app.config import get_settings
from app.main import app as api

DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"

# The build puts a hash of the content in each file name under assets/, so those never change.
_FOREVER = "public, max-age=31536000, immutable"
# The page and the service worker keep their names, so the browser must ask whether they changed.
_ASK_EVERY_TIME = "no-cache"


class WebApp(StaticFiles):
    """Files of the built frontend. Any other address gets the page, which routes it itself."""

    async def get_response(self, path: str, scope: Scope) -> Response:
        built_asset = Path(path).parts[:1] == ("assets",)
        try:
            response = await super().get_response(path, scope)
        except HTTPException as error:
            # A missing script must stay a 404, not turn into a page the browser cannot run.
            if error.status_code != 404 or built_asset:
                raise
            response = await super().get_response("index.html", scope)
        response.headers["Cache-Control"] = _FOREVER if built_asset else _ASK_EVERY_TIME
        return response


def create_app(dist: Path = DIST, lifespan: Lifespan[Starlette] | None = None) -> Starlette:
    """A factory, so importing this module does not require a built frontend.

    A mounted app's startup and shutdown hooks do not run, so what must run beside the API
    (the job worker) is given to this outer app as `lifespan`.
    """
    settings = get_settings()
    # With agents switched off nothing of them is built: their addresses answer 404 like
    # any other unknown path, and no agent session manager is started.
    agents = AgentApp(settings.app_origin) if settings.agents_enabled else None

    @asynccontextmanager
    async def everything(app: Starlette) -> AsyncIterator[None]:
        async with agents.running() if agents else nullcontext():
            if lifespan is None:
                yield
                return
            async with lifespan(app):
                yield

    return Starlette(
        routes=[
            Mount("/api", app=api),
            *(agents.routes() if agents else []),
            Mount("/", app=WebApp(directory=dist, html=True)),
        ],
        middleware=[Middleware(RequestLog), Middleware(SecurityHeaders, api_prefix="/api")],
        lifespan=everything,
    )


def production() -> Starlette:
    """What the server runs: the app and its jobs, with logs written as JSON lines."""
    configure_logging()
    return create_app(lifespan=worker.lifespan)
