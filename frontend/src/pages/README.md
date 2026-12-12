# Pages

One file per screen, plus small helpers shared by two screens. Screens are grouped by who uses them: `manager/` holds the manager's screens; the rest are being grouped the same way, one group per PR (backlog 18). A screen reads and writes the server only through `src/api`, shows errors with `ErrorNote`, and holds no rule: the server decides, the screen shows. Routes are in `src/routes.tsx` and the menu in `src/layout/menu.ts`.

Start with `HomePage.tsx`, then `MyShiftsPage.tsx`. Tests sit next to the screens (`*.test.tsx`) and render the whole app with `openApp`. The pieces of the weekly plan are in `../weeks`.

| File | What it is |
|---|---|
| `manager/` | The general manager's screens: sign-ups, users, tools, sites, shift types, the audit log and the weekly plan with its demand and constraints. See its `README.md`. |
| `ApprovalsPage.tsx` | What the user's agents asked to do: approve or reject (D22). |
| `CalendarPage.tsx` | The calendar: managers' events, absences and shifts, month by month. |
| `ComingSoon.tsx` | A placeholder for a menu entry whose screen does not exist yet. |
| `ConnectedAgents.tsx` | The agents this user connected (D22), on the profile screen. |
| `HistoryPage.tsx` | Looking back: past published rosters, and one's own shifts. |
| `HomePage.tsx` | This week's roster, what is missing in it, and who has sent next week. |
| `MyShiftsPage.tsx` | A published week with only the shifts the user is on. |
| `MyWeekPage.tsx` | "My constraints": an employee's own week, constraints and preferred days, and sending it. |
| `NotificationsPage.tsx` | The person's messages, newest first. |
| `ProfilePage.tsx` | The person's own details, password, phone notifications and connected agents. |
| `PublishedRosterPage.tsx` | The published roster of a week, for every employee. |
| `ShiftReportPage.tsx` | Writing a shift report and downloading it as a PDF. |
| `SwapsPage.tsx` | Open requests to be replaced: ask, volunteer, and (for a manager) choose who replaces. |
| `VehiclesPage.tsx` | Vehicles and kilometer readings. |
| `certifications.ts` | The tools in use, and any the person already holds, which may since have been retired. |
| `managerShifts.ts` | Shown instead of a shift number when the person is a general manager. |
