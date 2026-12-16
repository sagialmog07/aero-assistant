"""Builds the app: the one place where every part is connected (docs/architecture.md)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import features, worker
from app.api import (
    agent_actions,
    agents,
    aircraft,
    audit,
    calendar,
    errors,
    sorties,
    tools,
    vehicles,
)
from app.api.messaging import notifications, push
from app.api.people import auth, employees, users
from app.api.planning import (
    availability,
    drafts,
    priorities,
    publication,
    recap,
    scheduling,
    today,
    week_notes,
)
from app.api.protection import RequestProtection
from app.api.rostering import office, shift_types, shifts, sites, swaps
from app.config import get_settings
from app.db import get_session


@asynccontextmanager
async def lifespan(api: FastAPI) -> AsyncIterator[None]:
    """For development. In production this app is mounted, so `app/serve.py` runs the jobs."""
    if not get_settings().run_jobs:
        yield
        return
    with worker.running():
        yield


_docs = get_settings().docs_enabled
app = FastAPI(
    title="Aero-Assistant",
    lifespan=lifespan,
    docs_url="/docs" if _docs else None,
    redoc_url="/redoc" if _docs else None,
    openapi_url="/openapi.json" if _docs else None,
)
app.add_middleware(RequestProtection)
errors.install(app)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(employees.router)
app.include_router(employees.managers_router)
app.include_router(audit.router)
app.include_router(availability.router)
app.include_router(shift_types.router)
app.include_router(shifts.router)
app.include_router(sites.router)
app.include_router(recap.router)
app.include_router(today.router)
app.include_router(week_notes.router)
app.include_router(week_notes.managers_router)
app.include_router(office.router)
app.include_router(tools.router)
app.include_router(aircraft.router)
app.include_router(aircraft.managers_router)
app.include_router(sorties.router)
app.include_router(vehicles.router)
app.include_router(vehicles.managers_router)
app.include_router(calendar.router)
app.include_router(calendar.managers_router)
app.include_router(scheduling.router)
app.include_router(drafts.router)
app.include_router(priorities.router)
app.include_router(publication.router)
app.include_router(publication.any_user_router)
app.include_router(swaps.router)
app.include_router(swaps.managers_router)
app.include_router(notifications.router)
app.include_router(push.router)
# Personal agents (D22) are on by default and can be switched off (AGENTS_ENABLED). When this
# file is run to print the API description, they are described either way.
if __name__ == "__main__" or get_settings().agents_enabled:
    app.include_router(agents.router)
    app.include_router(agent_actions.router)
# Optional add-ons, each switched on by its own setting. When this file is run to print
# the API description, all of them are described, so the frontend has their types.
if __name__ == "__main__":
    features.add_all(app)
else:
    features.install_enabled(app)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: lets hosting and monitoring ask "is the app up?"."""
    return {"status": "ok"}


@app.get("/health/db")
def database_health(database: Annotated[Session, Depends(get_session)]) -> dict[str, str]:
    """Whether the database answers. Do not poll it often: it keeps the database awake (D12)."""
    try:
        database.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise errors.ApiError(status.HTTP_503_SERVICE_UNAVAILABLE, "database_unavailable") from None
    return {"status": "ok"}


if __name__ == "__main__":
    # `uv run python -m app.main > frontend/openapi.json`: the API description, from which
    # the frontend's types are generated (`npm run api-types`).
    import json

    print(json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True))
