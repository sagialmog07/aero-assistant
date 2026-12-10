# Pages

One file per screen, plus small helpers shared by two screens. A screen reads and writes the server only through `src/api`, shows errors with `ErrorNote`, and holds no rule: the server decides, the screen shows. Routes are in `src/routes.tsx` and the menu in `src/layout/menu.ts`.

Start with `HomePage.tsx`, then `MyShiftsPage.tsx`. Tests sit next to the screens (`*.test.tsx`) and render the whole app with `openApp`. The pieces of the weekly plan are in `../weeks`.

| File | What it is |
|---|---|
| `ApprovalsPage.tsx` | What the user's agents asked to do: approve or reject (D22). |
| `AuditLogPage.tsx` | The security audit log, with one Hebrew label for every action in `app/services/audit.py`. |
| `CalendarPage.tsx` | The calendar: managers' events, absences and shifts, month by month. |
| `CertificationBoxes.tsx` | A checkbox for each tool: may this person fly it in this job role. |
| `ComingSoon.tsx` | A placeholder for a menu entry whose screen does not exist yet. |
| `ConnectedAgents.tsx` | The agents this user connected (D22), on the profile screen. |
| `EmployeeConstraintsPage.tsx` | One employee's constraints, as a manager sees and edits them. |
| `HistoryPage.tsx` | Looking back: past published rosters, and one's own shifts. |
| `HomePage.tsx` | This week's roster, what is missing in it, and who has sent next week. |
| `MyShiftsPage.tsx` | A published week with only the shifts the user is on. |
| `MyWeekPage.tsx` | "My constraints": an employee's own week, constraints and preferred days, and sending it. |
| `NotificationsPage.tsx` | The person's messages, newest first. |
| `ProfilePage.tsx` | The person's own details, password, phone notifications and connected agents. |
| `PublishedRosterPage.tsx` | The published roster of a week, for every employee. |
| `ShiftReportPage.tsx` | Writing a shift report and downloading it as a PDF. |
| `ShiftTypesPage.tsx` | Shift types such as "netz": the manager's list and form. |
| `SignupsPage.tsx` | Sign-ups waiting for a general manager's approval. |
| `SitesPage.tsx` | Sites and their default times: the manager's list and form. |
| `SwapsPage.tsx` | Open requests to be replaced: ask, volunteer, and (for a manager) choose who replaces. |
| `ToolPeopleModal.tsx` | Everyone who works here, to mark who may fly this tool. |
| `ToolsPage.tsx` | Tools and their colors: the manager's list and form. |
| `UsersPage.tsx` | Everyone who works here: a manager's list, with block, deactivate and edit. |
| `VehiclesPage.tsx` | Vehicles and kilometer readings. |
| `WeekConstraintsPage.tsx` | The manager's view of a week's constraints: who sent, who blocks what. |
| `WeekDemandPage.tsx` | The client shifts of a week: create and change them. |
| `WeekPlanPage.tsx` | The weekly plan: roster, scheduler runs, drafts, warnings and publishing. The manager's main screen. |
| `certifications.ts` | The tools in use, and any the person already holds, which may since have been retired. |
| `managerShifts.ts` | Shown instead of a shift number when the person is a general manager. |
| `EmployeeFields.tsx` | Roles, certifications, license, shifts and system role: the sign-up approval and the user editor. |
