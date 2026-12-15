# API: rostering

HTTP for shifts, sites, shift types and swaps. The rules are in `app/services/`.

| File | What it is |
|---|---|
| `shifts/` | Client shifts and who is on them. General managers only. Its files are listed in `shifts/README.md`. |
| `shift_types.py` | Shift types, such as "netz": the manager's sidebar screen. General managers only. |
| `sites.py` | Sites and their default times: the manager's sidebar screen. General managers only. |
| `office.py` | Office work: requirements per week and the people on them. General managers only. |
| `swaps.py` | Swap requests (D28): ask to be replaced, volunteer, and the manager's approval. |
