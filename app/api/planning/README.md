# API: planning

HTTP for the week: availability, priorities, running the scheduler, drafts and publication. The rules are in `app/services/`.

| File | What it is |
|---|---|
| `scheduling.py` | Running the scheduler, and the warnings about a week's roster. General managers only. |
| `drafts.py` | Saved rosters (D23): save, list, compare, apply and delete. General managers only. |
| `priorities.py` | The coordinator's weekly priorities (D18). General managers only. |
| `publication.py` | Roster publication: publish a week and let employees read the published roster. |
| `week_notes.py` | `GET /weeks/{week_start}/notes` for everyone signed in, `PUT` for managers with `version`: the week's notes (דגשים לשבוע). |
| `today.py` | `GET /today`: today's shifts and office work for the home screen; a worker only once the week is published. |
| `recap.py` | `GET /weeks/{week_start}/recap`: the numbers of the managers' weekly summary. |
| `availability.py` | An employee's week: constraints and preferred days (the "my constraints" screen). |
