## What and why

<!-- One or two sentences: what changes, and why. Link the backlog slice. -->

## How to test

<!-- Commands to run or steps to click through. -->

## Checklist

Based on the working rules in `CLAUDE.md`. Tick what applies; write "n/a" next to what does not.

- [ ] Small PR: one feature or one slice step
- [ ] Tests added with the feature (for the scheduler: midnight-crossing shifts, non-submitter, no valid roster, tie between equal preferences)
- [ ] No secrets in code or in git; config comes from environment variables
- [ ] No production database touched
- [ ] Authorization is enforced on the server (role and ownership), with a test for each rule
- [ ] Data integrity is also enforced by database constraints (unique, foreign key, exclusion), not only in code
- [ ] Editable records use the `version` column (stale write returns 409); scheduler runs take the advisory lock
- [ ] Scheduler randomness is seeded and the seed is stored with the run
- [ ] Schema changes go through an Alembic migration only
- [ ] `docs/spec.md` updated if behavior changed (and `docs/backlog.md` if a slice moved)
- [ ] Non-obvious code has a comment explaining why
- [ ] `ruff check . && ruff format --check .`, `mypy app` and `pytest` pass locally
