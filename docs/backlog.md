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
- [x] Record of logins kept two years, append-only, readable by managers; no network address and no typed username for unknown users (D33)
- [x] A sign-up request
- [x] A session in an `httpOnly` cookie that does not expire and is cancelled immediately by logout, a password change or reset (tested)
- [x] A manager can block and unblock a user; blocking cancels their sessions immediately
- [x] A temporary password must be replaced before anything else is allowed
- [x] Sign-ups limited to 50 a day (Israel time); a manager can open 10 more at a time; rejected requests count
- [x] A shared manager-only check for requests (tested)
- [x] Manager requests: list pending sign-ups and users, approve, reject, reset a password
- [x] Reusable login and manager checks for requests; a blocked account is refused

## 4. Constraints and demand API

**Goal:** the inputs to the scheduler can be entered and read through the API, with the request-level protections every later endpoint relies on (D9).

Done means:
- [x] Every request that changes data (POST, PUT, PATCH, DELETE) is refused unless its `Origin` header is the app's own address, and request bodies are accepted as JSON only (tested)
- [x] One error format with stable codes, which the frontend turns into Hebrew text (D9)
- [x] Every text field has a maximum length and growing lists are paginated; what one worker can create is capped; request bodies are limited to 64 KB (tested)
- [x] Security audit log: an append-only table for sign-up approvals and rejections, password resets, blocks, unblocks, unlocks, sign-up places, km and absence decisions and deadline changes; each row records who, when, and the before and after values; managers can read it
- [x] Permission and certification changes are written to the audit log; deactivations already are (tested)
- [x] The last active general manager cannot be demoted, blocked or deactivated (tested)
- [x] Break-glass commands `reset-manager-password` and `unblock` in `app.cli`, for when every manager is locked out
- [x] Sessions record when they were last used and the device; "my devices" lists them and lets the user log out one of them
- [x] A manager can deactivate an employee who leaves, and reactivate them: their sessions end, they cannot log in or be assigned, shifts that have not started are emptied, and their history stays (tested)
- [x] Employee endpoints: see the week, and add, edit and delete constraints and day preferences; up to 2 weeks ahead (tested)
- [x] Employee endpoints: set desired shift count (0 to 7, even above the contract) and submit the week (tested)
- [x] Coordinator sets the editing deadline; employees can edit until it passes, and the server rejects later edits (tested)
- [x] Coordinator endpoints: edit client shift demand (platform, location, times, crew), change a shift's vehicles, and remove a person from a position (tested)
- [x] Cancelling a shift with people on it keeps it, marked cancelled, and records for each worker how long before the report time it was cancelled (for compensation); the workers are freed for other shifts. A shift with nobody on it can be deleted (tested)
- [x] Aircraft (D35): a manager adds, renames, retires and restores aircraft by tail number and tool type; everyone reads the list and each aircraft's page (start of the logbook) (tested)
- [x] Office work, backend (D39): a manager adds office requirements for a day and staffs them by hand; never beside a shift or another duty (checked by the database); the automatic run treats them as busy time with the 12 hours of rest (tested)
- [x] Office work, screens (D39): "דרישות לקוח" is now "דרישות מחלקה" with a "דרישת משרד" form per day (role, number, project, hours 09:00 to 18:00), and a light orange office box under each day of the weekly plan to staff it by hand (tested)
- [x] Weekly recap, backend (D40): `GET /weeks/{week_start}/recap` gives a week's flight hours by platform, shifts that went out by project and platform, cancellations, scrambles, rooms, top-three lists and office work (tested)
- [x] Weekly recap, screen (D40): three donuts, cancellations, scrambles, rooms, top three lists, office work and print to PDF; opened from the month calendar and the weekly plan; faults section says "feature to come" (tested)
- [x] Lodging (D38): a manager marks a person on a shift as given a paid room; shown as "(לינה)" next to the name for managers and for the person themselves, kept in the published copy, audited (tested)
- [x] Aircraft screen grouped by type and the aircraft logbook: four flights a page, oldest first, page hours and accumulated hours, `GET /aircraft/{id}/logbook`; the "כשירות רכיבים" tab shows the vehicles list (tested)
- [x] Aircraft drawings (Orbiter 2 / 3) and a temporary serviceable status a manager sets (information only), management screen grouped by type (tested)
- [x] The logbook flights tab edits a flight in place with the sortie form (any worker; stale write refused); `GET /sorties/{id}`; every sortie is in its aircraft's book (tested)
- [x] The logbook's "כשירות רכיבים" tab says "פיצ׳ר להמשך"; a sortie card in the list opens to show all its details (tested)
- [x] Sortie records (D36): any worker writes, corrects, deletes and reads flights (shift, aircraft, crew, who took off and landed, payload, antenna); one aircraft is never in two flights at once; a cancelled shift gets none; removed with the shift after two years (tested)
- [x] A cancelled shift is marked in red on the week, the published roster and "my shifts": "ביטול 12", "ביטול 24" or "מבוטלת", decided by the server. A manager can take it off the weekly plan; it is kept for compensation (D25, tested)
- [x] Cancelling asks for the kind (ביטול 12, ביטול 24 or other, pre-selected by the notice) and a description of up to 100 letters, and takes the shift off the plan and the workers' screens at once; both are kept for the weekly recap (D34, tested)
- [x] A scramble shift (D26): a manager marks it; everyone certified for the tool is told at once, constraints or not; the coordinator sees who is free per position and assigns (tested)
- [x] Swap requests (D28): a worker asks to be replaced; everyone qualified for the position is told, qualified free people volunteer, a manager approves one; the badge shows on the roster (tested)
- [x] Coordinator endpoints: manage shift types (tested)
- [x] Coordinator endpoints: create a shift from a type or by hand, list a week's shifts with their positions ("חסר" for empty ones) and vehicles (tested)
- [x] Editing a shift's times or platform rechecks its assigned people and, for a two-platform mission, that the report and end times still match (tested). A constraint or absence does not block the change: the manager gets the list of people to ask. A clash with another shift or a missing certification blocks it until that person is removed
- [x] Making a shift's crew smaller never removes a person by itself: when the positions are filled, the manager is told how many to remove and who is on them, and chooses (tested)
- [x] Managers put people on positions by hand: unqualified, deactivated and overlapping are refused; a constraint or absence needs the manager's confirmation; a break under 12 hours needs the manager's confirmation and a record that the worker agreed (tested)
- [x] Managers link and unlink the two shifts of a two-platform mission, and approve a shared lead (tested)
- [x] Managers edit an employee's details (the first manager starts with no job role, license or shifts), and everyone reads their own profile. A certification a coming shift depends on cannot be removed (tested)
- [x] Vehicle endpoints: managers add, edit, retire and restore vehicles and approve or reject km updates; every user lists vehicles and submits readings (permissions tested)
- [x] Every endpoint checks role and ownership (`require_owner_or_manager`); a new request must be listed with who may use it (tested)
- [x] Tests: an employee cannot read another employee's constraints
- [x] Constraint reasons are visible only to the coordinator and the employee who wrote them; anyone else gets "not found" (tested)
- [x] Calendar endpoints: events, absence requests and approvals, a month view and a list of what is coming (visibility and permissions tested)
- [x] Coordinator view of submission status ("submitted 11/12") and per-employee open days and shift count (tested)
- [x] Stale writes return 409 Conflict through the `version` column (tested): each change sends the version it was based on
- [x] Time windows that cross midnight are validated and stored correctly (tested)
- [x] Shifts on the nights Israel changes its clocks (daylight saving) are stored and checked correctly (tested)
- [x] Coordinators can change any employee's constraints before and after the deadline (tested)

## 5. CI hardening

**Goal:** known-vulnerable dependencies, leaked secrets, unchecked merges and screens that slow down as data grows are caught automatically.

Done means:
- [x] Dependabot for Python packages and GitHub Actions (npm is added in slice 9)
- [x] `pip-audit` runs in CI and fails on a known vulnerability
- [x] GitHub secret scanning with push protection, and CodeQL code scanning
- [x] Branch protection on `main`: a pull request with passing CI is required to merge (the owner sets it in GitHub settings; steps in the README)
- [x] Tests count the database queries behind the main screens (week status, a week's shifts, the calendar) and fail if the count grows with the number of rows

## 6. Greedy scheduler

**Goal:** generate a weekly roster that never breaks a hard rule and honors preferences where possible.

Done means:
- [x] Heap-based greedy that fills the hardest-to-fill slots first
- [x] Hard rules: no assignment during a constraint or an approved absence; role and certification fit; shift manager and technical lead slots only for flagged people; exactly one of each per shift
- [x] A slot nobody can fill is left empty and marked missing, never filled by breaking a hard rule
- [x] Soft rules: desired shift count, contract type, preferred days, two drivers per vehicle type
- [x] Warnings for the manager: missing drivers, a single driver for a vehicle type, not enough shift managers or technical leads, breaks of 6 to under 12 hours (yellow) or under 6 (red), one vehicle on two overlapping shifts
- [x] An employee who did not submit by the deadline is treated as available all week (constraints entered but not submitted are ignored, except those a manager entered or edited, which stand as the manager left them), and the manager is warned about each of their assignments
- [x] The manager is prompted about a non-submitter and may set their shift count, up to the contract
- [x] Deactivated employees are never scheduled
- [x] Ties are broken randomly with a seed, and the seed is stored with the run
- [x] A run has a time limit, and a test with realistic sizes stays within it
- [x] Tests for: a shift crossing midnight, an employee who did not submit, no valid roster exists, a tie between two employees with the same preference (same seed gives the same result)

## 7. Staffing suggestions (optional, no AI)

**Goal:** when a position is missing, the manager presses it and sees who to talk to. The feature is optional, off by default, and removable (D10, `docs/architecture.md`). The AI part was dropped on 2026-12-05 (D10).

Done means:
- [x] Lives in `app/features/staffing_suggestions/` with its README and setting (`SUGGESTIONS_ENABLED`, off by default); when off, its requests do not exist
- [x] Deterministic candidates, no AI: qualified for the position, no overlapping shift, not deactivated, no approved absence; free people below their weekly count first, then those at their count

## 8. Jobs and notifications

**Goal:** timed work runs reliably in the background, and notifications reach users in the app and on their phones (D8).

Done means:
- [x] A job table in Postgres and a worker inside the web process (D12) that takes jobs with `FOR UPDATE SKIP LOCKED`; jobs survive a restart and a failed job is retried a limited number of times (tested)
- [x] Scheduled jobs: the deadline notice to employees, the reminder to managers 2 hours before the deadline about non-submitters
- [x] A notification table: each user's in-app inbox, read and unread
- [x] Web push: users who allow it register their device; the push keys are secrets in the environment
- [x] Every notification the spec lists is created: sign-up requests, deadline, non-submitters, a lower km reading, calendar events, absence requests, cancellations and decisions
- [x] Workers on a cancelled shift are notified, with how long before the start it was cancelled; people on a shift whose times changed are notified
- [x] Notifications and logs never contain constraint reasons or other personal details beyond what is needed (tested)
- [x] Nightly cleanup: data older than 2 years (rosters, constraints with their reasons, absences, audit rows) and sessions unused for 400 days are deleted (tested)

## 9. Frontend

**Goal:** the Hebrew right-to-left web app for both modes, installable as a PWA (D3).

Done means:
- [x] React and TypeScript app, RTL, designs from Google Stitch cleaned up by hand
- [x] JS test runner chosen and added to `CLAUDE.md`; Dependabot covers npm
- [x] The API client and its types are generated from the backend's OpenAPI description
- [x] Error codes from the API are shown as Hebrew messages
- [x] The service worker never caches API responses, and logging out clears what the app stored
- [x] Users screen with password reset, blocking (showing the warning about upcoming shifts) and deactivation
- [x] Login and sign-up screens; managers are notified of new sign-up requests
- [x] Employee mode: my constraints (submission form), my profile with "my devices", weekly roster (read only)
- [x] Manager mode: home and weekly planning grid, employee constraints table and detail, client demand, sign-up requests, run scheduler button
- [x] Missing slots shown in red with the word "חסר"
- [x] When staffing suggestions are on (slice 7): pressing a missing slot shows who to ask
- [x] Manager screen for shift types, and picking a type when adding a shift
- [x] Warnings shown to the manager, with approval for short breaks and for a shared lead
- [x] Employees are shown the constraint editing deadline
- [x] Notification inbox in the app, and a prompt to allow phone notifications
- [x] Vehicles screen in both modes, with "are you sure?" for a lower reading, and adding and approving for managers
- [x] Usernames and passwords are written left to right on the login, sign-up and password-change screens, so symbols show in the order typed
- [x] Calendar screen in both modes, opened from the side menu: a month view, the list of coming events and absences, absence requests, and approving them for managers
- [x] End-to-end tests (Playwright) for logging in, submitting constraints and publishing, and an accessibility check
- [x] Installable on a phone as a PWA
- [x] Forms that edit something open with what is saved, and a date chosen in the constraint and preferred-day forms is sent (tested)

## 10. CP-SAT

**Goal:** a second solver on the same input, to compare against the greedy one (D2).

Done means:
- [x] OR-Tools CP-SAT model with the same hard and soft rules
- [x] Both solvers run on the same input and are compared on: number of missing slots, number of preferences honored, run time
- [x] CP-SAT runs with a time limit
- [x] The comparison is shown as a table or chart in the README
- [x] Tests confirm that neither solver ever breaks a hard rule

## 11. Concurrency and publish

**Goal:** safe concurrent use, and the publish step that controls what employees see (D4, D5). Running the scheduler as a background job with progress was dropped by the owner on 2026-12-08: a run is short, and showing a job's result would mean storing the options (D4, D20).

Done means:
- [x] Advisory lock around "run scheduler", so two runs cannot overlap (tested with two simultaneous runs)
- [x] Manual roster edits are written to the audit log
- [x] A manual assignment during a constraint or absence asks the manager to confirm
- [x] "שלח פרסום" (publish) makes the roster visible to employees; before that, employees get nothing (tested)
- [x] Test: an employee cannot read an unpublished roster
- [x] Publishing is allowed while shifts miss requirements; the gaps stay marked in red
- [x] Each publish is kept as a version with the run's seed
- [x] A change after publishing notifies everyone on the affected shifts: both the shift a person left and the one they joined (tested)
- [x] Manual edits that would create an overlapping assignment are rejected by the database

## 12. Production readiness

**Goal:** the app runs in the cloud safely, can be watched and restored, and nothing secret is in git (D9).

Done means:
- [ ] Neon database for production, separate from development and test databases, plus a staging database as a Neon branch (staging only for now, D21). No production database yet; staging answers `/api/health/db`
- [x] Made-up demonstration data, filled only into an empty database (tested). It has two finished weeks with flights, a cancellation, a scramble, rooms and office work for the weekly recap, the current week published, and next week open
- [ ] Each release goes to staging first; the smoke test passes there before production. Staging deploys from `main` after CI, and `scripts/smoke.py` is in the release steps; the "before production" half waits for production
- [ ] Two database roles: one runs migrations and can change the schema; the app's role can only read and write data. Connections use TLS and the Neon connection pooler. Code done and tested (`app/release.py`, `tests/test_release.py`, no prepared statements for the pooler); the owner still checks staging's connection strings (runbook, "Waiting for the owner")
- [x] Production config only through environment variables
- [x] App and API on one HTTPS address (API under `/api`), so no CORS is needed (`app/serve.py`; on staging 2026-12-08 the page and `/api/health` answer at one address, plain http is redirected to https, and no CORS header is sent)
- [x] Security headers: HSTS, CSP, `X-Content-Type-Options`, `frame-ancestors 'none'`, `Referrer-Policy`; API responses carry `Cache-Control: no-store` (tested)
- [x] `/docs` and `/openapi.json` are turned off in production
- [x] Limit sign-in and sign-up attempts by network address, reading the address only from the host's trusted proxy (many different usernames are not covered by the per-username lock)
- [ ] Migrations run as part of the release step, and each one stays compatible with the previous app version so a release can be rolled back. Release step done, and `tests/test_migrations_compatible.py` refuses new incompatible ones; four from before launch are not compatible (listed there)
- [ ] Point-in-time restore is set up, and a restore has been tested once (owner: runbook, "Waiting for the owner")
- [x] Structured logs with a request ID and no secrets or constraint reasons (`app/api/request_log.py`, `tests/test_production.py`; staging returns `X-Request-ID`)
- [ ] Error tracking with personal data removed. Not built: no outside service for now, because data would leave the app (D13, D16); errors are in the logs by type and line
- [ ] The app and the database run in the same region, and the response times of the main screens are measured in the cloud, including the first request after a quiet period; what is found and done about it is recorded in `docs/decisions.md`. Times without a login are in D29; the database's region and the screens after login wait for the owner
- [ ] `/health` reports the app up; a second check reports whether the database is reachable; an uptime monitor watches both. Both checks done, tested and answering on staging; the monitor waits for the owner
- [x] What Israeli privacy law and its data security rules require for an employee database is checked and recorded in `docs/decisions.md` (D16; the organization still has to confirm it)
- [x] README explains how to run locally and deploy, and a runbook covers rolling back, restoring, changing secrets and recovering a locked-out manager (`README.md`, `docs/runbook.md`)

## 13. Deepen how the scheduler chooses people

**Goal:** the owner's deep-dive document on the scheduler: fill as many positions as possible, choose people by contract and by the coordinator's priorities, offer several options, and explain them (D17). Before slice 10, so both solvers are compared on the same rules.

Answered (2026-12-03): there is no maximum number of consecutive shifts. Answered (2026-12-04): a work status (employee or student) is not needed; the contract count covers it.

Done means:
- [x] The order of choice puts people below their contract first, and shares extra shifts in proportion to contracts (D17, tested)
- [x] A list of people below their contract, with the reason (asked for fewer, not available, a position still free, no position left); a manager ticks each one, and publishing is refused until all are ticked; a tick is cleared if that person's shifts change (tested)
- [x] After the greedy, augmenting paths fill missing positions by moving people the run placed, never breaking a rule, within the time limit and by the seed (tested)
- [x] The coordinator sets weekly priorities: a person on a shift, a person not on a day, a number of people with a certification on a shift, a person not on two days in a row; each run reports every priority as met or not, and why
- [x] "Generate" computes three options without saving them, compared side by side; the manager applies one
- [x] Options, and the roster after hand edits, can be saved as named drafts with a note, which every manager can open, compare and apply; drafts are deleted when the week ends (D23, tested)
- [x] Each option comes with a short explanation in Hebrew made from facts (no AI: dropped on 2026-12-05)
- [x] The managers' constraints screen shows the 7 employees whose constraints block the most positions they are qualified for
- [x] Employees see, for the week they are editing, which days are hardest to staff (numbers only, no names; tested)

## 14. Shift reports

**Goal:** write a shift's summary by the department's form and take it away as a PDF (D15).

Done means:
- [x] A screen with the form's rubrics, a draft kept on the device, and a finished view
- [x] The report downloads as a PDF with correct Hebrew, and can be shared from a phone
- [x] Nothing about a report is sent to the server (tested)
- [x] Two buttons: "סיום", and "סיום והורדת PDF" that also downloads at once (tested)

## 15. Weekly plan like the department's sheet

**Goal:** the weekly planner replaces the department's spreadsheet: one column per shift with the crew, times, site, vehicles, project number and notes.

Done means:
- [x] Managers define sites with the time from arrival to takeoff, in the air, and from landing to the end; choosing a site fills a shift's times, which can still be changed per shift (tested)
- [x] Each shift has a project number and notes, a specific vehicle is required, and each vehicle can have a note for that shift (tested)
- [x] The planning screen can show the week as one column per shift, colored by platform, with total hours (tested)
- [x] Employees see the same columns in the published roster, with their own places marked (tested)
- [x] "My shifts" in the side menu for the current and next week: only the user's own published shifts, with their number and total hours, with their own places marked (tested)
- [x] Each shift says whether it is an air or a ground sequence, chosen in the shift form and shown in the weekly views (tested)

## 15b. The app's logo and motion

- [x] The logo drawn from one set of numbers; app icons from it (D27)
- [x] The login screen shows the logo turning in 3D, leaning toward the pointer; flat without WebGL or with reduced motion (tested)
- [x] Every loading spinner is the logo with a line turning around it (tested)
- [x] Moving between screens: the old screen leaves toward the side menu and the new one comes out of it
- [x] Every in-app link animates too (fade and rise), and an aircraft zooms toward the screen before its logbook comes in (tested)

## 16. Tools beyond 2C and 3B

**Goal:** managers add the tools shifts fly with, instead of the two fixed platforms.

Done means:
- [x] Managers define tools with a name and any color; 2C and 3B exist from the start (tested)
- [x] Operator and technician certifications per tool, marked on the employee or, for one tool, from a list of all employees; existing ones carried over (tested)
- [x] Shifts, shift types, weekly priorities and the scheduler use tools; the week's columns take the tool's color; a retired tool is not a new choice and stays where it is (tested)
- [x] The old platform columns are removed; shifts and types carried over, and weeks published before still read (tested)

## 17. Personal agents over MCP

**Goal:** a user's own agent can work in the app for them, with their permissions and no more (D22).

Done means:
- [x] A client registers, a logged-in user approves it on a screen in the app, and it gets short-lived tokens (OAuth 2.1 with PKCE; the whole flow and its refusals tested, and run with the official MCP client)
- [x] Connected agents are listed in the profile and can be disconnected; a password change, reset, block or deactivation disconnects them; every request checks the account (tested)
- [x] One tool, `my_shifts` (tested)
- [ ] Tried with the agents the owner wants to use, on staging
- [x] Reading tools for every user: `my_week` (their own week) and `published_roster` (a published week), each tested for what it refuses
- [x] Reading tools for managers: `week_plan` (published or not), `week_status`, `week_shortfalls` and `employee_week`, each tested for what a worker is refused
- [x] Reading tools for the rest of the planning screens: `week_warnings`, `weekly_priorities` and `saved_drafts`, each tested for what a worker is refused
- [x] Writing tools for a user's own week, marked in the audit log as done through an agent: add and change constraints and preferred days, and set the number of shifts, each tested for what it refuses (sending the week stays with the person for now)
- [x] An agent asks to publish a week (`request_publish_week`) and learns the answer (`action_status`); nothing is published until approved in the app (tested)
- [x] The rest of a manager's actions, and the requests every user makes; deleting and permissions wait for approval inside the app (tested). Passwords, devices, sign-up places, agent connections and sending a week stay on screen

## 18. Reading the code

**Goal:** a person who did not write the code can find their way in it and learn it (the owner must be able to explain every choice).

Done means:
- [x] `docs/learning-guide.md`: a path through the code, with one feature followed through every layer
- [x] `docs/feature-map.md`: for each topic, its tables, rules, requests, screens and tests
- [x] A `README.md` in the large folders listing every file with one line
- [x] A test that fails when the map names a file that does not exist, or a folder README misses a file (`tests/test_docs_map.py`)
- [x] Group `app/services` by topic, one topic per PR, with the full tests after each (`limits/`, `people/`, `rostering/`, `messaging/`, `planning/`; what is shared by topics stays at the top)
- [x] Group `app/api` the same way, once the services are done
- [x] Group `frontend/src/pages` by who uses the screen (managers, mine, shared), one group per PR

## 19. A roster that fills the most positions (D30)

Done means:
- [x] Every run fills the most positions the hard rules allow, then the most shifts with a shift manager, technical lead and drivers, proven (tested against trying every roster)
- [x] Then shifts are shared evenly near what each person asked for, then the other wishes (tested)
- [x] The same seed gives the same roster; a run that could not prove the maximum says so (tested)
- [ ] Time and memory of "compute options" measured on staging

## 20. Look fixes after the demo (2026-12-16)

- [x] "אנשי משרד" renamed "עובדי משרד"; the plan's top bar keeps its place between list and columns; 2C dark orange and 3B light orange (only where the color was still the first one); the constraints page tables share one titled card (tested)
- [x] The week's first publication tells everyone "יצאה שבועית", once, also when two managers press at the same moment (tested)
- [x] Pressing "חסר" lists everyone who fits: the free first, then the rest with why (constraint title, another shift, short rest, over the contract), for the coordinator to ring (tested)
- [x] The home screen starts with today, large: each shift with who is on it and the office workers with their hours; a worker sees it once the week is published (tested)
- [x] Today's shift cards show every detail of the weekly plan, lodging included; each office post is a card like a shift's, with "חסר" for an empty place (tested)
- [x] A shift added after publication is a manager-only draft: its own scheduler run, "הוסף לתכנון שבועי" (tells the people on it) and "הסר" (tells nobody), D41 (tested)
- [x] "דרישות מחלקה" for the current week too, first under "שבוע נוכחי" (tested)
- [x] "דגשים לשבוע" under today: managers write the week's notes (2000 characters, stale write refused), workers read them as text (tested)
