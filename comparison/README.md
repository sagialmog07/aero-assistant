# Comparison

Runs the app's exact solver (OR-Tools CP-SAT) and the greedy it replaced on the same made-up weeks and prints the table in the root `README.md` (D24, D30). It lives outside `app/` on purpose: the production image is built without the development dependencies, and a test keeps `app/` from importing this folder.

Run it with `uv run python -m comparison.run`. Add `--csv PATH` to also write one row per week and solver, and to print (to stderr) how often CP-SAT proved its answer and how far the greedy was behind it on empty positions. `status` is `OPTIMAL` when the stages the app proves all ended optimal; the later wish stages are not counted.

| File | What it is |
|---|---|
| `known.py` | Weeks whose best answer is known without a solver, and how often each solver reaches it: `uv run python -m comparison.known`. |
| `measures.py` | What a roster achieves, worked out from the problem and the result alone, so both solvers are measured by one piece of code. |
| `run.py` | Runs both solvers on the same weeks and prints a Markdown table. |
| `weeks.py` | The made-up weeks. The same seed always gives the same week. |
