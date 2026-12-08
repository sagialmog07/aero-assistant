# Services

The business rules and the permission checks. A service takes `session` and the acting person first, **flushes but never commits**, and raises plain exceptions. The request (or command, or job) that called it maps the exceptions to error codes and commits once. See `docs/architecture.md`.

The files are grouped by topic into folders. Each folder has its own `README.md`:

| Folder | What it holds |
|---|---|
| `people/` | Accounts, login, passwords, employees, permissions, approvals and certifications |
| `rostering/` | Shifts, who is on them, and cancel, scramble and swap |
| `limits/` | Limits that slow down abuse: wrong passwords, sign-ups, requests from one address |

The other services are still in this folder, and move into topic folders one topic at a time (`docs/backlog.md`, slice 18).

Start with `rostering/assignments.py` (a short, complete example), then `rostering/swaps.py` (the newest, with locking). To find the files of one topic, use `docs/feature-map.md`.

| File | What it is |
|---|---|
| `agent_access.py` | Permission for an agent to act for a person (D22): the data and rules behind OAuth. |
| `agent_action_kinds.py` | What an agent may ask that needs approval: the words the person reads, and the service call it makes. |
| `agent_actions.py` | Actions an agent asked for, waiting for its person's approval inside the app (D22). |
| `audit.py` | The security audit log (D9). |
| `calendar.py` | The calendar: general events from managers, and personal absences. |
| `cleanup.py` | The nightly cleanup (spec: retention). Personal data and audit rows are kept two years, and a login unused for 400 days is removed. |
| `constraints.py` | Rules for constraints and day preferences. |
| `deadline_notices.py` | What happens around a week's deadline for sending constraints (spec: weekly flow). |
| `devices.py` | A short description of a device from the browser's self-description (`User-Agent`). |
| `drafts.py` | Rosters saved under a name, to compare and apply later (D23). General managers only. |
| `jobs.py` | A queue of timed work kept in Postgres (D8, D12). |
| `limiting_employees.py` | Whose constraints limit staffing most in a week, for the managers' constraints screen. |
| `needed_days.py` | How hard each day of a week is to staff, shown to employees while they fill in the week, so that they leave the hard days open or mark them as preferred (D17). |
| `notifications.py` | The in-app inbox. A message is a kind and values; the screens write the Hebrew sentence. |
| `open_days.py` | The "open days" figure: days of a week with no constraint or absence at all. |
| `priorities.py` | The coordinator's weekly priorities: adding, removing, and whether each is met (D18). |
| `publication.py` | Roster publication: marking a week's roster as visible to employees. |
| `push.py` | Phone notifications (web push). Off until both VAPID keys are set. |
| `reminders.py` | The handlers of timed jobs. The worker imports this module, which registers them. |
| `roster_notices.py` | Telling people about changes to their shifts. |
| `roster_options.py` | Up to three rosters for a week, compared, and applying one of them. |
| `roster_warnings.py` | Warnings about a week's roster, for the manager. None of them blocks anything. |
| `scheduling.py` | Running the scheduler on a week: read the database, solve, save. |
| `shortfalls.py` | People below their contract in a week, why, and a manager's approval of each (D17). |
| `submissions.py` | Weekly submission: deadlines, "send", and what counts for each employee. |
| `tools.py` | Rules for tools: what shifts fly with. Managers only. |
| `vehicles.py` | Rules for vehicles and kilometer updates. |
| `weeks.py` | Which weeks an employee may still edit. |
