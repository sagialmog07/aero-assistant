"""Builds the app: the one place where every part is connected (docs/architecture.md)."""

from fastapi import FastAPI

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

app = FastAPI(title="Aero-Assistant")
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


if __name__ == "__main__":
    # `uv run python -m app.main > frontend/openapi.json`: the API description, from which
    # the frontend's types are generated (`npm run api-types`).
    import json

    print(json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True))
