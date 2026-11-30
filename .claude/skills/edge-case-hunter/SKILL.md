---
name: edge-case-hunter
description: Use when writing, reviewing or hardening tests for a code project, or when asked to find edge cases, boundary conditions, failure modes or holes in a test suite.
---

# Edge Case Hunter

Find the inputs and states that break code, prove each one with a test that fails first, and report what is covered and what is not.

Two rules sit above everything else:
1. **Every test names the break it catches.** If you can't say which wrong production change would make the test fail, the test is worthless.
2. **If you never watched it fail, you don't know it works.** Every new edge-case test runs red before it goes green, or gets temporarily broken on purpose to prove it can fail.

## Workflow

Work through these phases in order. Don't skip to writing tests.

### Phase 1 - Map the attack surface
Read the code (and the spec or README if there is one) and list:
- **Entry points**: public functions, API routes, CLI commands, jobs, event handlers
- **Inputs**: every parameter, request field, file, env var and DB row the entry point reads
- **State**: what is stored, cached or shared between calls (DB, globals, sessions, files)
- **External calls**: DB, HTTP, LLM/embedding APIs, filesystem, clock, randomness
- **Business rules**: limits and invariants the domain imposes (max shifts per week, required rest, article count, etc.). Ask the user if they aren't written down; these produce the most valuable edge cases.

### Phase 2 - Enumerate edge cases by category
For each input or operation, walk the categories that apply:

| Category | Trigger in code | Cases to try |
|---|---|---|
| Boundary | any number, size, index, length | below min, min, min+1, typical, max-1, max, max+1; 0, 1, -1 |
| Empty / missing | any collection, string, optional field | `None`, `""`, `[]`, `{}`, missing key, whitespace-only |
| Type / format | any external input | wrong type, malformed JSON, bad date string, NaN, inf, huge ints, floats where ints expected |
| Text | any string | Unicode, emoji, RTL text, mixed RTL+LTR, combining marks, leading/trailing spaces, very long strings, SQL/HTML metacharacters |
| Time | any date, datetime, duration | midnight crossing, month/year end, Feb 29, DST transitions, naive vs aware datetimes, timezones, zero-length and negative intervals, start == end |
| Collections | any list/dict/iteration | single element, duplicates, unsorted input, all-identical items, very large input |
| State | anything stateful | uninitialized, called twice (idempotency), out-of-order calls, stale data, partial failure mid-write |
| Concurrency | shared state, DB writes | two requests racing for the same resource, lost updates, unique-constraint collisions |
| External failure | any I/O or remote call | timeout, connection error, 4xx/5xx, empty response, malformed response, rate limit, retry exhaustion |
| Permissions | any auth-gated path | unauthenticated, wrong role, expired token, accessing another user's resource |
| Infeasible / degenerate | solvers, search, optimizers | no valid solution exists, exactly one solution, many ties, contradictory constraints |

Then check **combinations**: the nastiest bugs hide where two edges meet (an empty list *and* a timezone boundary; a max-length Hebrew string *and* a DB column limit).

### Phase 3 - Prioritize
Tag every case before writing anything:
- **Must**: could crash, corrupt data, violate a hard business rule, or leak data
- **Should**: likely to happen in real use
- **Could**: unlikely but high impact
- **Won't**: theoretical, negligible risk. List these anyway so the user sees they were considered.

Present the prioritized list as a coverage matrix (inputs as rows, categories as columns, mark covered / missing / N/A) and confirm scope with the user if the list is long.

### Phase 4 - Write tests, red first
For each Must and Should case:
1. Before writing the test body, write one line: *"This fails if ___."* If you can't fill the blank, redesign the test around observable behavior.
2. Write the smallest test for one behavior. Name it after the behavior: `test_rejects_shift_overlapping_rest_period`, not `test_edge_3`.
3. Run it and watch it fail for the *right reason* (an assertion, not an import error or typo). If it passes immediately, either the code already handles it (keep the test, and temporarily break the code to confirm the test catches it) or the test is testing nothing.
4. Fix the code minimally, re-run, and confirm green.

Test-writing rules:
- **Literal expectations.** Hand-derive expected values. Never compute the expected value with the code under test or its helpers.
- **Don't assert on mocks.** Mock only slow or external things (network, LLM APIs, clock), keep the logic real, and assert real outputs.
- **Mocks mirror reality.** Fake responses carry the full real structure, including the error and malformed variants, each as its own fixture.
- **No change detectors.** Don't assert on constants or exact message wording. Assert the behavior that depends on them.
- **Table-driven where cases share a shape**: `pytest.mark.parametrize` with readable `ids=`.

### Phase 5 - Go beyond hand-picked cases
Use these when the code has rules or invariants that hold for *all* inputs:
- **Property-based tests** (Python: `hypothesis`): state an invariant and let the tool generate and shrink counterexamples. Good invariants:
  - output always satisfies the hard constraints
  - round-trip (`parse(format(x)) == x`)
  - idempotency (`f(f(x)) == f(x)`)
  - order independence (shuffled input gives an equivalent result)
  - monotonicity (adding resources never makes a feasible problem infeasible)
  - agreement with a reference implementation (greedy result never beats the exact optimum)
- **Mutation sanity check**: for the most important functions, flip a `<` to `<=`, drop a condition, or return early, then re-run. If the suite stays green, there's a hole. Use `mutmut` for a systematic pass if the project is small enough.
- **Fuzz external inputs**: feed random or malformed payloads to API routes and confirm you get clean 4xx errors, never 500s.

### Phase 6 - Verify and report
- Run the **whole** project test suite, not just the new file. Report every failure by name, including ones you didn't cause.
- Run coverage (`pytest --cov --cov-branch`) and look at *uncovered branches* in the code you touched. That's where the missing edge cases are. Treat the percentage as a hint, not the goal.
- Finish with a short report:
  - bugs found (input, expected vs. actual, fix applied or not)
  - the coverage matrix after the work
  - Could/Won't cases deliberately left untested
  - what remains risky

## Domain packs
Apply the pack that matches the project on top of the general categories.

### Scheduling, rostering and constraint solvers
- No feasible schedule exists: the code must say so clearly, not return a partial schedule silently or loop forever
- Exactly enough staff vs. one person short
- Person with zero availability; an employee who did not submit availability; person available for everything; all people identical (tie-breaking must be reproducible: the same stored seed gives the same roster)
- Shifts crossing midnight, week boundaries and DST changes; back-to-back shifts at the minimum rest limit, at limit-1 minute and limit+1 minute
- Overlapping shifts for the same person; the same person assigned twice to one shift
- Qualification constraints: a shift needing a role nobody holds
- Max-hours and max-consecutive-days at the limit, over it, and spanning the period boundary (Sunday to Monday, month end)
- Re-running the scheduler on the same input and seed gives the same output; two overlapping runs are blocked (advisory lock)
- A hard rule is never broken to fill a slot: an unfillable slot stays empty and is marked missing
- Greedy vs. exact solver (e.g. CP-SAT): on small random instances, assert the greedy result is always valid and never scores better than the optimum; log the gap
- Property test: for any generated roster input, every assignment respects every hard constraint

### FastAPI / SQLAlchemy / PostgreSQL
- Missing, extra, wrong-type and null fields in request bodies (expect 422, never 500)
- Pagination: page 0, negative page, page past the end, huge page size
- IDs that don't exist, belong to another user, or are malformed
- Unique and foreign-key violations surface as clean 409/404, not stack traces
- Transaction rollback on mid-operation failure leaves no partial rows
- Naive vs. timezone-aware datetimes round-tripping through Postgres `timestamptz`
- String length vs. column limits, especially multi-byte (Hebrew) text
- Concurrent updates to the same row: a stale `version` must return 409 (optimistic locking)
- Overlapping assignments are rejected by the database itself (exclusion constraint), not only by app code
- Authorization: every endpoint checks role and ownership; an employee can never read another employee's constraints or an unpublished roster
- Use a real Postgres (test container or a disposable DB) for DB tests. SQLite hides real constraint and timezone behavior.

### Hebrew text, retrieval and LLM (RAG) pipelines
- Hebrew with niqqud vs. without; final letters (ך ם ן ף ץ); geresh/gershayim (צ׳, ת״א); maqaf (־) vs. hyphen
- Prefix letters (ו, ה, ב, כ, ל, מ, ש): prefix stripping must not destroy short words or proper nouns (e.g. a word that genuinely starts with ב)
- Mixed Hebrew + English + digits in one query; numbers and dates inside Hebrew text
- Empty query, whitespace-only query, query of only stopwords, extremely long query
- Query with zero relevant documents: the system should say "not found", not hallucinate. Also test a query whose answer is in a chunk boundary.
- Duplicate or near-duplicate documents; a document of a single sentence; an empty document
- Retrieval eval: lock a small golden set of query -> expected document pairs with literal IDs, and assert recall@k does not drop below a threshold
- LLM calls: mock the client at the network boundary with full real response shapes (including refusals, empty content, truncated output and API errors); make grounding checks deterministic where possible
- Prompt injection inside a retrieved document must not change system behavior

## Anti-patterns to flag in existing suites
- Happy-path-only tests
- Tests that passed the first time they ran and were never seen failing
- Expected values computed by the code under test
- Assertions on mocks instead of results
- Broad `except Exception: pass` or swallowed errors with no test proving the error path
- External calls with no timeout and no test for one
- Retries with no idempotency test
- One giant test checking ten things (`test_x_and_y_and_z`): split it
- Testing framework behavior (that FastAPI routes a request) instead of your contract
