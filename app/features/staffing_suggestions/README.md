# Staffing suggestions

For a position nobody fills, shows the general manager who to talk to (D10, spec: "הצעות לאיוש").

- **Setting:** `SUGGESTIONS_ENABLED`, off by default. When off, the request does not exist and the screen shows nothing.
- **Built:** from the rules alone (`app/services/rostering/available.py`, shared with scramble shifts): everyone who fits (role, certification, lead flag; not deactivated, not a general manager) in two lists: free with nothing against them, people below the shifts they asked for first; then the others, each with why (constraint or absence with its reason, another shift or office work, short rest, already at the contract's shifts). It costs nothing and sends nothing outside.
- **No AI:** dropped on 2026-12-05 (D10), with the managers' guide and recording "asked: agreed / declined". There are no tables, packages or outside calls.

## Removing it

Follow "Removing an optional feature" in `docs/architecture.md`, and delete `frontend/src/weeks/Candidates.tsx` with its use in `AssignModal.tsx`.
