from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm.exc import StaleDataError

from app.api import auth, users

app = FastAPI(title="Aero-Assistant")
app.include_router(auth.router)
app.include_router(users.router)


@app.exception_handler(StaleDataError)
def stale_write(request: Request, error: StaleDataError) -> JSONResponse:
    """Someone else saved the record first (optimistic locking)."""
    return JSONResponse({"detail": "stale_data"}, status.HTTP_409_CONFLICT)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: lets hosting and monitoring ask "is the app up?"."""
    return {"status": "ok"}
