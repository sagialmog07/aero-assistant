# Pages

One file per screen, plus small helpers shared by two screens. Screens are grouped by who uses them: `manager/` holds the manager's screens and `mine/` the person's own; the rest are being grouped the same way, one group per PR (backlog 18). A screen reads and writes the server only through `src/api`, shows errors with `ErrorNote`, and holds no rule: the server decides, the screen shows. Routes are in `src/routes.tsx` and the menu in `src/layout/menu.ts`.

Start with `HomePage.tsx`, then `MyShiftsPage.tsx`. Tests sit next to the screens (`*.test.tsx`) and render the whole app with `openApp`. The pieces of the weekly plan are in `../weeks`.

| File | What it is |
|---|---|
| `mine/` | The signed-in person's own screens: their week, their shifts, messages, profile, agents' approvals and the shift report. See its `README.md`. |
| `manager/` | The general manager's screens: sign-ups, users, tools, sites, shift types, the audit log and the weekly plan with its demand and constraints. See its `README.md`. |
| `CalendarPage.tsx` | The calendar: managers' events, absences and shifts, month by month. |
| `ComingSoon.tsx` | A placeholder for a menu entry whose screen does not exist yet. |
| `HistoryPage.tsx` | Looking back: past published rosters, and one's own shifts. |
| `HomePage.tsx` | This week's roster, what is missing in it, and who has sent next week. |
| `PublishedRosterPage.tsx` | The published roster of a week, for every employee. |
| `SwapsPage.tsx` | Open requests to be replaced: ask, volunteer, and (for a manager) choose who replaces. |
| `VehiclesPage.tsx` | Vehicles and kilometer readings. |
| `certifications.ts` | The tools in use, and any the person already holds, which may since have been retired. |
| `managerShifts.ts` | Shown instead of a shift number when the person is a general manager. |
