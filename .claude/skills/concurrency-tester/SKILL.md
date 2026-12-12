---
name: concurrency-tester
description: Use when testing or hardening what happens when several people use the app at the same moment, for example many employees sending their weekly constraints together, two managers editing one shift, or a run of the scheduler during a publish. Finds lost updates, duplicate rows, 500 errors and deadlocks.
---

# Concurrency Tester

Make several users act at the same instant, then prove the database ends in a correct state and nobody got a crash.

Three rules sit above everything else:
1. **A race test that cannot fail is worthless.** Real requests rarely overlap by chance in a test. Widen the window on purpose (step 3), and break the guard once to watch the test go red (step 5).
2. **A refusal is a correct answer, a crash is not.** 409 (stale version), 403 (deadline passed), 423/lock timeout and "created meanwhile" are fine. A 500, a raised exception or a hung request is the bug.
3. **Local database only** (CLAUDE.md rule 4). Never point this at staging or production data.

## How this app protects itself (what you are testing)

| Mechanism | Where | What a race should produce |
|---|---|---|
| Unique constraints, e.g. one `WeeklySubmission` per (employee, week) | `app/models/` | The loser gets a clean answer (`_created_meanwhile` in `app/api/planning/availability.py`), never a 500, never two rows |
| Optimistic locking: a `version` column (`version_id_col`) | editable records | A stale write returns 409 with a stable code |
| Row locks taken in id order, with a lock timeout | shift changes, assignments | One waits or times out cleanly; no deadlock |
| Advisory lock around a scheduler run | `app/services/planning/scheduling.py` | A second run is refused, not interleaved |
| Exclusion constraint on overlapping assignments | database | The second overlapping assignment fails with a clean error |

## Workflow

### 1. Pick the race
Name the shared state and two or more actors who write it. Write one line: *"This fails if ___."* Scenarios worth covering here:
- Many employees send their week at the same moment (`POST /me/weeks/{week}/submit`), each with their own constraints
- One person sends from two devices at once
- A manager changes the deadline, or a worker's desired shifts, while workers send
- Two managers assign the same person to overlapping shifts, or edit one shift (stale `version`)
- A scheduler run while someone edits a shift, then a publish during a run
- Two people volunteer for one swap request; two approvals of the same sign-up
- Two kilometer readings or approvals on one vehicle

### 2. Build it on the template
Copy the structure of `tests/test_concurrent_submissions.py`:
- one logged-in `TestClient` per person (log in one by one first, so the race is only on the thing under test; each client has its own connection, like a phone)
- `fire_together(actions)`: a `ThreadPoolExecutor` plus a `Barrier`, so all actions start at the same instant
- actions built with `functools.partial` or a small helper, not default-argument lambdas (mypy cannot infer them)

### 3. Widen the race window
A check-then-insert has a gap of microseconds. Make it long: monkeypatch the lookup (for example `submissions.find_submission`) to sleep 0.3 s after it reads, as the `wide_race_window` fixture does. Now every run collides, so a missing guard fails every time instead of once in a thousand.

### 4. Assert the end state and the answers
- Status codes: none is 5xx; at least one request succeeded; every refusal has a stable error code
- Database: exactly one row per unique key, no entry lost, no entry of one person on another (count with a separate session)
- Invariants of the domain: no overlapping assignments, no person above their requested shifts, versions only went up

Use literal expected values. Do not compute the expectation with the code under test.

### 5. Prove it can fail
Temporarily remove the guard (the `except IntegrityError` handler, the unique constraint in a scratch migration, the `version` check, the lock), run the test, and confirm it goes red for the right reason. Restore the guard with `git checkout` and confirm green. Report which guard each test protects.

### 6. Stress, then report
- Run the file 20 times in a loop (`for i in $(seq 20); do uv run pytest tests/test_concurrent_*.py -q || break; done`). A test that fails once in twenty is a real race or a flaky test; find out which
- Raise the number of people (8, 30). Note the point where connections or lock timeouts run out; that is a capacity finding, not necessarily a bug
- Run the whole suite and `uv run ruff check . && uv run ruff format --check . && uv run mypy app tests comparison`
- Report: races covered, bugs found (input, expected vs actual), the guard each test breaks on, and what is not covered

## Pitfalls
- A test that only runs the requests one after another proves nothing about concurrency
- Do not assert on timing or on which thread wins; assert only what must hold whoever wins
- `TestClient` re-raises server exceptions, so an unhandled error shows as an exception in the thread, not as a 500; both count as a failure
- Rate limits on login (`app/services/limits/`) can reject a burst of logins; log in before the barrier
- Keep each test short (a few seconds); a long sleep belongs only in the window-widening fixture
