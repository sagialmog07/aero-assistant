# Backlog

The project split into vertical slices, in build order. Each slice has a goal and a "done means" list. A slice may take several small PRs. Tick the boxes as work lands, and update this file in the same PR.

Behavior lives in `docs/spec.md`, technology choices in `docs/decisions.md`.

## 1. Scaffold

**Goal:** a runnable empty backend with tooling and CI, so every later slice starts from a working base.

Done means:
- [x] Repo layout for the backend (`app/`, `tests/`) and Python 3.12 project config
- [x] `docker compose up -d db` starts a local Postgres
- [x] `uvicorn app.main:app --reload` serves a `/health` endpoint
- [x] `pytest`, `ruff check . && ruff format --check .` and `mypy app` all pass locally and in CI
- [x] Config comes from environment variables; `.env` is git-ignored; an `.env.example` exists
- [x] The Commands section of `CLAUDE.md` matches what actually exists
- [x] The placeholder handling for "no tests yet" is removed from the CI workflow

## 2. Data model

**Goal:** the database schema, with integrity enforced by the database and not only by application code.

Done means:
- [x] SQLAlchemy models and Alembic migrations for: employee, certifications, shift type, shift demand, vehicle, vehicle km update, shift vehicle, roster slot, constraint, day preference, week deadline, weekly submission, calendar event, absence, assignment, joint mission
- [x] Unique and foreign-key constraints on all relations
- [x] An exclusion constraint rejects overlapping assignments for the same employee (covered by a test that tries to insert an overlap), except a manager-approved shared lead on a two-platform mission
- [x] Editable records carry a `version` column
- [x] Migrations apply cleanly on an empty database and are the only way the schema changes
- [x] The "open days" computed field (weekdays Sun to Thu, weekend Fri and Sat; any constraint, even partial, removes the day) has tests

## 3. Auth and RBAC

**Goal:** users can log in, and every endpoint enforces role and ownership on the server (D5, D6).

Done means:
- [x] Sign-up, and approval or rejection by a general manager
- [x] Passwords follow the rules and are hashed with Argon2
- [x] A user changes their own password; a manager can set a temporary one; a command creates the first manager
- [x] Login, logout, "who am I" and password change requests; a pending account cannot log in
- [x] 5 wrong passwords block login for 15 minutes (also covering the current password on a password change); a manager can unlock
- [x] A sign-up request
- [x] A session in an `httpOnly` cookie that does not expire and is cancelled immediately by logout, a password change or reset (tested)
- [x] A manager can block and unblock a user; blocking cancels their sessions immediately
- [x] A temporary password must be replaced before anything else is allowed
- [x] Sign-ups limited to 50 a day (Israel time); a manager can open 10 more at a time; rejected requests count
- [x] A shared manager-only check for requests (tested)
- [x] Manager requests: list pending sign-ups and users, approve, reject, reset a password
- [x] Reusable login and manager checks for requests; a blocked account is refused

## 4. Constraints and demand API

**Goal:** the inputs to the scheduler can be entered and read through the API.

Done means:
- [ ] Employee endpoints: add, edit and delete constraints and day preferences, set desired shift count, submit the week; up to 2 weeks ahead
- [ ] Coordinator sets the editing deadline; employees can edit until it passes, and the server rejects later edits (tested)
- [ ] Coordinator endpoints: create, edit and delete client shift demand (platform, location, times, vehicles, required crew)
- [ ] Coordinator endpoints: manage shift types, and create a shift from a type
- [ ] Editing a shift's times or platform rechecks its assigned people (certifications, constraints, absences) and, for a two-platform mission, that the report and end times still match (tested)
- [ ] Managers can edit an employee's details (the first manager starts with no job role, license or shifts)
- [ ] Vehicle endpoints: managers add vehicles and approve or reject km updates; every user lists vehicles and submits readings (permissions tested)
- [ ] Every endpoint checks role and ownership (`require_owner_or_manager`)
- [ ] Tests: an employee cannot read another employee's constraints
- [ ] Constraint reasons are visible only to the coordinator and the employee who wrote them (tested)
- [ ] Calendar endpoints: events, absence requests and approvals (visibility and permissions tested)
- [ ] Coordinator view of submission status ("submitted 11/12") and per-employee open days
- [ ] Stale writes return 409 Conflict through the `version` column (tested)
- [ ] Time windows that cross midnight are validated and stored correctly (tested)
- [ ] Coordinators can change any employee's constraints before and after the deadline (tested)

## 5. Greedy scheduler

**Goal:** generate a weekly roster that never breaks a hard rule and honors preferences where possible.

Done means:
- [ ] Heap-based greedy that fills the hardest-to-fill slots first
- [ ] Hard rules: no assignment during a constraint or an approved absence; role and certification fit; shift manager and technical lead slots only for flagged people; exactly one of each per shift
- [ ] A slot nobody can fill is left empty and marked missing, never filled by breaking a hard rule
- [ ] Soft rules: desired shift count, contract type, preferred days, two drivers per vehicle type
- [ ] Warnings for the manager: missing drivers, a single driver for a vehicle type, not enough shift managers or technical leads, breaks of 6 to under 12 hours (yellow) or under 6 (red), one vehicle on two overlapping shifts
- [ ] An employee who did not submit by the deadline is treated as available all week (constraints entered but not submitted are ignored, except those a manager entered or edited, which stand as the manager left them), and the manager is warned about each of their assignments
- [ ] The manager is prompted about a non-submitter and may set their shift count, up to the contract
- [ ] Ties are broken randomly with a seed, and the seed is stored with the run
- [ ] Tests for: a shift crossing midnight, an employee who did not submit, no valid roster exists, a tie between two employees with the same preference (same seed gives the same result)

## 6. Frontend

**Goal:** the Hebrew right-to-left web app for both modes, installable as a PWA (D3).

Done means:
- [ ] React and TypeScript app, RTL, designs from Google Stitch cleaned up by hand
- [ ] JS test runner chosen and added to `CLAUDE.md`
- [ ] Users screen with password reset and blocking, showing the warning about upcoming shifts
- [ ] Login and sign-up screens; managers are notified of new sign-up requests
- [ ] Employee mode: my constraints (submission form), my profile, weekly roster (read only)
- [ ] Manager mode: home and weekly planning grid, employee constraints table and detail, client demand, sign-up requests, run scheduler button
- [ ] Missing slots shown in red with the word "חסר"
- [ ] Manager screen for shift types, and picking a type when adding a shift
- [ ] Warnings shown to the manager, with approval for short breaks and for a shared lead
- [ ] Employees are shown and notified of the constraint editing deadline
- [ ] Managers are notified 2 hours before the deadline if someone has not submitted
- [ ] Notifications appear in the app, and as phone push notifications for users who allow them
- [ ] Vehicles screen in both modes, with "are you sure?" for a lower reading, and adding and approving for managers
- [ ] Managers are notified of a km reading lower than the previous one
- [ ] Calendar screen in both modes: events, absence requests, and approving them for managers
- [ ] Calendar notifications: events to everyone, absence requests and cancellations to managers, decisions to the requester
- [ ] Installable on a phone as a PWA

## 7. CP-SAT

**Goal:** a second solver on the same input, to compare against the greedy one (D2).

Done means:
- [ ] OR-Tools CP-SAT model with the same hard and soft rules
- [ ] Both solvers run on the same input and are compared on: number of missing slots, number of preferences honored, run time
- [ ] The comparison is shown as a table or chart in the README
- [ ] Tests confirm that neither solver ever breaks a hard rule

## 8. Concurrency and publish

**Goal:** safe concurrent use, and the publish step that controls what employees see (D4, D5).

Done means:
- [ ] Advisory lock around "run scheduler", so two runs cannot overlap (tested with two simultaneous runs)
- [ ] The scheduler runs as a background job and the UI shows progress
- [ ] Manual roster edits are written to an audit log
- [ ] A manual assignment during a constraint or absence asks the manager to confirm (the rule is in place; the screen is not)
- [ ] "שלח פרסום" (publish) makes the roster visible to employees; before that, employees get nothing (tested)
- [ ] Test: an employee cannot read an unpublished roster
- [ ] Publishing is allowed while shifts miss requirements; the gaps stay marked in red
- [ ] Manual edits that would create an overlapping assignment are rejected by the database

## 9. Deployment

**Goal:** the app runs in the cloud with a real database, and nothing secret is in git.

Done means:
- [ ] Neon database for production, separate from development and test databases
- [ ] Production config only through environment variables
- [ ] Limit sign-in attempts by network address (many different usernames are not covered by the per-username lock)
- [ ] Backend and frontend hosted over HTTPS
- [ ] Migrations run as part of the release step
- [ ] A smoke test passes against the deployed app
- [ ] README explains how to run locally and how to deploy
