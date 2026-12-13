# Scripts

Tools run by a person or by CI, not part of the running app. Commands and when to run them: `../docs/runbook.md`.

| File | What it is |
|---|---|
| `backup.py` | Encrypted database backups, and restoring one (D31). |
| `seed_e2e.py` | Creates the end-to-end tests' manager account without asking questions. |
| `smoke.py` | A read-only check of a deployed site, run after each release. Never writes data. |
