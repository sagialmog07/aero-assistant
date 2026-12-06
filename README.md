# Aero-Assistant

A crew scheduling system for UAV operations: employees submit weekly constraints and preferences, the coordinator enters client demands, and the system builds a weekly roster that respects hard constraints (availability, certifications, mandatory roles) and tries to honor preferences.

**Status:** the app works locally and is ready to go online as a demonstration with made-up data, on a free staging service (D21). A user can connect a personal agent over MCP that reads their shifts (D22). Progress is tracked in [`docs/backlog.md`](docs/backlog.md).

## Docs

- [`docs/spec.md`](docs/spec.md): product spec (Hebrew)
- [`docs/architecture.md`](docs/architecture.md): where code goes, and how to add or remove a feature
- [`docs/decisions.md`](docs/decisions.md): technical decisions
- [`docs/backlog.md`](docs/backlog.md): the project split into slices
- [`docs/runbook.md`](docs/runbook.md): deploying, releasing, rolling back, restoring
- [`CLAUDE.md`](CLAUDE.md): working rules for coding agents

## GitHub settings

CI and Dependabot are configured by files in `.github/`. These settings live on GitHub, so the repository's owner sets them once. All of them are free for a public repository.

**Settings → Advanced Security** (named "Code security" on some accounts), turn on:

1. Dependency graph, Dependabot alerts and Dependabot security updates.
2. CodeQL analysis: **Set up → Default**.
3. Secret Protection (secret scanning), including **Push protection**, which refuses a push that contains a secret.

**Settings → Branches → Add branch protection rule**, for the branch `main`:

1. **Require a pull request before merging**, with "Require approvals" **unticked** (you cannot approve your own pull request).
2. **Require status checks to pass before merging**, and choose `lint-and-test`, `frontend` and `audit`. A check appears in the list only after it has run once.
3. **Do not allow bypassing the above settings**, so the rules apply to the owner too.
4. Leave force pushes and deletions not allowed (the default).

The edge case hunt is not a required check: it runs only when its label is added.

## When every manager is locked out

Run these on the server. Both work on general managers' accounts only, and are written to the audit log.

```
uv run python -m app.cli reset-manager-password   # temporary password; also ends the 15-minute lock
uv run python -m app.cli unblock                  # for a blocked manager
```

A blocked manager who also forgot the password needs both.

## Planned stack

Python, FastAPI, SQLAlchemy, PostgreSQL (Neon), OR-Tools CP-SAT; React, TypeScript and Mantine, as a PWA.

## Run locally

Needs Python 3.12, [uv](https://docs.astral.sh/uv/) and Docker.

```
uv sync
cp .env.example .env
docker compose up -d db
uv run alembic upgrade head
uv run python -m app.cli create-manager   # once, to create the first manager
uv run uvicorn app.main:app --reload   # then open http://localhost:8000/health
```

The screens need [Node.js](https://nodejs.org/) 22.12 or later. In a second terminal:

```
cd frontend
npm ci
npm run dev    # then open http://localhost:5173 and log in as the manager
```

The app forwards `/api` to the backend on port 8000, so both must run. `APP_ORIGIN` in `.env` must be `http://localhost:5173` (as in `.env.example`), or saving anything is refused as a request from another site.

Tests need the database container running; they use a separate `aero_test` database and erase it on every run.

Checks: `uv run pytest`, `uv run ruff check . && uv run ruff format --check .`, `uv run mypy app tests`, and in `frontend/`: `npm run lint && npm run typecheck && npm test && npm run build`. CI also checks the dependencies for known vulnerabilities (the command is in `CLAUDE.md`).
