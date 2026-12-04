"""Optional features: add-ons the app works without (see docs/architecture.md).

Each one lives in its own folder here, `app/features/<name>/`, with:
- `README.md`: what it does, how to turn it on, how to remove it;
- `install.py` with `install(app)`, which adds its requests only when its setting is on,
  and `add_requests(app)`, which always does;
- its own tables and migrations, if any.

Core code (`app/models`, `app/services`, `app/api`) never imports a feature, which
`tests/test_architecture.py` checks. So deleting a feature's folder and its line in
`FEATURES` removes it; a migration then drops its tables.
"""

from collections.abc import Callable
from importlib import import_module

from fastapi import FastAPI

# The installed optional features, by folder name.
FEATURES: list[str] = ["staffing_suggestions"]


def install_enabled(app: FastAPI) -> None:
    """Let each feature add itself. A feature whose setting is off adds nothing."""
    for name in FEATURES:
        install: Callable[[FastAPI], None] = import_module(f"app.features.{name}.install").install
        install(app)


def add_all(app: FastAPI) -> None:
    """Every feature's requests, whatever the settings: for describing the whole API."""
    for name in FEATURES:
        add: Callable[[FastAPI], None] = import_module(f"app.features.{name}.install").add_requests
        add(app)
