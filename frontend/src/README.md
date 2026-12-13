# Frontend source

Screens are in `pages/` (grouped by who uses them) and the pieces of the weekly plan in `weeks/`. Everything else is small and shared. Routes are in `routes.tsx` and the side menu in `layout/menu.ts`. Server data goes only through `api/`. Tests sit next to the code (`*.test.ts(x)`) and render the whole app with `test/render.tsx`.

| File or folder | What it is |
|---|---|
| `api/` | The one way to talk to the server, and Hebrew text for every error code. |
| `auth/` | Login, sign-up, password change, the agent approval screen, and who is logged in. |
| `brand/` | The logo and its loader. |
| `calendar/` | The month view of the calendar. |
| `layout/` | The frame around every screen, the side menu and small pieces shared by forms. |
| `lib/` | Date helpers (Israel time) and leaving the app. |
| `notifications/` | The bell, phone push, and one Hebrew sentence for each kind of message. |
| `pages/` | One file per screen, in `manager/`, `mine/` and `shared/`. |
| `reports/` | The shift report: fields, layout, and the PDF drawn on the device. |
| `swaps/` | Asking to be replaced on a shift. |
| `test/` | Test setup: rendering the whole app, and browser features jsdom lacks. |
| `weeks/` | The weekly plan: roster, shift forms, scheduler options, drafts, priorities, warnings. |
| `App.tsx` | The router and the server-data cache, around `Providers`. |
| `Providers.tsx` | Right to left, the theme and the server-data cache. Also used by the tests. |
| `main.tsx` | Starts the app in the browser. |
| `routes.tsx` | Every address and the screen it opens. |
| `theme.ts` | Colors, fonts and other visual tokens. |
