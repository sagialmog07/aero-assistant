# Services

The business rules and the permission checks. A service takes `session` and the acting person first, **flushes but never commits**, and raises plain exceptions. The request (or command, or job) that called it maps the exceptions to error codes and commits once. See `docs/architecture.md`.

The files are grouped by topic into folders. Each folder has its own `README.md`:

| Folder | What it holds |
|---|---|
| `people/` | Accounts, login, passwords, employees, permissions, approvals and certifications |
| `rostering/` | Shifts, who is on them, and cancel, scramble and swap |
| `messaging/` | Telling people: the inbox, phone notifications and reminders |
| `planning/` | Collecting the week's constraints, scheduling it and publishing it |
| `limits/` | Limits that slow down abuse: wrong passwords, sign-ups, requests from one address |

The files left in this folder are shared by several topics, or small topics of their own.

Start with `rostering/assignments.py` (a short, complete example), then `rostering/swaps.py` (the newest, with locking). To find the files of one topic, use `docs/feature-map.md`.

| File | What it is |
|---|---|
| `agent_access.py` | Permission for an agent to act for a person (D22): the data and rules behind OAuth. |
| `agent_action_kinds.py` | What an agent may ask that needs approval: the words the person reads, and the service call it makes. |
| `agent_changes.py` | A change an agent makes outside the week's entries: lock, service call, audit row. |
| `agent_shift_kinds.py` | Shift actions that wait for approval: cancel, hide, delete, unlink. |
| `agent_record_kinds.py` | Waiting for approval: deleting settings, cancelling absences and swap requests, approving a swap. |
| `agent_people_kinds.py` | Waiting for approval: sign-ups, blocking, deactivating, permissions and certifications. |
| `record_inputs.py` | What may be sent for sites, tools, vehicles, shift types, events, absences and swaps, by a screen or an agent. |
| `agent_kind.py` | The shape of a thing an agent may ask that waits for approval. |
| `agent_planning_kinds.py` | The planning actions that wait for approval: removing, sharing a lead, applying a draft, accepting a shortfall. |
| `agent_actions.py` | Actions an agent asked for, waiting for its person's approval inside the app (D22). |
| `agent_planning.py` | A general manager's planning done through an agent, recorded in the audit log (D22). |
| `agent_week.py` | What an agent may change in a week's entries, recorded in the audit log (D22). |
| `audit.py` | The security audit log (D9). |
| `login_records.py` | The record of logins, kept two years (D16, regulation 10): what is written, and what is left out on purpose. |
| `calendar.py` | The calendar: general events from managers, and personal absences. |
| `cleanup.py` | The nightly cleanup (spec: retention). Personal data and audit rows are kept two years, and a login unused for 400 days is removed. |
| `devices.py` | A short description of a device from the browser's self-description (`User-Agent`). |
| `inputs.py` | Times and days accepted from outside, shared by requests and agent tools. |
| `jobs.py` | A queue of timed work kept in Postgres (D8, D12). |
| `aircraft.py` | Rules for aircraft: a tail number is one machine for good; retire instead of delete. Managers only. |
| `sorties.py` | Rules for sortie records: who may be on one, the form's starting values, and the list with total flight time. Any worker. |
| `tools.py` | Rules for tools: what shifts fly with. Managers only. |
| `vehicles.py` | Rules for vehicles and kilometer updates. |
