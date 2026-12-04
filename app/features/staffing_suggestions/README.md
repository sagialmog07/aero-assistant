# Staffing suggestions

For a position nobody fills, shows the general manager who to talk to (D10, spec: "הצעות לאיוש").

- **Setting:** `SUGGESTIONS_ENABLED`, off by default. When off, the request does not exist and the screen shows nothing.
- **Built:** the list from the rules alone (`candidates.py`): qualified, free, not deactivated, not a general manager; people below the shifts they asked for first. It costs nothing and sends nothing outside.
- **Not built yet:** recording "asked: agreed / declined", the managers' guide, and rating overlapping constraints with AI. Until then there are no tables, packages or outside calls.

## Removing it

Follow "Removing an optional feature" in `docs/architecture.md`, and delete `frontend/src/weeks/Candidates.tsx` with its use in `AssignModal.tsx`.
