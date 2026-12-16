# Open issues (סוגיות פתוחות)

Things the owner has not decided yet, or that wait for something outside the code. Nothing here blocks the app; each line says what the app does today. When an item is decided, move its result to `spec.md` or `decisions.md` and delete it here.

## Needs a decision from the owner

| Issue | What the app does today | Notes |
|---|---|---|
| **How office staff are chosen** (עובדי משרד) | A manager places people by hand, from the weekly plan, after the shifts are assigned. The picker lists every active person; the server refuses someone of the wrong role. | Left open on purpose: for now a manager only assigns shifts and fills the office posts on top of that. Ideas to discuss later: narrow the picker to the role, suggest people who have no shift that day, spread office days fairly. |
| **Do office hours count toward the shifts a worker asked for?** | No. Office work blocks overlap and keeps 12 hours of rest, but is not counted. | One line in `as_people` (`app/services/planning/scheduling.py`) changes it. See D39. |
| **Office posts for workers** | Workers do not see them, neither in "המשמרות שלי" nor in the published roster. | Needs the choice above first, then a decision on publishing them with the week. |
| **Logbook tabs** (ספר מטוס) | "היסטוריה", "מפרטים" and "כשירות רכיבים" say "פיצ׳ר להמשך". The vehicles list is only on its own screen. | What each tab holds for one aircraft is not decided. |
| **Unusual event** (אירוע חריג) and the recap's faults section | The recap shows "פיצ׳ר להמשך" for faults. | The fields of an unusual event are not decided. |

## Waits for the organization

| Issue | What the app does today | Notes |
|---|---|---|
| **Approval to store flight data on the server** (D36, D16) | Sorties are stored with the names of the crew and the times they flew, kept two years with the shift. Fine for made-up data. | Before real staff use it, the organization must approve it. `approval-pack.he.md` lists it. Owner: "we will approve it later". |

## Planned, not started

- **Outside projects** (פרויקטי חוץ): the department sometimes lends workers to other departments. Not built. To decide: does a loan block scheduling like an absence, does it count toward the shifts a worker asked for, and does it show in the weekly recap.

- The support area with the error log.
- Importing history.
