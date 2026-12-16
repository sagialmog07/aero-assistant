# Feature map

Where the code of each topic lives. Find your topic, then open the files in the order shown: table, rules, request, screen, test. Every path below is checked by `tests/test_docs_map.py`, so a renamed file cannot leave a stale row. For the reasons behind a topic see `decisions.md` (the D numbers), for its behavior `spec.md`.

Each folder also has a `README.md` listing every file in it with one line.

| Topic | Tables (`app/models`) | Rules (`app/services`) | Requests (`app/api`) | Screens (`frontend/src`) | Tests |
|---|---|---|---|---|---|
| **Sign-up, login, passwords** | `account.py`, `session.py`, `limits.py` | `people/accounts.py`, `people/auth.py`, `people/passwords.py`, `people/sessions.py`, `limits/login_limit.py`, `limits/signup_limit.py`, `limits/address_limit.py` | `people/auth.py`, `deps.py`, `people/users.py` | `auth/LoginPage.tsx`, `auth/SignupPage.tsx`, `pages/manager/SignupsPage.tsx` | `tests/test_accounts.py`, `tests/test_auth_api.py`, `tests/test_passwords.py` |
| **Employees and permissions** | `employee.py` | `people/employees.py`, `people/permissions.py`, `people/approvals.py` | `people/employees.py` | `pages/manager/UsersPage.tsx`, `pages/mine/ProfilePage.tsx` | `tests/test_employee.py`, `tests/test_permissions.py`, `tests/test_employees_api.py` |
| **Tools and certifications** | `tool.py`, `employee.py` | `tools.py`, `people/certifications.py` | `tools.py`, `people/certifications.py` | `pages/manager/ToolsAndSitesPage.tsx`, `pages/manager/ToolsPage.tsx`, `pages/manager/CertificationBoxes.tsx` | `tests/test_tools.py`, `tests/test_tool_certifications.py` |
| **Aircraft (tail numbers)** | `aircraft.py` | `aircraft.py` | `aircraft.py` | `pages/manager/AircraftAdminPage.tsx`, `pages/shared/AircraftPage.tsx`, `pages/shared/AircraftGroups.tsx`, `brand/aircraft/icons.tsx` | `tests/test_aircraft.py` |
| **Lodging (paid rooms)** | `assignment.py` | `rostering/assignments.py` | `rostering/shifts/positions.py` | `weeks/LodgingControls.tsx`, `pages/manager/WeekPlanPage.tsx` | `tests/test_lodging.py` |
| **Today on the home screen (היום)** | | `planning/today.py` | `planning/today.py` | `pages/shared/TodayBoard.tsx` | `tests/test_today.py`, `frontend/src/pages/shared/home.test.tsx` |
| **Week notes (דגשים לשבוע)** | `week_note.py` | `planning/week_notes.py` | `planning/week_notes.py` | `pages/shared/WeekNotes.tsx` | `tests/test_week_notes.py`, `frontend/src/pages/shared/weeknotes.test.tsx` |
| **Weekly recap (סיכום שבועי)** | | `planning/recap.py` | `planning/recap.py` | `pages/manager/WeekRecapPage.tsx`, `calendar/MonthView.tsx` | `tests/test_recap.py`, `frontend/src/pages/manager/recap.test.tsx` |
| **Office work (עובדי משרד)** | `office.py` | `rostering/office.py` | `rostering/office.py` | `weeks/OfficeDuties.tsx`, `pages/manager/WeekDemandPage.tsx`, `pages/manager/WeekPlanPage.tsx` | `tests/test_office.py`, `frontend/src/weeks/office.test.tsx` |
| **Sortie records (flights)** | `sortie.py`, `aircraft.py` | `sorties.py` | `sorties.py` | `pages/shared/SortiesPage.tsx`, `pages/shared/AircraftPage.tsx`, `pages/shared/AircraftLogbook.tsx`, `pages/shared/SortieForm.tsx` | `tests/test_sorties.py` |
| **Weekly constraints and preferences** | `availability.py`, `submission.py` | `planning/constraints.py`, `planning/submissions.py`, `planning/weeks.py`, `planning/open_days.py`, `planning/needed_days.py`, `planning/limiting_employees.py`, `messaging/deadline_notices.py` | `planning/availability.py` | `pages/mine/MyWeekPage.tsx`, `pages/manager/WeekConstraintsPage.tsx`, `weeks/ConstraintFormModal.tsx` | `tests/test_constraints.py`, `tests/test_submissions.py`, `tests/test_availability_api.py` |
| **Shifts and demand** | `shift.py`, `shift_type.py`, `site.py` | `rostering/shifts.py`, `rostering/shift_changes.py`, `rostering/shift_types.py`, `rostering/sites.py`, `rostering/missions.py` | `rostering/shifts/`, `rostering/shift_types.py`, `rostering/sites.py` | `pages/manager/WeekDemandPage.tsx`, `weeks/ShiftFormModal.tsx`, `pages/manager/ShiftTypesPage.tsx`, `pages/manager/SitesPage.tsx` | `tests/test_shift.py`, `tests/test_shifts_api.py`, `tests/test_shift_changes_api.py` |
| **Scheduling (the algorithm)** | `schedule.py`, `priority.py` | `planning/scheduling.py`, `planning/priorities.py`, `planning/roster_options.py`, `planning/shortfalls.py` | `planning/scheduling.py`, `planning/priorities.py` | `weeks/RunScheduler.tsx`, `weeks/OptionCard.tsx`, `weeks/Priorities.tsx` | `tests/test_scheduler_engine.py`, `tests/test_scheduling.py`, `tests/test_scheduler_exact.py` |
| **Manual assignment** | `assignment.py` | `rostering/assignments.py`, `rostering/available.py` | `rostering/shifts/` | `weeks/AssignModal.tsx`, `weeks/Candidates.tsx` | `tests/test_assignment.py`, `tests/test_assignment_api.py` |
| **Drafts** | `draft.py` | `planning/drafts.py` | `planning/drafts.py` | `weeks/Drafts.tsx`, `weeks/DraftCard.tsx` | `tests/test_drafts.py`, `tests/test_drafts_api.py` |
| **Warnings on a roster** | none | `planning/roster_warnings.py` | `planning/scheduling.py` | `weeks/WarningsPanel.tsx` | `tests/test_roster_warnings.py` |
| **Publication** | `publication.py` | `planning/publication.py`, `messaging/roster_notices.py` | `planning/publication.py` | `pages/shared/PublishedRosterPage.tsx`, `weeks/PublicationVersions.tsx`, `pages/mine/MyShiftsPage.tsx` | `tests/test_publication_api.py`, `tests/test_publication_versions.py` |
| **Cancelling a shift** (D25) | `shift.py` | `rostering/shifts.py` | `rostering/shifts/` | `weeks/Cancellation.tsx`, `weeks/cancelText.ts` | `tests/test_shifts_api.py` |
| **Scramble shift** (D26) | `shift.py` | `rostering/scramble.py`, `rostering/available.py` | `rostering/shifts/` | `weeks/ScrambleBadge.tsx`, `weeks/ScrambleFree.tsx` | `tests/test_scramble.py` |
| **Draft shift (טיוטה)** (D41) | `shift.py` | `rostering/shifts.py`, `planning/scheduling.py` | `rostering/shifts/requests.py`, `planning/scheduling.py` | `weeks/DraftShift.tsx` | `tests/test_draft_shifts.py`, `frontend/src/weeks/draft.test.tsx` |
| **Swap request** (D28) | `swap.py` | `rostering/swaps.py`, `rostering/swap_close.py` | `rostering/swaps.py` | `pages/shared/SwapsPage.tsx`, `swaps/AskSwapModal.tsx`, `swaps/SwapBadge.tsx` | `tests/test_swaps.py`, `frontend/src/pages/shared/swaps.test.tsx` |
| **Notifications and phone push** | `jobs.py`, `push.py` | `messaging/notifications.py`, `messaging/push.py`, `jobs.py`, `messaging/reminders.py`, `devices.py` | `messaging/notifications.py`, `messaging/push.py` | `notifications/NotificationBell.tsx`, `notifications/describe.ts`, `pages/mine/NotificationsPage.tsx` | `tests/test_jobs.py`, `tests/test_push.py`, `tests/test_notices.py` |
| **Calendar and absences** | `calendar.py` | `calendar.py` | `calendar.py` | `calendar/MonthView.tsx`, `pages/shared/CalendarPage.tsx` | `tests/test_calendar.py`, `tests/test_calendar_api.py` |
| **Vehicles and kilometers** | `vehicle.py` | `vehicles.py` | `vehicles.py` | `pages/shared/VehiclesPage.tsx`, `weeks/VehicleRows.tsx` | `tests/test_vehicle.py`, `tests/test_vehicle_service.py`, `tests/test_vehicles_api.py` |
| **Audit log and security** | `audit.py`, `login_record.py` | `audit.py`, `login_records.py`, `cleanup.py` | `audit.py`, `protection.py`, `security_headers.py`, `errors.py` | `pages/manager/AuditLogPage.tsx`, `pages/manager/LoginRecordsPage.tsx`, `api/messages.ts` | `tests/test_audit.py`, `tests/test_login_records.py`, `tests/test_protection.py`, `tests/test_hacker_checklist.py`, `tests/test_access.py` |
| **A person's own agent** (D22) | `agent.py` | `agent_access.py`, `agent_actions.py`, `agent_action_kinds.py`, `agent_kind.py`, `agent_planning_kinds.py`, `agent_shift_kinds.py`, `agent_record_kinds.py`, `agent_people_kinds.py`, `agent_changes.py`, `agent_week.py`, `agent_planning.py` | `agents.py`, `agent_actions.py` | `auth/ConnectAgentPage.tsx`, `pages/mine/ConnectedAgents.tsx`, `pages/mine/ApprovalsPage.tsx` | `tests/test_agents.py`, `tests/test_agent_actions.py` |
| **Staffing suggestions** (optional, D10) | none | `app/features/staffing_suggestions/` | `app/features/staffing_suggestions/api.py` | none | `tests/features/staffing_suggestions/` |
| **Shift report as a PDF** | none (stays on the device) | none | none | `pages/mine/ShiftReportPage.tsx`, `reports/render.ts`, `reports/pdf.ts` | `frontend/src/reports/report.test.tsx` |

A file name without a folder is in the folder of its column (`app/models`, `app/services`, `app/api`, `frontend/src`, `tests`). A path that starts with `app/`, `tests/` or `frontend/` is complete.

## Where things that are not a topic live

| What | Where |
|---|---|
| Building the app, connecting every part | `app/main.py`, `app/serve.py` |
| Settings from the environment | `app/config.py` |
| Database engine and constraint naming | `app/db.py` |
| "Now" and the Israeli week | `app/local_time.py` |
| Commands a person runs on the server | `app/cli.py` |
| Made-up demonstration data | `app/demo.py` |
| Schema changes | `migrations/versions/` |
| Schema changes the previous version could not live with are refused | `tests/test_migrations_compatible.py` |
| Checking a deployed site | `scripts/smoke.py`, `tests/test_smoke.py` |
| Alert when the test site is down | `.github/workflows/staging-watch.yml`, `docs/runbook.md` |
| Moving to Google Cloud for real use | `docs/deploy-google-cloud.md` |
| Database backups and restore | `scripts/backup.py`, `tests/test_backup.py`, `docs/runbook.md` |
| The shared error format and Hebrew messages | `app/api/errors.py`, `frontend/src/api/messages.ts` |
| The typed client for the server | `frontend/src/api/client.ts`, generated `frontend/src/api/schema.d.ts` |
| The side menu and the frame after login | `frontend/src/layout/Shell.tsx`, `frontend/src/layout/menu.ts` |
| Routes | `frontend/src/routes.tsx` |
| Test helpers: rendering the app, a fake server | `frontend/src/test/render.tsx` |
| End-to-end tests in a real browser | `frontend/e2e/` |
| Brand: logo, loading animation, screen transition | `frontend/src/brand/` |
