# Pages

One file per screen, plus small helpers shared by two screens. Screens are grouped by who uses them: `manager/` holds the manager's screens `mine/` the person's own, and `shared/` what both use. Every screen is in one of the three groups (backlog 18). A screen reads and writes the server only through `src/api`, shows errors with `ErrorNote`, and holds no rule: the server decides, the screen shows. Routes are in `src/routes.tsx` and the menu in `src/layout/menu.ts`.

Start with `HomePage.tsx`, then `MyShiftsPage.tsx`. Tests sit next to the screens (`*.test.tsx`) and render the whole app with `openApp`. The pieces of the weekly plan are in `../weeks`.

| File | What it is |
|---|---|
| `shared/` | Screens and helpers both kinds of user reach: home, calendar, published roster, history, swaps, vehicles, and the tool and shift-number helpers. See its `README.md`. |
| `mine/` | The signed-in person's own screens: their week, their shifts, messages, profile, agents' approvals and the shift report. See its `README.md`. |
| `manager/` | The general manager's screens: sign-ups, users, tools, sites, shift types, the audit log and the weekly plan with its demand and constraints. See its `README.md`. |
