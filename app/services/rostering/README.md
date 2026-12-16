# Rostering

Client shifts and the people on them: creating and changing shifts, shift types and sites, manual assignment, two-tool missions, scramble shifts and swap requests.

Start with `assignments.py`, then `swaps.py` (see `docs/learning-guide.md`).

| File | What it is |
|---|---|
| `assignments.py` | Putting people into roster slots by hand. General managers only. |
| `available.py` | Who could take a position, from the rules alone. No AI. |
| `missions.py` | Two-tool missions and the shared lead. General managers only. |
| `office.py` | Office work (עובדי משרד): a day's requirements and who is put on them, by hand, never beside a shift. Managers only. |
| `scramble.py` | A scramble shift (משמרת הזנקה): one that was not in the weekly plan and came up suddenly. |
| `draft_errors.py` | The refusals about draft shifts (טיוטה), shared by `shifts.py` and the scheduler. |
| `shift_changes.py` | Changing an existing shift: details, times, tool, crew size and vehicles. |
| `shift_types.py` | Shift types: saved requirements such as "netz" that fill in a new shift. Managers only. |
| `shifts.py` | Creating, listing, cancelling and deleting shifts, and choosing vehicles. Managers only. |
| `sites.py` | Rules for sites: the places the department works from. Managers only. |
| `swap_close.py` | Closing swap requests whose position changed under them. Models only, so that the services that change the roster can call it without a circular import. |
| `swaps.py` | Swap requests (D28): a worker asks to be replaced, qualified people volunteer, and a general manager picks one. |
| `shift_inputs.py` | What may be entered for a shift and how it becomes service calls, shared by the screens and the agent tools. |
