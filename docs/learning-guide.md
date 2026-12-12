# Learning guide

How to read this code from zero, in about an hour, and explain it afterwards. It points at files and does not repeat them: the files explain themselves, and `architecture.md` says where code goes.

## 1. What the system does (10 minutes)

A coordinator enters the client's shifts. Employees say when they cannot work. The system builds a weekly roster, the coordinator fixes it by hand and publishes it, and employees see it. Read the first page of `spec.md` and the glossary in `CLAUDE.md`. Two terms that are easy to confuse: a **manager** (general manager) may change the system, a **shift manager** is only a field role of an operator.

## 2. The shape of the code (10 minutes)

Read `architecture.md`, the "Layers" table and "One request, start to finish". The whole idea in one line:

```
request (api) -> rule (services) -> table (models) -> database
```

- `app/models` says what is stored, and what the database refuses by itself.
- `app/services` says what is allowed. Services check permissions, **flush and never commit**.
- `app/api` is only HTTP: it maps a service's exceptions to error codes and commits once.
- `app/scheduler` is the algorithm, on plain data, with no database.
- `frontend/src` shows it. The screens hold no rules: the server decides, the screen shows.

`tests/test_architecture.py` fails when an import breaks these rules, so the picture above stays true.

## 3. Follow one feature through every layer (25 minutes)

The swap request ("I cannot make my shift, can someone take it?") is small and uses most of the ideas. Open the files in this order:

1. `app/models/swap.py`: two tables. Look for the partial unique index `uq_swap_request_one_open`: the database allows one open request per position, so two clicks cannot create two.
2. `app/services/rostering/swaps.py`:
   - `ask`: the checks (your own position, published, not started), then it saves and tells the qualified people with `notifications.notify`.
   - `volunteer`: the server checks that the volunteer really qualifies, whatever the screen showed.
   - `approve`: a manager picks one volunteer. It locks the request row, takes the old person off and puts the new one on through `assignments.assign`, so every rule of a manual assignment applies again.
3. `app/api/rostering/swaps.py`: `ask_for_swap` calls the service, maps its exceptions (`_REFUSALS`) to codes such as `swap_already_open`, and commits.
4. `frontend/src/api/messages.ts` and `frontend/src/notifications/describe.ts`: the Hebrew for each code and for each notification. The server never sends Hebrew.
5. `frontend/src/pages/shared/SwapsPage.tsx`, `frontend/src/swaps/AskSwapModal.tsx`: the screens.
6. `tests/test_swaps.py` and `frontend/src/pages/shared/swaps.test.tsx`: what must stay true, written as examples.

Then ask yourself the questions an interviewer would:

- Why does `approve` lock the request row? (Two managers approving at once: the second gets 409 `swap_closed`.)
- Why does the server check a volunteer again? (The screen can lie; only the server is trusted.)
- Why do services not commit? (One request may call several services, and they must succeed or fail together.)

## 4. The three ideas worth understanding well (10 minutes)

| Idea | Read | One sentence |
|---|---|---|
| The database enforces the rules too | `app/models/assignment.py` | An exclusion constraint rejects two overlapping assignments, even if the code has a bug |
| Stale writes and concurrency | `docs/architecture.md` "Stale writes", `tests/test_stale_writes.py` | A `version` column makes the second of two edits fail with 409 instead of silently winning |
| Hard against soft rules in the scheduler | `app/scheduler/rules.py`, `app/scheduler/exact.py`, `decisions.md` D30 | Hard rules are never broken: a position that cannot be filled stays empty and is shown as missing |

## 5. Habits of this repository

- **Plan first, then small PRs.** Each PR is one slice with its tests and docs.
- **A test for every rule,** especially permission rules: `tests/test_access.py` lists every request, so a new one cannot skip the question of who may call it.
- **Every module starts with a docstring,** and comments say why, not what.
- **Messages for people are text with a code,** never a reason: a notification never says why someone was left out.
- **Decisions are written down** in `decisions.md` with a number (D28), and code and docs refer to them.

## 6. Finding your way back

- `feature-map.md`: the files of each topic, in reading order.
- The `README.md` in each big folder: one line for every file.
- `backlog.md`: what is done and what is next.
- `runbook.md`: how to deploy, release, roll back and restore.
- `security-checklist.md`: what an attacker tries first, and the test that stops it.

## 7. Running it

The commands are in `CLAUDE.md` and the top-level `README.md`. For a first look with made-up data: `uv run python -m app.cli demo-data` on an empty database, then log in as the manager and click through "תכנון שבועי".
