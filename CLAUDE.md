# CLAUDE.md

Guidance for coding agents working in this repository. Read this file first, then `docs/architecture.md` (where code goes), `docs/spec.md` and `docs/decisions.md`. To find the files of a topic use `docs/feature-map.md`; each big folder has a `README.md` listing its files.

## Project

**Aero-Assistant**: a crew scheduling (shift rostering) system for a UAV operations department. A coordinator (Hebrew: "רכזת התפעול") enters client shift demands; employees submit weekly availability constraints and day preferences; the system generates a weekly roster that respects hard constraints and tries to honor preferences. Employees see the roster only after the coordinator publishes it.

Two modes: **manager** (coordinator, sees everything, edits everything, approves new users) and **employee** (sees only their own data and the published roster).

The UI is Hebrew, right-to-left. Code, identifiers, comments and commit messages are in English. User-facing strings are Hebrew.

## Stack (see `docs/decisions.md` for the reasoning)

- Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic v2
- Database: PostgreSQL in the cloud (Neon); a local Postgres via Docker Compose for development and tests
- Scheduling: OR-Tools CP-SAT, solved in stages (D30); our own greedy with a priority queue is its starting point and fallback
- Frontend: React + TypeScript + Mantine in `frontend/`, Hebrew RTL, shipped as a PWA
- Tests: pytest (backend); Vitest and Testing Library (frontend)

## Commands

Python runs through `uv` (it manages the virtual environment and the lock file). Commands marked "not yet" belong to a later slice; whoever sets up a tool adds it here in the same PR.

```
uv sync                                    # install dependencies from uv.lock
cp .env.example .env                       # local config (first time only)
docker compose up -d db                    # local Postgres
uv run pytest                              # backend tests (needs the db container running)
uv run pytest -n 4                         # the same in four processes, as CI runs them
uv run ruff check . && uv run ruff format --check .
uv run mypy app tests comparison
uv run python -m comparison.run            # exact solver against greedy: the table in README (D24)
uv export --locked --all-groups --no-emit-project -o /tmp/requirements.txt && uvx pip-audit@2.10.1 --require-hashes --disable-pip -r /tmp/requirements.txt   # known vulnerabilities
uv run uvicorn app.main:app --reload       # run the API (http://localhost:8000/health)
uv run alembic upgrade head                # apply migrations to DATABASE_URL
uv run python -m app.cli create-manager    # create the first general manager
uv run python -m app.cli reset-manager-password   # every manager locked out: temporary password
uv run python -m app.cli unblock           # every manager locked out: unblock one
uv run python -m app.cli demo-data         # made-up demonstration data, empty database only (D21)
uv run alembic revision --autogenerate -m "message"   # new migration; review it by hand
uv run python -m app.main > frontend/openapi.json      # after changing a request: then npm run api-types
docker build -t aero-assistant .           # the production image (web app and API, D11)
uv run python -m app.release              # the release step: migrations, the app's database role (docs/runbook.md)
uv run python scripts/smoke.py <url>       # read-only check of a deployed site, after each release
uv run python scripts/backup.py            # encrypted database backup and restore (docs/runbook.md)
```

Frontend, in `frontend/` (Node 22.12 or later; `npm ci` installs from `package-lock.json`):

```
npm ci                                     # install dependencies
npm run dev                                # the app at http://localhost:5173 (needs the API running)
npm run lint && npm run typecheck && npm test && npm run build
npm run api-types                          # regenerate src/api/schema.d.ts from openapi.json
npm audit --audit-level=high               # known vulnerabilities
```

## Working rules

1. **Small vertical slices.** One feature per branch, one small PR. Plan first, implement second. Do not build "the whole app" in one go.
2. **Tests with every feature.** The scheduling logic needs tests for edge cases: shifts crossing midnight, an employee who did not submit, no valid roster exists, a tie between two employees with the same preference. Use the `edge-case-hunter` skill (`.claude/skills/edge-case-hunter/`) to find and test them; to run the `Edge case hunt` workflow, which posts its findings as a comment, add the `edge-cases` label to a PR, normally the one that finishes a backlog slice. For races (many people sending or editing at once) use the `concurrency-tester` skill (`.claude/skills/concurrency-tester/`); its template test is `tests/test_concurrent_submissions.py`.
3. **No secrets in code or in git.** Config comes from environment variables. `.env` is git-ignored. Never print or log secrets.
4. **Never touch a production database.** Development and tests use the local Docker database or a dedicated dev database.
5. **Authorization is enforced on the server.** Every endpoint checks the caller's role and ownership. An employee must never be able to read another employee's constraints or an unpublished roster. Add a test for each such rule.
6. **Data integrity lives in the database too.** Use constraints (unique, foreign keys, exclusion constraint on overlapping assignments), not only application code.
7. **Concurrency.** Editable records carry a `version` column (optimistic locking); a stale write returns 409. Running the scheduler takes an advisory lock so two runs cannot overlap.
8. **Reproducible randomness.** Tie-breaking in the scheduler is random but seeded, and the seed is stored with the run.
9. **Migrations only through Alembic.** Never edit the schema by hand.
10. **Keep the spec honest.** If a change alters behavior described in `docs/spec.md`, update the spec in the same PR. Unresolved questions live in section 4 of the spec.
11. **Limit every input.** Text fields have a maximum length, lists are paginated, and errors use the shared format with a stable code (D9). Never put constraint reasons or secrets in logs or notifications.
12. **Log sensitive actions.** Approvals, permission changes, resets, blocks, deactivations and similar actions write a row to the security audit log in the same transaction.
13. **Optional features stay removable.** An add-on the app can work without lives in `app/features/<name>/` with its own README, off-by-default setting, tables and migrations (see `docs/architecture.md`). Core code never imports it; `tests/test_architecture.py` enforces this and the other layer rules.
14. **Keep the code map honest.** A new file in `app/services`, `app/api`, `app/models`, `app/scheduler`, `frontend/src/pages` or `frontend/src/weeks` gets a line in that folder's `README.md`, and a new topic a row in `docs/feature-map.md`. `tests/test_docs_map.py` fails otherwise.
15. **Explain non-obvious code.** The owner must be able to explain every design choice in an interview, especially the scheduler, locking and authorization. Prefer clear code over clever code.
16. **Agents get no shortcuts (D22).** An MCP tool (`app/agents/tools.py`) reaches data only through `as_person` and a service, so it has exactly the person's permissions. Add a test for what it refuses. Publishing, deleting and permission changes never happen without the person's approval in the app.
17. **Keep the Notion roadmap current.** The Roadmap database of the Notion project "Aero-Assistant" is the plan and the timeline. Whenever work starts, a PR opens, merges, or a new task appears, update its row in the same session: Status (Next, In progress, In review, Done), PR number, Area and the "When" dates. Add every new planned task with a date so it shows on the Timeline, and refresh the status paragraph on the project's top page. Never put customer names or real staff data in Notion. Say in the closing message what was updated.
18. **Keep it simple (ponytail).** On every coding task, follow the `ponytail` skill at its default `full` level (`.claude/skills/ponytail/`, MIT, from DietrichGebert/ponytail): the smallest change that fully solves the task, no abstractions or options nobody asked for, and reuse what the codebase already has. The rules in this file are requirements, not bloat: ponytail never removes tests, authorization checks, database constraints, `version` columns, audit-log rows, input limits or code-map lines.

## Domain glossary

- **מפעיל (operator) / טכנאי (technician):** the two job roles.
- **הסמכה (certification):** certifications per tool (2C, 3B and any a manager adds), separate for operator and technician, with no hierarchy between them, plus two separate flags: **מנהל משמרת** (shift manager, operators) and **מוביל טכני** (technical lead, technicians).
- **סוג משמרת (shift type):** a named template (for example "netz") with a tool and crew counts that fills in a new shift.
- **מנהל (general manager)** is not **מנהל משמרת (shift manager)**. A general manager is a permission (`permission_role`) to manage the system; a shift manager is a field role of an operator (`is_shift_manager`) with no management permissions. One person may be both. In these docs and the code, "manager" alone means general manager.
- **חשבון (user account):** login details. People sign up themselves; it is pending until a general manager approves it, which creates the employee.
- **מושבת (deactivated):** an employee who left. They cannot log in and are not scheduled, but stay in past rosters. Different from blocked, which stops app access only.
- **הצעות לאיוש (staffing suggestions):** an optional add-on (D10). For a missing slot it lists who to ask, from the rules alone. No AI: that part was dropped on 2026-12-05.
- **רכב (vehicle):** has a name, plate number and required license. Workers report kilometers; a reading is official only after a manager approves it.
- **אילוץ (constraint):** a time window in which an employee cannot be scheduled. Has a reason and free-text detail.
- **היעדרות (absence):** a future personal absence such as a vacation. Requires a manager's approval; only approved ones block scheduling. Separate from the weekly constraints.
- **אירוע (calendar event):** a manager's general announcement in the calendar. Information only.
- **העדפה (preference):** a preferred day, with optional free text. Soft.
- **סוג חוזה (contract type):** how many shifts per week the employee is expected to work.
- **ימים פתוחים (open days):** days in the week with no constraint at all, split into weekdays (Sun to Thu) and weekend (Fri, Sat).
- **חסר (missing):** a roster slot nobody can fill; shown in red.
- **שלח פרסום (publish):** the action that makes the roster visible to employees.

## Hard and soft rules for the scheduler

- Hard: no assignment during a constraint or an approved absence; the person fits the slot's role and certification; shift manager and technical lead slots are filled only by people flagged for them; every shift has exactly one of each; no overlapping shifts for one person. The only exception: a manager may approve one shared lead for the two shifts of a two-tool mission.
- Warnings that do not block assignment (see `docs/spec.md`): drivers, too few leads, short breaks between shifts, one vehicle on two overlapping shifts.
- A manager's manual assignment is also blocked for role, certification, lead flag and overlap; a constraint or approved absence only warns and can be confirmed.
- Order of a run (D30): the most positions filled, then the most shifts with their essentials (shift manager, technical lead, a driver for each vehicle), then as many essentials as possible elsewhere, all three proven. Only then: everyone evenly close to the number of shifts they asked for, weekly priorities, contracts, preferred days, extra drivers, and a draw with a stored seed.
- When a slot cannot be filled, leave it empty and mark it missing. Never violate a hard rule to fill a slot.
- An automatic run keeps existing assignments, never exceeds a person's requested number and never leaves less than 12 hours of rest. It stops after `SCHEDULER_TIME_LIMIT_SECONDS` (default 60; a normal computer needs a few seconds).
