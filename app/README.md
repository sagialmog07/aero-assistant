# app

The backend: a FastAPI application. Read `../docs/architecture.md` for the layer rules and `../docs/learning-guide.md` for a path through the code. The rules between the folders below are checked by `tests/test_architecture.py`.

Request path: `api` (HTTP) calls `services` (rules and permissions), which read and write `models` (tables). `scheduler` is the algorithm on plain data and imports nothing from the rest of `app`.

| File or folder | What it is |
|---|---|
| `agents/` | MCP and OAuth for a user's own agent (D22). See its `README.md`. |
| `api/` | HTTP: requests, responses, error codes, cookies, in folders by topic. See its `README.md`. |
| `features/` | Optional add-ons the app works without. See its `README.md`. |
| `models/` | The tables, and the rules the database enforces itself. See its `README.md`. |
| `scheduler/` | The scheduling algorithm. See its `README.md`. |
| `services/` | Business rules and permission checks, in folders by topic. See its `README.md`. |
| `cli.py` | Commands a person runs on the server: create a manager, reset a password, unblock, load demonstration data. |
| `config.py` | Settings read from environment variables; no secret has a default. |
| `db.py` | The database engine and sessions, and the naming rules for constraints. |
| `demo.py` | Made-up people, tools, vehicles, sites and two weeks of shifts, for a demonstration (D21). |
| `local_time.py` | "Now" and weeks in Israel time. Tests replace "now" here. |
| `main.py` | Builds the app. The one place where every part is connected. |
| `release.py` | The release step: migrations, then the app's database role (`../docs/runbook.md`). |
| `serve.py` | The production entry point: the API under `/api`, the built frontend and the MCP server at one address (D11). |
| `worker.py` | Runs the job queue inside the web process (D12). |
