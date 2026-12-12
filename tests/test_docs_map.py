"""The code map in `docs/` must match the code (docs/feature-map.md, folder READMEs).

A renamed or new file that the map does not know fails here, so the map cannot go stale.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# The columns of the topic table, and the folder a bare file name in each belongs to.
COLUMN_FOLDERS = ["app/models", "app/services", "app/api", "frontend/src", "tests"]

LISTED_FOLDERS = [
    "app/services",
    "app/services/limits",
    "app/services/planning",
    "app/services/messaging",
    "app/services/rostering",
    "app/services/people",
    "app/api",
    "app/api/people",
    "app/api/planning",
    "app/api/rostering",
    "app/api/messaging",
    "app/api/rostering/shifts",
    "app/models",
    "app/scheduler",
    "frontend/src/pages",
    "frontend/src/pages/manager",
    "frontend/src/pages/mine",
    "frontend/src/pages/shared",
    "frontend/src/weeks",
    "app",
    "app/agents",
    "comparison",
    "scripts",
    "frontend/src",
    "frontend/src/api",
    "frontend/src/auth",
    "frontend/src/brand",
    "frontend/src/calendar",
    "frontend/src/layout",
    "frontend/src/lib",
    "frontend/src/notifications",
    "frontend/src/reports",
    "frontend/src/swaps",
    "frontend/src/test",
]


def _ticks(text: str) -> list[str]:
    return re.findall(r"`([^`]+)`", text)


def _looks_like_path(token: str) -> bool:
    return "/" in token or bool(re.search(r"\.(py|tsx?|md|json)$", token))


def test_every_path_in_the_feature_map_exists() -> None:
    lines = (ROOT / "docs" / "feature-map.md").read_text().splitlines()
    missing: list[str] = []
    for line in lines:
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) == 6:  # the topic table: topic, then one cell per column
            for folder, cell in zip(COLUMN_FOLDERS, cells[1:], strict=True):
                for token in _ticks(cell):
                    if not _looks_like_path(token):
                        continue
                    whole = token.startswith(("app/", "tests/", "frontend/"))
                    path = ROOT / (token if whole else f"{folder}/{token}")
                    if not path.exists():
                        missing.append(token)
        else:  # the second table: complete paths in the second cell
            for token in _ticks(cells[-1]):
                if _looks_like_path(token) and not (ROOT / token).exists():
                    missing.append(token)
    assert not missing, f"paths in docs/feature-map.md that do not exist: {missing}"


def test_every_file_is_in_its_folder_readme() -> None:
    problems: list[str] = []
    for name in LISTED_FOLDERS:
        folder = ROOT / name
        readme = (folder / "README.md").read_text()
        listed = {t for t in _ticks(readme)}
        for sub in sorted(p for p in folder.iterdir() if p.is_dir() and p.name != "__pycache__"):
            if f"{sub.name}/" not in listed:
                problems.append(f"{name}/{sub.name}/ is not in {name}/README.md")
        for file in sorted(folder.iterdir()):
            if not file.is_file() or file.suffix not in {".py", ".ts", ".tsx"}:
                continue
            if file.name == "__init__.py" or ".test." in file.name:
                continue
            if file.name not in listed:
                problems.append(f"{name}/{file.name} is not in {name}/README.md")
        if "no description yet" in readme:
            problems.append(f"{name}/README.md has a file without a description")
    assert not problems, "\n".join(problems)
