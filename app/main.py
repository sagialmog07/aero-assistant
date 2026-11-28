from fastapi import FastAPI

from app.api import audit, auth, errors, users
from app.api.protection import RequestProtection

app = FastAPI(title="Aero-Assistant")
app.add_middleware(RequestProtection)
errors.install(app)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(audit.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: lets hosting and monitoring ask "is the app up?"."""
    return {"status": "ok"}
