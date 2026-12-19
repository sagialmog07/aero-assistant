# Manager screens

The screens only a general manager reaches, and the pieces used by them alone. Rules are as in `../README.md`: the server decides, the screen shows. Tests sit next to the screens.

| File | What it is |
|---|---|
| `AircraftAdminPage.tsx`       | "ניהול מטוסים": the aircraft by tail number and type, add, rename, retire, restore.                           |
| `ToolsAndSitesPage.tsx` | "הגדרת כלים ואתרים": the tools and sites lists as two tabs of one page; `/tools` and `/sites` redirect here. |
| `LoginRecordsPage.tsx` | The record of logins (D16): who, when and how each attempt ended. |
| `WeekRecapPage.tsx` | The weekly recap (סיכום שבועי): a banner, five number tiles, three donuts, cancellations and scrambles, rooms, top three lists, office work, and "הורד כ-PDF" (the browser's print, with `recap.css`). |
| `AuditLogPage.tsx` | The security audit log, with one Hebrew label for every action in `app/services/audit.py`. |
| `CertificationBoxes.tsx` | A checkbox for each tool: may this person fly it in this job role. |
| `EmployeeConstraintsPage.tsx` | One employee's constraints, as a manager sees and edits them. |
| `ShiftTypesPage.tsx` | Shift types such as "netz": the manager's list and form. |
| `SignupsPage.tsx` | Sign-ups waiting for a general manager's approval. |
| `SitesPage.tsx` | Sites and their default times: the manager's list and form. |
| `ToolPeopleModal.tsx` | Everyone who works here, to mark who may fly this tool. |
| `ToolsPage.tsx` | Tools and their colors: the manager's list and form. |
| `UsersPage.tsx` | Everyone who works here: a manager's list, with block, deactivate and edit. |
| `WeekConstraintsPage.tsx` | The manager's view of a week's constraints: who sent, who blocks what. |
| `WeekDemandPage.tsx` | The client shifts of the current or the next week (from the address): create and change them. |
| `WeekPlanPage.tsx` | The weekly plan: roster, scheduler runs, drafts, warnings and publishing. The manager's main screen. |
| `EmployeeFields.tsx` | Roles, certifications, license, shifts and system role: the sign-up approval and the user editor. |
