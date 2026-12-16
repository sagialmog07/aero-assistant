# Shared screens

Screens that managers and employees both open, and the small helpers used by screens of more than one group. Rules are as in `../README.md`: the server decides, the screen shows. Tests sit next to the screens.

| File | What it is |
|---|---|
| `SortieForm.tsx`          | The sortie record form (new flight or a correction), used by the sorties screen and by the logbook's "עריכה". |
| `AircraftGroups.tsx`      | Aircraft grouped by type ("מטוסי 2C"): the type's drawing, dark-gray outline or red when not serviceable, tail number, "תקין"/"לא שמיש"; each links to its logbook. Shared by the aircraft and management screens. |
| `AircraftPage.tsx`        | The aircraft in use, grouped by type (`AircraftGroups`). |
| `AircraftLogbook.tsx`     | One aircraft's logbook (ספר מטוס): tabs, and the flights tab laid out like the paper book, four flights a page, each with an edit button; the other tabs say "פיצ׳ר להמשך". |
| `CalendarPage.tsx` | The calendar: managers' events, absences and shifts, month by month. |
| `ComingSoon.tsx` | A placeholder for a menu entry whose screen does not exist yet. |
| `HistoryPage.tsx` | Looking back: past published rosters, and one's own shifts. |
| `TodayBoard.tsx` | Today only, large, at the top of the home screen: each shift with all its details, lodging included, and each office post as a card built like a shift's. |
| `WeekNotes.tsx` | "דגשים לשבוע" under today on the home screen: a manager writes and saves them, everyone else reads them as text. |
| `HomePage.tsx` | This week's roster, what is missing in it, and who has sent next week. |
| `IncidentPage.tsx`        | "אירוע חריג": a placeholder, "feature to come", until it is planned.                   |
| `PublishedRosterPage.tsx` | The published roster of a week, for every employee. |
| `SortiesPage.tsx`         | Sortie records (תיעודי גיחה): the form with its starting values, and the latest flights with edit and delete; pressing one opens all its details. |
| `SwapsPage.tsx` | Open requests to be replaced: ask, volunteer, and (for a manager) choose who replaces. |
| `VehiclesPage.tsx` | Vehicles and kilometer readings. |
| `certifications.ts` | The tools in use, and any the person already holds, which may since have been retired. |
| `managerShifts.ts` | Shown instead of a shift number when the person is a general manager. |
