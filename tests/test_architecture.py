"""The layer rules from docs/architecture.md, checked on the source code itself.

Each rule names a layer and the parts of the app it must never import. Breaking one
makes code harder to change or impossible to remove, so the test fails instead.
"""

import ast
import re
from pathlib import Path

import pytest
from fastapi import FastAPI

from app import features

APP = Path(__file__).resolve().parent.parent / "app"

# Layer (a folder or a module under app/) -> what it must not import.
FORBIDDEN: dict[str, set[str]] = {
    # Tables know nothing about rules or HTTP.
    "models": {"app.services", "app.api", "app.agents", "app.features"},
    # Rules know nothing about HTTP, so a command or a job can call them too.
    "services": {"app.api", "app.agents", "app.features"},
    # Core requests never depend on an optional feature, so it can be removed.
    "api": {"app.agents", "app.features"},
    # Agents reach the data through services, like requests do.
    "agents": {"app.features"},
    # The algorithm takes plain data, so it can be tested and compared without a database.
    "scheduler": {
        "app.models",
        "app.services",
        "app.api",
        "app.agents",
        "app.features",
        "app.db",
        "app.config",
        "app.local_time",
        "app.cli",
        "app.main",
    },
    "cli.py": {"app.api", "app.features"},
    "worker.py": {"app.api", "app.features"},
    "config.py": {"app.models", "app.services", "app.api", "app.features"},
    "db.py": {"app.models", "app.services", "app.api", "app.features"},
    "local_time.py": {"app.models", "app.services", "app.api", "app.features"},
}


def imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(), filename=str(path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.add(node.module)
            # "from app import features" imports app.features.
            found.update(f"{node.module}.{alias.name}" for alias in node.names)
    return found


def files_of(layer: str) -> list[Path]:
    target = APP / layer
    return sorted(target.rglob("*.py")) if target.is_dir() else [target]


def breaks(module: str, forbidden: set[str]) -> bool:
    return any(module == banned or module.startswith(banned + ".") for banned in forbidden)


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_does_not_import_what_it_must_not(layer: str) -> None:
    problems = [
        f"{path.relative_to(APP.parent)} imports {module}"
        for path in files_of(layer)
        for module in sorted(imported_modules(path))
        if breaks(module, FORBIDDEN[layer])
    ]

    assert problems == []


def test_every_layer_in_the_rules_exists() -> None:
    # A renamed folder would otherwise make its rule pass without checking anything.
    for layer in FORBIDDEN:
        assert files_of(layer), layer
        assert all(path.exists() for path in files_of(layer)), layer


def test_the_checker_finds_a_forbidden_import(tmp_path: Path) -> None:
    bad = tmp_path / "bad.py"
    bad.write_text("from app import features\nimport app.api.deps\n")

    found = imported_modules(bad)

    assert {"app.features", "app.api.deps"} <= found
    assert all(breaks(module, FORBIDDEN["services"]) for module in found - {"app"})


def test_each_listed_feature_installs_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    installed: list[FastAPI] = []

    class Fake:
        @staticmethod
        def install(app: FastAPI) -> None:
            installed.append(app)

    monkeypatch.setattr(features, "FEATURES", ["example"])
    monkeypatch.setattr(features, "import_module", lambda name: Fake)
    app = FastAPI()

    features.install_enabled(app)

    assert installed == [app]


def test_only_the_exact_scheduler_uses_the_solver_library() -> None:
    """OR-Tools is large, so one module owns it (D30); the app never needs `comparison`."""
    for path in APP.rglob("*.py"):
        text = path.read_text()
        assert not re.search(r"^\s*(from|import)\s+comparison\b", text, re.M), path
        if path != APP / "scheduler" / "exact.py":
            assert not re.search(r"^\s*(from|import)\s+ortools\b", text, re.M), path
