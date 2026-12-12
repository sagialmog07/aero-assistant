# Features

Optional add-ons the app works without (D10). Each one lives in its own folder here with its own `README.md`, an off-by-default setting, and any tables and migrations it needs. Core code never imports a feature; `tests/test_architecture.py` enforces it. A feature is connected only through `install_enabled` in `__init__.py`. How to add or remove one: "Removing an optional feature" in `../../docs/architecture.md`.

| Folder | What it is |
|---|---|
| `staffing_suggestions/` | For a missing position, lists who to ask, from the rules alone. Setting `SUGGESTIONS_ENABLED`. |
