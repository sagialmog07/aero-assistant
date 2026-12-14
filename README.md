# Aero-Assistant

A crew scheduling system for UAV operations: employees submit weekly constraints and preferences, the coordinator enters client demands, and the system builds a weekly roster that respects hard constraints (availability, certifications, mandatory roles) and tries to honor preferences.

**Status:** the app works locally and is online as a demonstration with made-up data, on a free staging service (D21). A user can connect a personal agent over MCP that acts with their permissions; publishing, deleting and permission changes wait for approval in the app (D22). Progress is tracked in [`docs/backlog.md`](docs/backlog.md).

## Where things are

| Folder | What is in it |
|---|---|
| [`app/`](app/README.md) | The backend: models, services, API, scheduler, agents |
| [`frontend/`](frontend/README.md) | The Hebrew right-to-left web app |
| [`tests/`](tests/README.md) | Backend tests |
| [`docs/`](docs/README.md) | Spec, decisions, backlog, architecture, runbook |
| [`comparison/`](comparison/README.md) | The exact solver against the greedy it replaced |
| [`scripts/`](scripts/README.md) | Smoke test, backups, end-to-end seed |
| `migrations/` | Alembic: the only way the schema changes |
| `.claude/skills/` | Skills for coding agents: the edge-case hunter and the concurrency tester |

New to the code? Read [`docs/learning-guide.md`](docs/learning-guide.md) first.

## The scheduler against CP-SAT

The app solves each week exactly with [OR-Tools CP-SAT](https://developers.google.com/optimization/cp/cp_solver) ([`app/scheduler/exact.py`](app/scheduler/exact.py), D30): the most positions filled, then the most shifts with a shift manager, technical lead and drivers, then shifts shared evenly near what people asked for. It replaced our own greedy algorithm with a repair step, and the same input is solved by both to show what that bought. One piece of code measures both ([`comparison/measures.py`](comparison/measures.py)), and tests check that neither breaks a hard rule.

Averages per week over 50 made-up weeks of each size; limit 10 s a week; CP-SAT 9.15.6755 with 1 worker; Darwin arm64.

**Ordinary week**: 14 people, 32 positions, 4 weekly priorities.

| Solver | Missing positions | Missing drivers | Priorities met | Shifts short of contracts | Preferred days | Run time, mean (longest) | Cut off by the limit |
|---|---|---|---|---|---|---|---|
| Greedy alone | 5.62 | 1.50 | 2.94 | 16.12 | 4.06 | 0.6 ms (0.9 ms) | 0 of 50 |
| Greedy and repair | 5.48 | 1.50 | 2.92 | 15.98 | 4.10 | 0.8 ms (1.1 ms) | 0 of 50 |
| CP-SAT (the app) | 5.40 | 1.04 | 3.10 | 15.82 | 4.80 | 51.2 ms (96.7 ms) | 0 of 50 |

**Short of people**: 12 people, 48 positions, 4 weekly priorities.

| Solver | Missing positions | Missing drivers | Priorities met | Shifts short of contracts | Preferred days | Run time, mean (longest) | Cut off by the limit |
|---|---|---|---|---|---|---|---|
| Greedy alone | 20.08 | 4.32 | 2.02 | 8.78 | 3.70 | 0.7 ms (1.0 ms) | 0 of 50 |
| Greedy and repair | 19.94 | 4.32 | 2.00 | 8.64 | 3.70 | 0.9 ms (1.2 ms) | 0 of 50 |
| CP-SAT (the app) | 19.66 | 2.70 | 2.50 | 8.40 | 4.38 | 51.4 ms (80.9 ms) | 0 of 50 |

**Large department**: 45 people, 140 positions, 10 weekly priorities.

| Solver | Missing positions | Missing drivers | Priorities met | Shifts short of contracts | Preferred days | Run time, mean (longest) | Cut off by the limit |
|---|---|---|---|---|---|---|---|
| Greedy alone | 17.04 | 3.70 | 6.18 | 17.34 | 20.46 | 6.6 ms (8.2 ms) | 0 of 50 |
| Greedy and repair | 15.54 | 3.70 | 5.92 | 16.54 | 20.56 | 9.0 ms (10.4 ms) | 0 of 50 |
| CP-SAT (the app) | 14.84 | 0.98 | 7.40 | 15.06 | 28.06 | 1.7 s (2.8 s) | 0 of 50 |

Fewer is better for missing positions, missing drivers and shifts short of contracts; more is better for priorities met and preferred days.

What it shows:

- **Positions, the main goal:** the app now leaves the fewest empty positions any legal roster could. The greedy left 0.08 to 0.70 more per week on average, and the gap is not spread evenly: in some weeks it lost two or three positions.
- **Drivers and wishes too:** the exact solver leaves far fewer vehicles without a driver, and meets more preferred days.
- **The price is time and a large dependency:** the greedy takes milliseconds; the exact solver takes a few seconds on a large week.
- **Repeatable:** one worker and work limits instead of clock limits give the same roster for the same seed.

The weeks are made up ([`comparison/weeks.py`](comparison/weeks.py)), so the numbers compare the two solvers and say nothing about a real department. Run it with `uv run python -m comparison.run`.

## Docs

- [`docs/README.md`](docs/README.md): what every document is
- [`docs/spec.md`](docs/spec.md): product spec (Hebrew)
- [`docs/learning-guide.md`](docs/learning-guide.md): where to start reading the code, and one feature followed through every layer
- [`docs/feature-map.md`](docs/feature-map.md): the files of each topic, in reading order
- [`docs/architecture.md`](docs/architecture.md): where code goes, and how to add or remove a feature
- [`docs/decisions.md`](docs/decisions.md): technical decisions
- [`docs/backlog.md`](docs/backlog.md): the project split into slices
- [`docs/runbook.md`](docs/runbook.md): deploying, releasing, rolling back, restoring
- [`docs/security-checklist.md`](docs/security-checklist.md): what a stranger tries first, and the test that stops each attempt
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

## Deploy

One Docker image serves the web app and the API at one address (D11), on Render, with a Neon database in the same region.

- **First time:** create the Neon database and branches, then in Render choose **New > Blueprint** for this repository (`render.yaml`) and type the secrets into Render. The steps are in [`docs/runbook.md`](docs/runbook.md), "First deployment".
- **After that:** merging to `main` deploys staging by itself once CI passes, and runs the migrations. Then check it:

  ```
  uv run python scripts/smoke.py https://<staging address>
  ```

- Rolling back, restoring, changing secrets and a locked-out manager are in the runbook too. There is no production service yet (D21).

## Stack

Python, FastAPI, SQLAlchemy, PostgreSQL (Neon), OR-Tools CP-SAT (the scheduler); React, TypeScript and Mantine, as a PWA.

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

Checks: `uv run pytest`, `uv run ruff check . && uv run ruff format --check .`, `uv run mypy app tests comparison`, and in `frontend/`: `npm run lint && npm run typecheck && npm test && npm run build`. CI also checks the dependencies for known vulnerabilities (the command is in `CLAUDE.md`).
