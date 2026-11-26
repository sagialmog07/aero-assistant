from fastapi import FastAPI

app = FastAPI(title="Aero-Assistant")


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check: lets hosting and monitoring ask "is the app up?"."""
    return {"status": "ok"}
