"""Builds the app: the one place where every part is connected (docs/architecture.md)."""

from typing import Annotated

from fastapi import Depends, FastAPI, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import features
from app.api import (
    audit,
    auth,
    availability,
    calendar,
    employees,
    errors,
    publication,
    scheduling,
    shift_types,
    shifts,
    users,
    vehicles,
)
from app.api.protection import RequestProtection
from app.config import get_settings
from app.db import get_session

_docs = get_settings().docs_enabled
app = FastAPI(
    title="Aero-Assistant",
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
app.include_router(vehicles.router)
app.include_router(vehicles.managers_router)
app.include_router(calendar.router)
app.include_router(calendar.managers_router)
app.include_router(scheduling.router)
app.include_router(publication.router)
app.include_router(publication.any_user_router)
# Optional add-ons, each switched on by its own setting.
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
