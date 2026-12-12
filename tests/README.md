# Tests

Backend tests, run with `uv run pytest` (needs the database container: `docker compose up -d db`). They use a separate `aero_test` database, refuse to erase anything that is not local, and rebuild it from a migrated template. About ninety files, one per area, so find a test by its name or through `../docs/feature-map.md`, which lists the tests of each topic. The frontend's tests sit next to its code, and the end-to-end tests are in `../frontend/e2e/`.

## Shared pieces

| File | What it is |
|---|---|
| `conftest.py` | Fixtures: a migrated database per test (`session`), `set_now` to fix the clock, `count_queries`, `shift_car`, and switches that turn off background jobs and make password hashing cheap. |
| `factories.py` | Builders for valid test objects (`make_employee` and the like). |
| `approvals.py` | For tests that publish: ticks everyone below their contract first. |
| `scheduler_check.py` | An independent check of a scheduler result against every hard rule. It shares no code with `app/scheduler`, so it can catch a mistake in it. |
| `features/` | Tests of optional add-ons, which switch their own feature on. |

## Tests that guard the structure

| File | What it checks |
|---|---|
| `test_architecture.py` | The layer rules of `../docs/architecture.md`: who may import whom. |
| `test_docs_map.py` | The feature map and every folder `README.md` match the files that exist. |
| `test_migrations_compatible.py` | A new migration works with the previous version of the app, so a release can be rolled back. |
| `test_hacker_checklist.py`, `test_access.py`, `test_permissions.py` | What a stranger, or the wrong role, is refused (`../docs/security-checklist.md`). |
| `test_concurrent_submissions.py` | Many people sending their week at the same instant. See `../.claude/skills/concurrency-tester/`. |

## Conventions

- A test names the behavior it protects, and is written to fail first: if no wrong change would break it, it is worthless (`../.claude/skills/edge-case-hunter/`).
- Expected values are written by hand, never computed with the code under test.
- Anything an employee must not see gets a test that proves the server refuses (CLAUDE.md rule 5).
