# Models

The tables, and the rules the database enforces itself: unique keys, foreign keys, CHECK and exclusion constraints, and `version` for optimistic locking. A model imports nothing above it. Every table is exported in `__init__.py`, and changed only through an Alembic migration in `migrations/`.

| File | What it is |
|---|---|
| `account.py` | `UserAccount`: login details. Pending until a general manager approves it, which creates the employee. |
| `agent.py` | Agents people connect to act for them over MCP (D22), and `AgentAction`: what one asked that waits for approval. |
| `assignment.py` | `Assignment`: a person on a roster slot. The database rejects two overlapping assignments for one person. |
| `audit.py` | `AuditEntry`: the security audit log. Rows are only added. |
| `login_record.py` | `LoginRecord`: one row per login attempt that reached the password check. Rows are only added. |
| `availability.py` | What an employee tells the system about their week: constraints and preferences. |
| `calendar.py` | `CalendarEvent` (a manager's announcement) and `Absence` (a personal absence that needs approval). |
| `common.py` | Types shared by several models. |
| `draft.py` | Rosters a manager kept to compare and apply later (D23). |
| `employee.py` | `Employee`, `Certification`, `DriverLicense` and `PermissionRole`: who works here and what they may do. |
| `jobs.py` | `Job` (the queue of timed work) and `Notification` (the in-app inbox). |
| `limits.py` | Counters that slow down abuse. Each row is updated under a lock. |
| `priority.py` | `SchedulePriority`: the coordinator's weekly priorities for the scheduler (D18). |
| `publication.py` | `RosterPublication` and `RosterPublicationVersion`: a week's published roster, and every time it was published. |
| `push.py` | `PushSubscription`: a browser that asked for phone notifications. |
| `schedule.py` | `ScheduleRun`: one run of the scheduler, with its seed, so that a run can be repeated. |
| `session.py` | `UserSession`: a login, as a random token the server can cancel. |
| `shift.py` | `ShiftDemand` (a client shift), `RosterSlot` (a position on it), `ShiftVehicle`, `JointMission` and `CancelledAssignment`. |
| `shift_type.py` | `ShiftType`: a saved template such as "netz" that fills in a new shift. |
| `shortfall.py` | `ContractShortfallApproval`: a manager's approval of a person below their contract (D17). |
| `site.py` | `Site`: a place the department works from, with default times. |
| `office.py` | `OfficeDuty` and `OfficeAssignment`: office work for a day and the people on it. A person is never on two at once, nor on a shift at the same time (a trigger). |
| `week_note.py` | `WeekNote`: a manager's notes for one week (דגשים לשבוע), one row a week. |
| `submission.py` | `WeekDeadline` and `WeeklySubmission`: when constraints are due, and who sent theirs. |
| `swap.py` | `SwapRequest` and `SwapVolunteer` (D28): a worker asks to be replaced, others volunteer. |
| `aircraft.py` | `Aircraft`: one machine of a tool type, by tail number (unique ignoring case, retired ones too). |
| `sortie.py` | `Sortie`: one flight of one aircraft in one shift, written by the crew. One aircraft is never in two flights at once. |
| `tool.py` | `Tool`: what shifts fly with (2C, 3B and any a manager adds). |
| `vehicle.py` | `Vehicle`, `VehicleLicense` and `VehicleKmUpdate`: the fleet, and the kilometers workers report. |
