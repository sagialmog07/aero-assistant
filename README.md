# Aero-Assistant

A crew scheduling system for UAV operations: employees submit weekly constraints and preferences, the coordinator enters client demands, and the system builds a weekly roster that respects hard constraints (availability, certifications, mandatory roles) and tries to honor preferences.

**Status:** early implementation. The backend scaffold (FastAPI, tooling, local database, CI) is in place; features follow the slices in [`docs/backlog.md`](docs/backlog.md).

## Docs

- [`docs/spec.md`](docs/spec.md): product spec (Hebrew)
- [`docs/architecture.md`](docs/architecture.md): where code goes, and how to add or remove a feature
- [`docs/decisions.md`](docs/decisions.md): technical decisions
- [`docs/backlog.md`](docs/backlog.md): the project split into slices
- [`CLAUDE.md`](CLAUDE.md): working rules for coding agents

## When every manager is locked out

Run these on the server. Both work on general managers' accounts only, and are written to the audit log.

```
uv run python -m app.cli reset-manager-password   # temporary password; also ends the 15-minute lock
uv run python -m app.cli unblock                  # for a blocked manager
```

A blocked manager who also forgot the password needs both.

## Planned stack

Python, FastAPI, SQLAlchemy, PostgreSQL (Neon), OR-Tools CP-SAT, React, PWA.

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

Tests need the database container running; they use a separate `aero_test` database and erase it on every run.

Checks: `uv run pytest`, `uv run ruff check . && uv run ruff format --check .`, `uv run mypy app tests`.
