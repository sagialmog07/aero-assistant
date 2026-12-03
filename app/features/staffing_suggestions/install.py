"""How the feature connects to the app (docs/architecture.md)."""

from fastapi import FastAPI

from app.features.staffing_suggestions.api import router
from app.features.staffing_suggestions.settings import Settings


def add_requests(app: FastAPI) -> None:
    app.include_router(router)


def install(app: FastAPI) -> None:
    """Add the feature's requests only when it is turned on."""
    if Settings().suggestions_enabled:
        add_requests(app)
