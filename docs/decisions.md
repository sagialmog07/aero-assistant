# Decisions

Short decision records. Each one states what was decided, why, and what it rules out. New decisions are appended; a changed decision gets a new entry that supersedes the old one.

## D1. Database: PostgreSQL on Neon

**Decided:** 2026-11-26

- Managed PostgreSQL on **Neon**. Local development and tests use Postgres in Docker Compose.
- **Why Postgres:** exclusion constraints on time ranges let the database itself reject overlapping assignments, which backs up the scheduler's correctness even if application code has a bug. It also gives transactions and advisory locks for the concurrency requirements.
- **Why Neon over Supabase:** plain managed Postgres. Authentication, authorization and API logic stay in our own code, which is the part this project is meant to demonstrate. Supabase would bring its own auth and row-level security layer.
- **Rules out:** relying on a vendor's built-in auth.

## D2. Scheduling algorithm: two layers

**Decided:** 2026-11-26

1. **Greedy heuristic with a priority queue (heap), written by us.** The hardest-to-fill slots are filled first (most-constrained-variable heuristic). Fast and explainable.
2. **OR-Tools CP-SAT** as an optimizer for comparison.

Both run on the same input and are compared on: number of missing slots, how many preferences were honored, and run time. The comparison is a deliverable of the project (a table or chart in the README).

- The problem is a variant of the nurse rostering problem, which is NP-hard in general.
- Tie-breaking is random with a stored seed, so every run is reproducible.
- An LLM is **not** used as the scheduler: it cannot guarantee hard constraints. Possible later use: parsing free-text constraints and explaining assignments, always validated by the solver.

## D3. Application format: PWA

**Decided:** 2026-11-26

- A React web app, installable on a phone as a **PWA**. One codebase, no app-store process.
- If a store release is wanted later, wrap it with Capacitor. Not part of the MVP.
- UI is designed in Google Stitch and exported as React; exported code is cleaned up and made RTL by hand.

## D4. Concurrency approach

**Decided:** 2026-11-26

- **Optimistic locking** with a `version` column on editable records; a stale write returns 409 Conflict and the UI asks the user to refresh.
- **Database constraints** (unique, foreign key, exclusion) as the last line of defense.
- **Advisory lock** around "run scheduler" so two runs cannot overlap.
- The scheduler runs as a background job; the UI shows progress.

## D5. Security baseline

**Decided:** 2026-11-26

- Passwords hashed with Argon2; rate limiting on login.
- JWT in an `httpOnly` cookie, short expiry plus refresh.
- Role-based access control enforced on the server, with tests for cross-user access.
- Audit log for manual edits to the roster.
- Secrets only in environment variables; HTTPS everywhere.
- Reasons for constraints (for example "wedding") are personal data: visible only to the coordinator and the employee who wrote them.

## Open questions

Tracked in section 4 of `docs/spec.md`. The ones that affect the scheduler (certification versus vehicle, rest rules, several shifts per day) should be answered before the scheduler slice starts.
