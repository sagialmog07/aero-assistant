# Architecture

How the code is organised, where new code goes, and how to add or remove a feature. For people and coding agents alike. Behavior lives in `spec.md`, the reasons for choices in `decisions.md`, the order of work in `backlog.md`.

## Layers

```
app/
  main.py        builds the app: the only place that connects every part
  serve.py       production entry point: the API under /api, the built frontend elsewhere
  config.py      settings from environment variables
  db.py          database engine, sessions, naming rules for constraints
  local_time.py  "now" and weeks in Israel time (tests replace "now")
  cli.py         commands run by a person on the server
  worker.py      runs the job queue inside the web process (D12)
  release.py     the release step: migrations and the app's database role
  models/        tables, and the rules the database itself enforces
  services/      business rules and permission checks, grouped by topic into folders as they are moved (`limits/`, `messaging/`, `people/`, `planning/` and `rostering/` so far)
  api/           HTTP: requests, responses, error codes, cookies
  agents/        MCP and OAuth, for a user's own agent (D22)
  features/      optional add-ons the app works without
comparison/      the app's solver compared with the greedy it replaced (D24, D30)
migrations/      Alembic: the only way the schema changes
tests/           one file per area; test_architecture.py checks the layer rules
```

Each layer may use the layers above it in this table, never the ones below:

| Layer | Knows about | Never imports | Job |
|---|---|---|---|
| `models` | `db` | services, api, agents, features | Columns, foreign keys, CHECK and exclusion constraints, `version` for optimistic locking |
| `services` | models, `local_time` | api, agents, features | Rules and permission checks. Functions take the acting `Employee`, **flush but do not commit**, and raise plain exceptions |
| `api` | services, models | agents, features | Turns HTTP into service calls: checks login (`deps.py`), maps exceptions to error codes (`ApiError`), **commits** |
| `agents` | services, models, `api.client_address` | features | Speaks MCP and OAuth through the `mcp` library; every rule stays in `services`. Served at the root of the site by `serve.py` only |
| `scheduler` | nothing in `app` | everything else in `app` | The scheduling algorithm on plain data (dataclasses in, dataclasses out). Pure, so it is tested without a database and both solvers share its input |
| `features/<name>` | everything above | another feature | An optional add-on, connected only through `features.install_enabled` |

`tests/test_architecture.py` fails if an import breaks these rules.

**Why services don't commit:** one request may call several services, and they must succeed or fail together. The caller (a request, a command, later a background job) commits once at the end.

## One request, start to finish

`POST /users/{id}/block`, a manager blocking a user:

1. `api/protection.py` (middleware): refuses requests from another site, non-JSON bodies, and bodies that are too large.
2. `api/deps.py` → `manager_login`: finds the session from the cookie, refuses a blocked or deactivated user and a temporary password, and checks for a general manager.
3. `api/people/users.py` → `block_user`: loads the account (404 if missing) and calls the service.
4. `services/people/accounts.py` → `block`: checks the permission again, locks the accounts in a fixed order, sets the block, ends the user's sessions, and writes an audit entry (`services/audit.py`).
5. Back in `block_user`: maps the service's exceptions to error codes, **commits**, and returns the response.
6. `api/errors.py`: shapes every error as `{"code": ...}`.

## Frontend (`frontend/`)

| Folder | What lives there |
|---|---|
| `src/api` | `client.ts` (the typed client and `unwrap`), `messages.ts` (Hebrew text for each error code), `schema.d.ts` (generated, never edited by hand) |
| `src/auth` | Login, sign-up, password change, "who am I" (`session.ts`) and logout |
| `src/layout` | The frame after login: header, side menu (`menu.ts`), shared pieces such as `ErrorNote` |
| `src/pages` | One file per screen |
| `src/test` | Test setup and helpers: `openApp` renders the whole app at a path; `fakeServer` answers requests |

Rules:

- Screens call the server only through `api` and `unwrap`, never `fetch` directly, so every request is typed and every error becomes an `ApiProblem` with its code.
- Errors are shown with `ErrorNote` / `messageFor`: the Hebrew text comes from the code, never from the server.
- Server data lives in TanStack Query; logging out or in clears it, so one user never sees another's data.
- The session cookie is `httpOnly`: the page cannot read it, and nothing secret is stored in the browser.

## Conventions

- **Names:** English in code, Hebrew in user-facing text. Error codes are short `snake_case` (`not_a_manager`); the frontend turns them into Hebrew.
- **Every module starts with a docstring** saying what it is for. Comments explain *why*, not *what*.
- **Permission checks run twice:** in `api/deps.py` (who may call) and in the service (so commands and jobs are checked too).
- **Time:** always `local_time.now()`, never `datetime.now()`, so tests can fix the clock. Times read from the database arrive in UTC (`app/db.py`), so subtracting them gives real durations across a clock change; convert to Israel time only to name a day or show a time.
- **Database rules first:** if the database can enforce a rule (unique, CHECK, exclusion), it does. The code checks too, so it can give a clear error.
- **Sensitive actions** write to the audit log in the same transaction (`services/audit.py`).
- **Text and lists** have limits: maximum lengths, pagination. A list that keeps growing takes `limit` and a cursor (`Limit` and `AfterId` in `api/inputs.py`). These come back whole, because something else bounds them: a week's shifts, view, status and warnings; a calendar range (62 days); shift types; a user's devices (100); agent actions waiting for approval (20). What one worker can create is capped (constraints per week, waiting absence requests). `tests/test_access.py` fails on a request field without a maximum.
- **Stale writes:** a change to a record the user was editing sends the `version` the screen showed, and answers 409 `stale_data` if it moved on (`null` means "there was no record"). No version is sent for actions where nothing typed can be overwritten and the state is checked when saving: sending a week; approving or rejecting a sign-up; blocking, unblocking, deactivating, reactivating and resetting a password; putting people on positions and removing them (removal names who the screen showed); linking and unlinking missions.
- **Access:** every request is listed in one group in `tests/test_access.py`, so a new one cannot skip the decision about who may use it.

## Adding a core feature

1. **Table:** add a model in `app/models/<area>.py`, export it in `app/models/__init__.py`, run `uv run alembic revision --autogenerate -m "..."`, and **review the migration by hand**. Autogenerate misses CHECK constraints and exclusion-constraint changes.
2. **Rules:** add functions in `app/services/<area>.py`, taking `session` and the acting employee first. Check permissions with `services/people/permissions.py`.
3. **Requests:** add a router in `app/api/<area>.py`, depending on `ReadyLogin` or `ManagerLogin`. Include it in `app/main.py`. Manager requests use the `managers` tag, and `tests/test_users_api.py` then requires a permission test for them.
4. **Tests:** one test file per area, including permission and database-rule tests.
5. **Docs** in the same PR: `spec.md` for behavior, `backlog.md` ticks, and `CLAUDE.md` for new commands or terms.

## Adding an optional feature

An optional feature is one the department may switch off or delete, for example staffing suggestions (D10).

1. Create `app/features/<name>/` with:
   - `README.md`: what it does, its setting, its cost and privacy notes, and how to remove it;
   - `settings.py`: its own settings, off by default (`<NAME>_ENABLED=false`);
   - `install.py` with `install(app: FastAPI) -> None`, which includes the feature's router **only when enabled**, and `add_requests(app)`, which always includes it (used to describe the whole API for the frontend's types);
   - its models, services and API inside the folder, following the same layer rules.
2. Add `<name>` to `FEATURES` in `app/features/__init__.py`.
3. Tables: name them with the feature's prefix and create them in the feature's own migrations. Import its models in `migrations/env.py` so Alembic sees them.
4. Extra Python packages go in an optional extra in `pyproject.toml` (`uv sync --extra <name>`), so the core app never needs them.
5. Tests live in `tests/features/<name>/` and never call external services. Use fake implementations behind interfaces.

## Removing an optional feature

1. Delete `app/features/<name>/` and `tests/features/<name>/`.
2. Remove `<name>` from `FEATURES` and its import from `migrations/env.py`.
3. Add a migration that drops its tables.
4. Remove its optional extra from `pyproject.toml`, then run `uv lock`.
5. Run the tests. `test_architecture.py` has already guaranteed that nothing else imported it.
