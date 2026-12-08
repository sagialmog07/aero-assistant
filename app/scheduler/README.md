# Scheduler

The scheduling algorithm on plain data: dataclasses in, dataclasses out. It imports nothing else from `app`, so it is tested without a database and the CP-SAT comparison (`comparison/`) can share its input. The order is: the hardest position first (greedy), then a repair step that fills what is still missing (D2).

| File | What it is |
|---|---|
| `greedy.py` | Greedy scheduling with a priority queue: the hardest position first (D2). |
| `priorities.py` | The coordinator's weekly priorities, as step 2 of the order of choice (D17, D18). |
| `problem.py` | What the scheduler is given and what it returns. Plain values only. |
| `repair.py` | Repair after the greedy: augmenting paths fill missing positions (D2, slice 13). |
| `rules.py` | The hard rules about one person and one position, shared by the scheduler and by a manager's manual assignment (`app/services/rostering/assignments.py`), so the two cannot… |
