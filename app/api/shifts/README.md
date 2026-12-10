# Shift requests

HTTP for client shifts, for general managers. The rules are in `app/services/rostering/`.

| File | What it is |
|---|---|
| `requests.py` | Creating, listing, changing, cancelling, hiding and deleting shifts, their vehicles, and who is free for a scramble shift. |
| `positions.py` | Putting a person on a position and taking them off, a shared lead, and two-tool missions. |
| `shapes.py` | What the requests answer with, built from the database rows. Publication and swaps use it too. |
| `common.py` | Finding the shift, and turning a refused assignment into an error code. Swaps use it too. |
