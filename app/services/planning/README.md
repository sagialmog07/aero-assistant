# Planning

What goes into a week and how it is planned and published: constraints, deadlines, running the scheduler, drafts, warnings and publication. See `../README.md` for the rules every service follows.

| File | What it is |
|---|---|
| `constraints.py` | Rules for constraints and day preferences. |
| `drafts.py` | Rosters saved under a name, to compare and apply later (D23). General managers only. |
| `limiting_employees.py` | Whose constraints limit staffing most in a week, for the managers' constraints screen. |
| `needed_days.py` | How hard each day of a week is to staff, shown to employees while they fill in the week, so that they leave the hard days open or mark them as preferred (D17). |
| `open_days.py` | The "open days" figure: days of a week with no constraint or absence at all. |
| `priorities.py` | The coordinator's weekly priorities: adding, removing, and whether each is met (D18). |
| `publication.py` | Roster publication: marking a week's roster as visible to employees. |
| `roster_options.py` | Up to three rosters for a week, compared, and applying one of them. |
| `roster_warnings.py` | Warnings about a week's roster, for the manager. None of them blocks anything. |
| `scheduling.py` | Running the scheduler on a week: read the database, solve, save. |
| `shortfalls.py` | People below their contract in a week, why, and a manager's approval of each (D17). |
| `week_notes.py` | A manager's notes for a week (דגשים לשבוע): reading, and replacing them with optimistic locking. No audit row. |
| `today.py` | Today for the home screen: the day's shifts by report time and its office posts with names. |
| `recap.py` | The weekly recap (סיכום שבועי): shifts that went out, flight hours, cancellations, scrambles, rooms, top lists and office work of a week. A read for managers (D40). |
| `submissions.py` | Weekly submission: deadlines, "send", and what counts for each employee. |
| `weeks.py` | Which weeks an employee may still edit. |
| `week_inputs.py` | What may be entered into a week and how long it may be, shared by the screens and the agent tools. |
