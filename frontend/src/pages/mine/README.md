# My screens

The screens about the signed-in person's own data, for employees and managers alike. Rules are as in `../README.md`: the server decides, the screen shows. Tests sit next to the screens.

| File | What it is |
|---|---|
| `ApprovalsPage.tsx` | What the user's agents asked to do: approve or reject (D22). |
| `ConnectedAgents.tsx` | The agents this user connected (D22), on the profile screen. |
| `MyShiftsPage.tsx` | A published week with only the shifts the user is on. |
| `MyWeekPage.tsx` | "My constraints": an employee's own week, constraints and preferred days, and sending it. |
| `NotificationsPage.tsx` | The person's messages, newest first. |
| `ProfilePage.tsx` | The person's own details, password, phone notifications and connected agents. |
| `ShiftReportPage.tsx` | Writing a shift report and downloading it as a PDF: "סיום", or "סיום והורדת PDF" at once. |
