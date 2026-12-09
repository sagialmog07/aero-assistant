# Scheduler

The scheduling algorithm on plain data: dataclasses in, dataclasses out. It imports nothing else from `app`, so it is tested without a database.

The app uses `exact.py` (D30): it fills as many positions as possible, then as many shifts with their shift manager, technical lead and drivers, then shares shifts evenly near what people asked for, and only then looks at wishes. The greedy runs first, as its starting point and fallback. Start with `rules.py`, then `exact.py`.

| File | What it is |
|---|---|
| `exact.py` | The weekly roster solved exactly with OR-Tools CP-SAT: what the app uses (D30). |
| `greedy.py` | Greedy scheduling with a priority queue: the hardest position first (D2). |
| `priorities.py` | The coordinator's weekly priorities, as step 2 of the order of choice (D17, D18). |
| `problem.py` | What the scheduler is given and what it returns. Plain values only. |
| `repair.py` | Repair after the greedy: augmenting paths fill missing positions (D2, slice 13). |
| `rules.py` | The hard rules about one person and one position, shared by the scheduler and by a manager's manual assignment (`app/services/rostering/assignments.py`), so the two cannot… |
