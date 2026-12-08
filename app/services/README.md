# Services

The business rules and the permission checks. A service takes `session` and the acting person first, **flushes but never commits**, and raises plain exceptions. The request (or command, or job) that called it maps the exceptions to error codes and commits once. See `docs/architecture.md`.

The files are grouped by topic into folders. Each folder has its own `README.md`:

| Folder | What it holds |
|---|---|
| `limits/` | Limits that slow down abuse: wrong passwords, sign-ups, requests from one address |

The other services are still in this folder, and move into topic folders one topic at a time (`docs/backlog.md`, slice 18).

Start with `assignments.py` (a short, complete example), then `swaps.py` (the newest, with locking). To find the files of one topic, use `docs/feature-map.md`.

| File | What it is |
|---|---|
| `accounts.py` | Sign-up, approval by a general manager, passwords and blocking. |
| `agent_access.py` | Permission for an agent to act for a person (D22): the data and rules behind OAuth. |
| `approvals.py` | A general manager's decision on a pending request. |
| `assignments.py` | Putting people into roster slots by hand. General managers only. |
| `audit.py` | The security audit log (D9). |
| `auth.py` | Logging in. |
| `available.py` | Who could take a position, from the rules alone. No AI. |
| `calendar.py` | The calendar: general events from managers, and personal absences. |
| `certifications.py` | Who may fly which tool, in which job role. |
| `cleanup.py` | The nightly cleanup (spec: retention). Personal data and audit rows are kept two years, and a login unused for 400 days is removed. |
| `constraints.py` | Rules for constraints and day preferences. |
| `deadline_notices.py` | What happens around a week's deadline for sending constraints (spec: weekly flow). |
| `devices.py` | A short description of a device from the browser's self-description (`User-Agent`). |
| `drafts.py` | Rosters saved under a name, to compare and apply later (D23). General managers only. |
| `employees.py` | Reading and editing an employee's details (docs/spec.md, "עובד"). |
| `jobs.py` | A queue of timed work kept in Postgres (D8, D12). |
| `limiting_employees.py` | Whose constraints limit staffing most in a week, for the managers' constraints screen. |
| `missions.py` | Two-tool missions and the shared lead. General managers only. |
| `needed_days.py` | How hard each day of a week is to staff, shown to employees while they fill in the week, so that they leave the hard days open or mark them as preferred (D17). |
| `notifications.py` | The in-app inbox. A message is a kind and values; the screens write the Hebrew sentence. |
| `open_days.py` | The "open days" figure: days of a week with no constraint or absence at all. |
| `passwords.py` | Password rules and hashing. Passwords are never stored, logged or put in errors. |
| `permissions.py` | Who may do what: general manager, shift manager, ownership. Every service asks it. |
| `priorities.py` | The coordinator's weekly priorities: adding, removing, and whether each is met (D18). |
| `publication.py` | Roster publication: marking a week's roster as visible to employees. |
| `push.py` | Phone notifications (web push). Off until both VAPID keys are set. |
| `reminders.py` | The handlers of timed jobs. The worker imports this module, which registers them. |
| `roster_notices.py` | Telling people about changes to their shifts. |
| `roster_options.py` | Up to three rosters for a week, compared, and applying one of them. |
| `roster_warnings.py` | Warnings about a week's roster, for the manager. None of them blocks anything. |
| `scheduling.py` | Running the scheduler on a week: read the database, solve, save. |
| `scramble.py` | A scramble shift (משמרת הזנקה): one that was not in the weekly plan and came up suddenly. |
| `sessions.py` | Login sessions: random tokens that the server checks and can cancel. |
| `shift_changes.py` | Changing an existing shift: details, times, tool, crew size and vehicles. |
| `shift_types.py` | Shift types: saved requirements such as "netz" that fill in a new shift. Managers only. |
| `shifts.py` | Creating, listing, cancelling and deleting shifts, and choosing vehicles. Managers only. |
| `shortfalls.py` | People below their contract in a week, why, and a manager's approval of each (D17). |
| `sites.py` | Rules for sites: the places the department works from. Managers only. |
| `submissions.py` | Weekly submission: deadlines, "send", and what counts for each employee. |
| `swap_close.py` | Closing swap requests whose position changed under them. Models only, so that the services that change the roster can call it without a circular import. |
| `swaps.py` | Swap requests (D28): a worker asks to be replaced, qualified people volunteer, and a general manager picks one. |
| `tools.py` | Rules for tools: what shifts fly with. Managers only. |
| `vehicles.py` | Rules for vehicles and kilometer updates. |
| `weeks.py` | Which weeks an employee may still edit. |
