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
- **How the greedy one works** (`app/scheduler/greedy.py`): each empty slot goes on a heap keyed by how many people could still take it, fewest first. Assigning someone can lower other slots' counts; those are pushed again with a new version number, and an outdated entry is skipped when it comes up (Python's `heapq` cannot change a key in place). Among the people allowed, it chooses in the order of D17.
- **The repair after it** (`app/scheduler/repair.py`, slice 13): the greedy never takes a choice back, so it can get stuck. For each position it left missing, a breadth-first search looks for the shortest **augmenting path** (Kuhn's algorithm; Hopcroft-Karp is its fast version): someone the run placed moves into the gap, someone else takes their old position, and so on, until someone free takes the last one. Every step is checked with the same rules, only people this run placed move, it stays within the time limit, and it is seeded. A filled position comes before soft rules (D17), so a move may give up a preferred day or a second driver. The rest rule links a person's shifts, so this is more than a plain matching and not guaranteed optimal; CP-SAT measures the gap. Measured on random weeks: 1 to 2.6 fewer missing positions per week, for a few milliseconds.
- **What it never does:** break a hard rule; give someone more shifts than they asked for (their own number, else the manager's, else the contract); leave anyone less than 12 hours of rest, which needs the worker's agreement. A slot it cannot fill stays missing, with the people stopped only by their number listed as options.
- **Pure:** the algorithm takes plain data and never touches the database, so it is tested on its own, including a property test that checks hundreds of random weeks against an independent rule checker.
- **Running it** (`app/services/planning/scheduling.py`): one Postgres advisory lock for all runs, so a second run is refused. One lock and not one per week, because neighbouring weeks share a night, and the rest rule crosses it. The week's shifts and the people are locked until the run is saved, so manual edits wait; the database constraints are the last line of defense.
- An LLM is **not** used as the scheduler: it cannot guarantee hard constraints. Possible later use: parsing free-text constraints and explaining assignments, always validated by the solver.

## D3. Application format: PWA

**Decided:** 2026-11-26

- A React web app, installable on a phone as a **PWA**. One codebase, no app-store process.
- If a store release is wanted later, wrap it with Capacitor. Not part of the MVP.
- ~~UI is designed in Google Stitch and exported as React; exported code is cleaned up and made RTL by hand.~~ **Changed 2026-11-30:** no Stitch designs exist, so screens are built directly from the spec with **Mantine** (components with built-in right-to-left support). A screen can still be redesigned in Stitch later.
- **Frontend stack:** Vite, React and TypeScript; Mantine; React Router; TanStack Query for server data. The API client is typed from the backend's OpenAPI description (`openapi-typescript`, `openapi-fetch`), and CI fails if the two drift apart. Vitest and Testing Library for tests.
- **One address:** the app calls the API under `/api`. In development Vite forwards it to the backend; in production the host does (D9).
- **Error text:** the API sends stable codes; `frontend/src/api/messages.ts` holds the Hebrew text, and a backend test fails if a code has none.

## D4. Concurrency approach

**Decided:** 2026-11-26

- **Optimistic locking** with a `version` column on editable records; a stale write returns 409 Conflict and the UI asks the user to refresh.
- **Database constraints** (unique, foreign key, exclusion) as the last line of defense.
- **Advisory lock** around "run scheduler" so two runs cannot overlap.
- ~~The scheduler runs as a background job; the UI shows progress.~~ **Dropped by the owner on 2026-12-08:** the scheduler runs inside the request. The options share one run's time limit (10 seconds by default), and a job would have to store them until the screen asks, which D20 rules out.

## D5. Security baseline

**Decided:** 2026-11-26

- Passwords hashed with Argon2; rate limiting on login.
- JWT in an `httpOnly` cookie, short expiry plus refresh.
- Role-based access control enforced on the server, with tests for cross-user access.
- Audit log for manual edits to the roster.
- Secrets only in environment variables; HTTPS everywhere.
- Reasons for constraints (for example "wedding") are personal data: visible only to the coordinator and the employee who wrote them.

## D6. Accounts and sessions

**Decided:** 2026-11-27. Supersedes the "short expiry plus refresh" line in D5.

- People sign up themselves; a general manager approves or rejects. A pending account can see nothing.
- Passwords: at least 10 characters, one capital letter (A-Z) and one symbol. Stored as Argon2id hashes.
- A session **does not expire**, but the server can cancel it. Logging out, changing or resetting the password, and a manager blocking the user end it immediately. The token stays in an `httpOnly` cookie.
- **Why:** the owner wants nobody to have to log in again. Cancellation on the server limits the harm of a lost phone.
- **Rules out:** a token that is trusted without checking the server, because it could not be cancelled.
- Limits: 5 wrong passwords block login for 15 minutes; 50 sign-ups a day, which a manager can raise by 10 at a time.

## D7. Server-side sessions instead of JWT

**Decided:** 2026-11-29. Supersedes the JWT line in D5.

- Login creates a long random token. The browser keeps it in an `httpOnly`, `Secure`, `SameSite=Lax` cookie; the database keeps only its SHA-256 hash.
- Every request looks the session up, so cancelling it takes effect immediately.
- **Why not JWT:** its advantage is checking a token without the database. Sessions here must be cancellable at once (D6), which needs a database check anyway.
- Browsers limit cookies to 400 days, so each request renews the cookie.

## D8. Background jobs: a queue in Postgres

**Decided:** 2026-11-29. D12 changes where the worker runs.

- Timed and long work (deadline notices, the reminder 2 hours before a deadline, nightly cleanup, push notifications; not scheduler runs, see D4) goes into a `job` table. A separate worker process takes jobs with `SELECT ... FOR UPDATE SKIP LOCKED`, so two workers never take the same job.
- Jobs survive a restart, and a failed job is retried a limited number of times.
- **Why:** the app already depends on Postgres. A job written in the same transaction as the change that caused it is never lost or sent for a change that was rolled back. At this size (one department), Postgres handles the load easily.
- **Rules out:** Redis or a separate message broker, and timers inside the web process, which are lost on restart and would run twice with two web processes.

## D9. Security baseline, second version

**Decided:** 2026-11-29. Adds to D5, D6 and D7 after an architecture review.

- **One address:** the app and the API share one HTTPS domain (the API under `/api`), so no CORS is needed and the cookie stays same-origin.
- **Forged requests (CSRF):** besides `SameSite=Lax`, every request that changes data must carry the app's own `Origin`, and bodies are JSON only. `SameSite` treats sibling subdomains as the same site, so it is not enough alone.
- **Headers:** HSTS, CSP, `X-Content-Type-Options`, `frame-ancestors 'none'`, `Referrer-Policy`, and `Cache-Control: no-store` on API responses. `/docs` is off in production.
- **Security audit log:** an append-only record of every sensitive action (who, when, before and after), separate from normal tables. D5's roster audit log uses the same table.
- **Never lock the system:** the last active general manager can't be demoted, blocked or deactivated; break-glass commands on the server reset a manager's password or unblock one.
- **Deactivate, don't delete:** an employee who leaves is deactivated, so past rosters stay correct.
- **Retention:** personal data and audit rows are kept for 2 years, then deleted by a nightly job. Sessions unused for 400 days are deleted. Notifications and logs never contain constraint reasons.
- **Least privilege in production:** the app's database role can only read and write data; a separate role runs migrations.
- **Supply chain:** Dependabot, `pip-audit`, secret scanning with push protection, CodeQL, and branch protection on `main`.
- **Errors:** one error format with stable codes; the frontend turns the codes into Hebrew text, so server messages never leak internal details.

## D10. Optional AI staffing suggestions with RAG

**Decided:** 2026-11-29. Refines D2's "possible later use" of an LLM.

**Dropped:** 2026-12-05, by the owner. No AI, no RAG and no pgvector will be built, and nothing is sent to an outside AI service. The list of whom to ask from the rules alone stays. What follows is kept as the record of the earlier plan.

- When a position is missing, an optional feature suggests who to ask: free people first, then (after the roster is placed) people whose constraint looks minor.
- **The AI never assigns and never filters.** Code picks the people the hard rules allow; the AI only orders the constrained ones and explains why. A wrong or manipulated answer can change the order, never break a rule.
- **RAG:** the manager's written guide ("medical appointments are fixed") and past outcomes ("asked: agreed") are embedded and stored in Postgres with **pgvector**. For each request, the closest ones are retrieved and given to the model. Why: the model learns this department's own sense of what can move, and gets better as outcomes are recorded, with no training.
- **Embeddings run locally** with a small multilingual model that handles Hebrew, so building the index sends nothing out. **Rating uses Claude** (`claude-opus-5-5`) through the Anthropic SDK with structured output.
- **Privacy:** only reasons, details and times are sent, with people replaced by letters; names and ids never leave. Off by default; general managers only; reasons are never logged.
- **Removable:** it lives in `app/features/staffing_suggestions/`, and core code never imports it (`tests/test_architecture.py`). Its packages are an optional extra. Removing it: see `docs/architecture.md`.
- **Rules out:** an LLM choosing assignments; sending names to an outside service; a separate vector database.

## D11. Hosting: one container on Render

**Decided:** 2026-12-02. Completes D1 and D9, which did not name a host.

- One Docker image (`Dockerfile`) serves the built frontend and the API (under `/api`) from `app/serve.py`.
- It runs on Render in Frankfurt, next to a Neon database in the same region.
- **Why:** one address, as D9 requires, with no proxy rules to keep in step, and the same image can be run and checked locally.
- **Rules out:** hosting the frontend and the API as separate services, which needs a forwarding rule between them.

## D12. Running within $30 a month

**Decided:** 2026-12-02. Changes where D8's worker runs; the rest of D8 stands.

The owner's limit for all outside services is $30 a month.

| Service | Use | Estimated cost a month |
|---|---|---|
| Render Starter | production web app, API and jobs | about $7 |
| Render free instance | staging | $0 |
| Neon free plan | database: production, plus a staging branch | $0 |

Prices are estimates without tax; check them before paying. About $23 stays in reserve, first of all for restoring data (below).

- **One process:** the job worker runs inside the web process, not as a separate service. The queue stays in Postgres with `FOR UPDATE SKIP LOCKED`, so D8's reasons still hold: jobs survive a restart, and two processes (also the two that overlap during a release) never take the same job.
- **No constant polling:** the worker sleeps until the next job is due, and a job added by a request wakes it, so the free database can sleep. A rare safety check catches jobs added from outside the app. Monitoring must not query the database every few minutes.
- **Staging:** a free instance that sleeps when idle. It holds made-up data only, never a copy of production, because constraint reasons are personal data. A release is checked there before production.
- **CP-SAT** is for the comparison in D2 only. It runs on a developer's machine, and OR-Tools stays out of the production image.
- **Accepted risks:** jobs share a small server with users and stop while it is down. The first request after a quiet period is slower. The free database restores only a few hours back and has a monthly compute limit, so its use is watched.
- **Open before real staff use the app:** longer restore, either a paid database plan from the reserve or an encrypted daily backup. Check prices and restore windows first.

## D13. Production hardening

**Decided:** 2026-12-02. Carries out D9 for production.

- Security headers, the JSON request log and the static files are added only by the production entry point (`app/serve.py`). The API description is off unless `DOCS_ENABLED` is set.
- The Content-Security-Policy allows scripts only from the app. Inline styles are allowed, because Mantine needs them, and the two Google Fonts hosts.
- Besides the lock per username (D6), one network address gets 30 wrong logins per 15 minutes and 30 sign-ups per hour, counted in Postgres. The limits are loose because an office shares one address. IPv6 is counted per /64. Addresses are deleted when their window ends, as soon as anyone next tries.
- The address is read from `X-Forwarded-For` only as far as `TRUSTED_PROXY_HOPS` proxies; the right number for the host is checked on staging.
- Logs hold no query, body, cookie or address, and an exception is logged without its message, because database errors quote saved values.
- **Not yet:** an external error-tracking service.

## D14. Releases and database roles

**Decided:** 2026-12-03. Carries out D9's "least privilege" on Render and Neon.

- `render.yaml` describes both services. Staging follows `main` once CI passes; production is released by hand after staging was checked.
- `python -m app.release` runs the migrations as the database owner and creates or updates the app's role, which may read and write data only. Production runs it as Render's release step; free staging, which has none, runs it as it starts.
- The app connects through Neon's pooler without prepared statements; migrations connect directly.
- **Limit:** Render gives the release step and the app the same environment, so the owner's string is also readable inside the running app. The app itself never uses it.

## D15. Shift reports stay on the device

**Decided:** 2026-12-03

- The report screen does everything in the browser: the draft is kept in local storage, and the PDF is drawn and written there (`frontend/src/reports/`). Nothing about a report reaches the server.
- **Why:** a report describes flights, sites and people. Not storing it avoids putting that data on outside servers, and costs nothing.
- The PDF holds each page as a picture, drawn by the browser, which writes Hebrew correctly without adding a PDF library. Its text cannot be selected or searched.
- **Rules out, for now:** a shared archive of reports. That would need storage, access rules and approval to keep such data in the cloud.

## D16. Privacy law: what applies, and where the data may live

**Checked:** 2026-12-03. A reading of the regulations by the developer, **not legal advice**. The organization that takes the app into use must have it confirmed by its privacy officer or lawyer before real staff data goes in.

### The database

About 45 users, 5 of them general managers: names, user names, certifications, availability with a free-text reason, absences, rosters, vehicle kilometers and an audit log. No field asks for medical or other sensitive information, but the reason is free text, so a user can write it there.

### Security level (Protection of Privacy (Data Security) Regulations, 2017)

- If the database owner is a **public body** (section 23 of the Privacy Protection Law), the level is **medium**, also when the database holds only its employees (First Schedule, item 1(2); the employee exception in item 2 covers item 1(3) only).
- If it is not a public body and no sensitive kinds of information are collected, the level is **basic**.
- It becomes **high** only with 100,000 data subjects or more than 100 authorized users, together with the other conditions of the Second Schedule.
- Whether a government-owned company is a public body for this purpose is **open**; the owner's lawyer decides. The app should be prepared for medium.

### What medium level asks for (regulation 21(2))

| Regulation | Duty | Mostly on |
|---|---|---|
| 2 | A database definition document, reviewed yearly, including transfers abroad and outside processors | organization |
| 3, 4 | A written security procedure (and the officer's duties where one is appointed) | organization |
| 5 | A map of the systems and the database structure | developer |
| 6, 12, 13 | Physical protection, portable devices, maintained systems | host and organization |
| 7 | Screening and training of users, training again every two years | organization |
| 8, 9 | Permissions by role, a list of who holds them, identification rules, removal when a role ends | app and organization |
| 10 | Automatic records of access to the database systems, kept 24 months and examined | app and host. **Done (2026-12-15):** `login_record`, see below |
| 11 | Recording security incidents; a severe one is reported to the Registrar at once | organization |
| 14 | Protection and encryption on public networks; remote access with a means under the user's own control | app and host |
| 15 | A risk check and a written agreement with every outside service provider | organization |
| 16 | An audit at least once every 24 months | organization |
| 17, 18 | Keeping the security records 24 months, with backup and restore procedures | app, host and organization |

### Amendment 13 (in force since 2025-08-14)

Public bodies, and those who process data for them, have to appoint a privacy protection officer. Registration and notice duties changed; the officer confirms which apply.

### Where the data may live

The planned hosts (D11) have no region in Israel: neither Neon nor Render lists one (checked 2026-12-03), so with them the data is in Frankfurt. Taking personal data out of Israel is governed by the Transfer of Data Abroad Regulations, 2001, which allow it under listed conditions; the organization may also have stricter rules of its own.

If the data must stay in Israel, the same Docker image runs elsewhere:

| Option | Outside cost | What it asks for |
|---|---|---|
| The organization's own server | none | Its IT runs the server and PostgreSQL: HTTPS address, updates, backups, restore tests |
| A virtual machine in AWS Tel Aviv (`il-central-1`), app and PostgreSQL together | about $14 a month for a small machine (third-party price, before disk, address and backups; check the official calculator) | We manage the machine, the database and the backups ourselves |
| A managed database in a cloud region in Israel | not priced; likely over the $30 budget | Less to maintain |

AWS and Google were chosen in the government's Nimbus tender and build regions in Israel. Whether a government company may buy through it was not confirmed.

**Decision** (2026-12-03): when an organization takes the app into use, it runs on **Google Cloud in Tel Aviv** (`me-west1`): the same image on Cloud Run, with Cloud SQL for PostgreSQL. This replaces D11 for real data. The move is made only then; its price in that region still has to be worked out, and the background worker (D12) needs an instance that is always on. Until then no real staff data is put in an outside cloud, and Render with Neon remains fine for a demo with made-up data. At sign-up users accept terms of use that forbid writing medical, other sensitive or classified information.

### Sources

- [Data Security Regulations 2017, unofficial English translation](https://www.gov.il/BlobFolder/legalinfo/data_security_regulation/en/5777%E2%80%932017.pdf)
- [Amendment 13 takes effect (Library of Congress)](https://www.loc.gov/item/global-legal-monitor/2025-11-17/israel-amendment-to-privacy-protection-law-goes-into-effect/)
- [Privacy officers under Amendment 13 (Baker McKenzie)](https://resourcehub.bakermckenzie.com/en/resources/global-data-and-cyber-handbook/emea/israel/topics/dpos-and-notification-requirements)
- [Neon regions](https://neon.com/docs/introduction/regions), [Render regions](https://render.com/docs/regions)

## D17. The scheduler's goal and order of choice

**Decided:** 2026-12-04, from the owner's deep-dive document on the scheduler. Refines D2.

- **The goal:** fill as many positions as possible, without breaking a hard rule. Everything below only decides *who* fills a position, never *whether* it is filled.
- **Order of choice** between people who all fit a position:
  1. whoever covers a vehicle that has no driver yet (a red warning otherwise);
  2. the coordinator's weekly priorities: the fewest broken minus met (D18);
  3. whoever is **below their contract**, the smallest share of it reached first (0 of 2 before 1 of 5);
  4. a preferred day;
  5. whoever gives a vehicle type its second driver;
  6. the fewest shifts **compared with their contract** (`held - contract` divided by the contract), so extra shifts are shared in proportion to contracts: with contracts of 4 and 2, the first gets two extra shifts for each one the second gets;
  7. a seeded random draw.
- **Why the contract before a preferred day:** the contract is what the department expects of a person; a preferred day is a wish. Reaching contracts first also spreads the work, so nobody is left far below while others work extra.
- **A share, not a number of shifts,** for step 3: counting shifts always favoured big contracts. On 200 random weeks it left 22.3 people below their contract on average, against 20.6 with the share and 20.4 with the old order; both new versions cut the shifts short of contracts from 30.6 to about 28.7.
- **Exact fractions** (`fractions.Fraction`) compare the loads, so equal loads are equal and the seeded draw decides, with no rounding.
- **Unchanged:** nobody gets more shifts than they asked for (their number, else the manager's, else the contract). A run stays reproducible by its seed.
- **Rules out:** choosing by "most of their requested number still open", which favoured people who asked for many shifts over people below their contract.

**Added 2026-12-04: below contract, approved before publishing.**

- **The rule:** a week is published only when a manager has ticked everyone who holds fewer shifts than their contract, each with a reason. A fourth reason, "a position is still free", was added to the three first planned, because without it someone not yet placed would be shown as having no position left.
- **Computed, not stored:** the list comes from the roster as it is. Only the ticks are stored (`contract_shortfall_approval`), each with the contract and the assignment ids the manager saw. It counts only while both match. So no code that changes a roster has to remember to delete ticks. Ids and not a count, because swapping one shift for another keeps the count.
- **Consequence:** if a change is undone so that exactly the same assignments and contract are back (one added and removed again), the earlier tick counts again. A shift whose hours move keeps its assignment, so the tick stays.
- **Concurrency:** publishing locks the week's shifts (shared) and then the people, the order a run uses, so the roster cannot change between the check and the published copy. Removing a person by hand now takes the person's lock too.

**General managers:** the rule added here on 2026-12-04, letting them volunteer a weekly number, was replaced the same day by D19.

## D18. The coordinator's weekly priorities

**Decided:** 2026-12-04, from the owner's deep-dive document on the scheduler. Refines D17 step 2.

- **Four kinds**, for one week: a person on a shift; a person not on a day; at least N people certified on a tool (in either job role) on a shift; a person not on two days in a row. Table `schedule_priority`, one row per wish; a CHECK makes each kind fill exactly its own fields, and a unique constraint (`NULLS NOT DISTINCT`) refuses the same wish twice.
- **In the scheduler** (`app/scheduler/priorities.py`): for a person and a position, the priorities the choice would break minus those it would meet. Lower first, after covering a vehicle and before the contract. One number, not a list in a fixed order, because the coordinator gave the kinds no order between them; each wish counts the same.
- **A person on a shift is protected early:** placing them first on a shift too close to the wished one (less than 12 hours of rest) counts as breaking the wish, while the wished shift still has an open position. Otherwise the hardest-first order could use them up before reaching it.
- **A wish never costs a position:** it only decides between people who may all take the position. The repair after the greedy (augmenting paths) may move people against a wish to fill a position.
- **Met or not, and why, is computed from the roster as it is now**, like the list of people below their contract, and not stored with the run. It stays true after hand edits, cancellations and deactivations, and needs no extra column. The reason is a short code (for example `at_their_number`, `another_could_take_it`); a fuller explanation of trade-offs comes with the explanation of a run (slice 13, later).
- **No `version` column:** a priority is only added and deleted, never edited, so there is nothing a stale form could overwrite (the convention in `docs/architecture.md`).
- **Not audited:** a wish changes no permission and no one's data; the roster it leads to is.
- **Limits:** 50 a week; a count from 1 to 10; the shift and the day must be in the week.

## D19. General managers are placed only on purpose

**Decided:** 2026-12-04, by the owner. Replaces the volunteering rule first added under D17.

- **The rule:** a general manager is never recommended for a position. They are put on a shift only on purpose: by hand, or by a "person on a shift" priority naming them, on that shift only.
- **How:** their contract and their number for every week read as 0 (`submissions.contract_of`), and `scheduling.may_be_suggested` keeps them out of the lists of people to ask. Nobody can give them a weekly number, and one stored earlier is ignored.
- **By priority** (built 2026-12-05): `scheduling.as_people` limits a general manager to the shifts the week's priorities name them on (`Person.only_shifts`, checked in `rules.fits`, so the greedy and the repair both obey it), with a number just large enough for those. Every other rule applies as to anyone: qualified, not blocked, 12 hours of rest. The wish stays soft: covering a vehicle still comes first.
- **A named manager counts as able:** until a run places them, a lead position only they could fill shows no "no lead" warning, and the priority reads as "a position could still take them".
- **Applied when read, not stored:** no migration, and someone who loses the permission gets their stored contract back. They are never "below contract", and are not counted in "who limits staffing" or in the free people of the hardest days.
- **Rules out:** a weekly number by which a manager volunteers: a run would then choose when to place them.

## D20. Several rosters to choose from, none of them stored

**Decided:** 2026-12-05, from the owner's deep-dive document on the scheduler.

- **Up to three options** (`app/services/planning/roster_options.py`) from the same algorithm and order of choice with different seeds, so they differ only in how ties were broken. Rosters with the same people on the same shifts are shown once, so there may be fewer than three. The attempts share one run's time limit.
- **Measured by trying:** each option is saved inside a nested transaction, read with the same checks the planning screen uses (below contract, priorities, missing drivers), and rolled back. No second implementation of those rules.
- **Nothing is stored.** Applying sends back the seed and a fingerprint, a hash of everything the algorithm was given and of what it chose. The server runs the seed again and saves only if the fingerprint matches (`option_outdated` otherwise). A run cut off by the time limit may not repeat, and is then refused rather than saving something else.
- **Applied, it is a run** like any other: recorded with its seed, logged, with the same notices.
- **No AI** phrases the comparison: any explanation is made from facts (D10). The server chooses the facts (`roster_options.explain`) and praises a measure only when the option is strictly better on it than some other; the screen words them in Hebrew, like error codes.
- **Rules out:** options that each favour something else (it would change the agreed order of choice), and storing options on the server before a manager saves a draft.

## D21. A demonstration on staging only

**Decided:** 2026-12-06. Narrows D11 and D12 for now; D16 still governs real data.

- The app goes online as a demonstration: the free staging service on Render and a `staging` branch on Neon's free plan, in Frankfurt, at Render's own `onrender.com` address. No production service and no own domain yet; `render.yaml` describes staging only.
- **Made-up data only.** `python -m app.cli demo-data` (`app/demo.py`) fills an empty database through the services, so the data obeys every rule. It refuses a database that already has people, asks for the database's name before writing, and takes the demo accounts' shared password typed without showing it, never printed.
- **Accepted for a demonstration:** the service sleeps after 15 minutes without requests and takes about a minute to wake; the free database restores only a few hours back; jobs (reminders, cleanup) run only while the service is awake.
- **Before real staff:** production on Google Cloud in Tel Aviv with the organization's approval (D16), a longer restore window (D12), and production added back to the hosting description.
- **Rules out:** putting any real person's details on staging, and copying production data into it.

## D22. Personal agents connect over MCP

**Decided:** 2026-12-06.

- A user may connect a personal agent (a program outside the app) to act for them, over **MCP** with **OAuth 2.1**, as the protocol asks. The app has no AI features of its own; this only lets someone else's program use it.
- **The agent gets nothing its person does not have.** Every tool goes through the same services and permission checks as the screens. There are no scopes. Planned and agreed: reading and writing, a manager's actions included, and a manager's agent sees what the manager sees, constraint reasons included; publishing, deleting and anything about permissions wait for the person's approval inside the app. The tools are in `app/agents/`. Passwords, devices, sign-up places, agent connections and sending a week are left to the person.
- **A dangerous action is a row, not a call.** The agent's request stores a kind and ids or dates (`agent_action`), never its own words. It runs only when the person approves it in the app, with their browser login, which agents do not have. The approval names a fingerprint of what was shown, as with drafts (D23): if that changed, nothing runs. The row is locked and marked in the same transaction as the action, so it runs once. It expires after 24 hours and dies with its connection.
- **Our own authorization server**, not an outside login service, for the reason in D1: accounts, blocks and password rules are here. The `mcp` library parses the protocol and checks PKCE; `app/services/agent_access.py` holds the data and the rules.
- **Clients register themselves** and are all public: no client secret is issued or stored. Redirect addresses must be HTTPS, or HTTP on the person's own computer. Because anyone can register under any name, the approval screen also shows the address the answer goes to, and registering and asking are limited by network address.
- **Short-lived secrets, stored as hashes:** a one-time code (60 seconds, PKCE S256), an access token (an hour), a refresh token (30 days, replaced at every use). A code or refresh token used twice ends the connection.
- **A connection ends** when the person disconnects it in their profile, changes their password, or is reset, blocked or deactivated. Every request also checks that the account may use the app at that moment. Connecting and disconnecting are written to the audit log.
- **Stateless** server: no conversation is kept, so a restart or a second process loses nothing. Each connection is limited to 120 requests a minute.
- **What leaves the app:** whatever the agent reads goes to the company that runs it. Fine for made-up data (D21); before real staff, the organization must approve it, reasons included (D16).
- **Not yet verified:** that the agent the owner wants (Instinct) connects; it has no official documentation for this. Checked with the official MCP client.
- **Rules out:** personal API keys, tools that reach the database without a service, and a dangerous action that happens without the person's approval.
- **On by default, with one switch to turn it off** (decided 2026-12-15): `AGENTS_ENABLED=false` removes the agent addresses (`/mcp`, the sign-in and registration paths, which then answer like any unknown address), the requests behind the agent screens, and the screens themselves (the connected agents on the profile, the approvals menu entry and page). Nothing agent-related is started. The setting belongs to the deployment, so whoever runs it for an organization turns agents off for everyone there; a person's own choice not to connect an agent needs no switch, because nothing connects without their approval. **Not built:** a switch a manager flips inside the app.

## D23. Saved drafts of a roster

**Decided:** 2026-12-06. What applying carries over follows the owner's answers of 2026-12-04. Narrows "none of them stored" in D20: a draft is stored only when a manager saves it.

- A manager saves the week's roster, or one generated option, under a name with an optional note. Every general manager can open, compare (up to three side by side), apply and delete drafts.
- A draft is a **copy of the week's coming shifts**: who was on each position, empty ones included. It is written once and never edited. Kept as JSON, like a published version, so a position that has since gone is still listed.
- **Applying makes those positions as the draft has them**, removing whoever is there now. Positions the draft never saw (a shift added since) are left alone.
- **Never allowed stays empty and is listed:** the person left, no longer qualifies, is on an overlapping shift, or the position is gone, cancelled or started.
- **Accepted before is carried over; new is asked again:** a constraint, absence or short break that was in the roster when the draft was saved needs no second confirmation, and a shared lead keeps its original approval. One that appeared or changed since needs confirming, a short break with the worker's agreement.
- **Shown before saved:** the preview applies inside a nested transaction and rolls back, and returns a fingerprint; applying saves only what has that fingerprint (`draft_outdated` otherwise). Every change is written to the audit log, and after publication the people moved are told.
- **Short-lived:** up to 20 a week, deleted when the week ends.
- **Rules out:** editing a draft, and applying one without seeing what it changes.

## Open questions

Tracked in section 4 of `docs/spec.md`.

## D24. How the greedy is compared with CP-SAT

**Decided:** 2026-12-06. Carries out the comparison of D2.

- **Outside the app** (`comparison/`): OR-Tools is a development dependency, the production image is built without those (`uv sync --no-dev`), and a test keeps `app/` from importing it (D12).
- **The same input and output** as the greedy (`app/scheduler/problem.py`), and the same functions decide who fits and who is rested. The results are checked by `tests/scheduler_check.py`, which shares no code with either.
- **Soft rules in stages,** in the order of D17: each stage is optimized and then fixed. One weighted sum would need weights that can be wrong, and could trade a higher rule for many lower ones.
- **One set of measures** (`comparison/measures.py`) for both, from the problem and the result alone.
- **Differences to remember when reading the table:** the greedy applies the order to one choice at a time and CP-SAT to the whole week; CP-SAT draws no lots between equals, and with several workers is not repeatable.
- **Not decided here:** replacing the greedy. The table is what such a decision would start from.

## D25. Cancellation labels and taking a cancelled shift off the week

**Decided:** 2026-12-06, following the owner's request of the same day.

- **The label comes from the server:** `within_12` (under 12 hours before the report time, including after it started), `within_24` (under 24), otherwise `cancelled`. "Under" is strict, so exactly 12 hours is `within_24`. The screen only translates it ("ביטול 12", "ביטול 24", "מבוטלת"), so the rule lives in one tested place and a new screen cannot get it wrong.
- **The notes field is not touched.** The label is computed from `cancelled_at` and the report time, never written into text a manager may edit.
- **Hidden, not deleted:** `hidden_at` and `hidden_by_id` on the shift, allowed only on a cancelled one (two CHECK constraints). The weekly list, the published roster and the next publication leave it out; who was on it stays in `cancelled_assignment` for their compensation, and earlier published versions keep it. Written to the audit log.
- **Rules out:** hiding a shift that was not cancelled, and showing it again from the screen (not asked for; the record allows adding it later).

## D26. Scramble shifts

**Decided:** 2026-12-06, following the owner's request of the same day.

- **A flag on the shift, with the same rules as any shift.** `is_scramble` only decides who is told and shows a badge. Assignment, constraints and publication work as before.
- **Told at once, to those who fit:** everyone who could fill a position nobody holds (certified for the tool in that job role, lead flag for the lead position), constraints or not (the person may still be able to come). Not those who fit no empty position, the departed, general managers or the creator. Nothing for a shift that has started. A shift that becomes a scramble tells once; saving it again tells nobody.
- **The list of who is free is a core service** (`app/services/rostering/available.py`), moved out of the staffing add-on, so the add-on calls the core and not the other way round (D10, D12). It reads the people once for a whole shift.
- **No phone numbers in the app.** The coordinator rings from her own phone, then assigns here. Storing numbers would be a separate decision.
- **Rules out:** assigning automatically, and telling people by who is *free* (that would hide the shift from those who could rearrange their day).

## D27. The logo in 3D on the login screen, and as the loading animation

**Decided:** 2026-12-06, following the owner's request of the same day (inspired by iverson.inc, which draws its turning logo with WebGL).

- **One source for the logo:** `frontend/src/brand/logoShape.ts` holds its numbers. The flat SVG, the 3D model, the loading animation and the app icons are all drawn from them.
- **three.js, on the login screen only.** It is a runtime dependency, loaded as its own chunk the first time the login screen opens (about 145 KB compressed), so the screens after login never download it. The service worker caches files only when used.
- **Never an empty space:** without WebGL, or when the device asks for less motion, the flat logo stands in its place.
- **Every loading spinner is the logo** with a line turning around it, set once in the Mantine theme. Buttons keep the plain ring, as there is no room for the logo.
- **Moving between screens** uses the browser's View Transitions API (`viewTransition` on the menu links, styles in `brand/transition.css`). The screen, the menu and the header are separate layers, so only the screen moves: the old one shrinks toward the menu, the new one grows out of it. Browsers without the API, and people who ask for less motion, get an instant switch.

## D28. Swap requests

**Decided:** 2026-12-06, after the owner described it in the same message as D25 and D26.

- **A request points at the position, not at the assignment.** The assignment is deleted when the manager swaps the two people, and the request has to outlive it to keep its history. The database allows one open request per position (a partial unique index).
- **Told by relevance, as for a scramble shift (D26):** whoever is qualified for that position, constraints or not. Not the requester, the people already on the shift, the departed or the general managers.
- **The server checks every volunteer** (qualified, free, not on the shift). A manager approves one volunteer, and the swap is one transaction through the manual assignment, so the same hard rules and confirmations apply. A refused replacement leaves the requester in place.
- **Two approvals at once:** the request row is locked, so the second finds it closed (409).
- **Closing by itself:** when the shift is cancelled, when the requester leaves the position by any path (the two functions that remove people), and when the shift starts (every read ignores it, and the nightly cleanup records it).
- **Suggesting a replacement** is in the API (`suggested_employee_id`, with its own message) but not on the screen yet: choosing a colleague by certification would show workers each other's qualifications. The note covers it for now.
- **Rules out:** swapping without a manager, and swapping with people on a different shift (that is two requests).


## D29. How fast staging answers

**Measured:** 2026-12-08, from one computer, without logging in (backlog, slice 12). Each figure is the time to the full answer, over a new HTTPS connection.

| Request | Warm |
|---|---|
| `/api/health` (the app alone) | 0.21 to 0.30 s |
| `/api/health/db` (the app and one query) | 0.13 to 0.37 s |
| The page | 0.17 to 0.20 s |
| Its script (301 KB, compressed) and styles (44 KB) | 0.49 s and 0.27 s |
| `/api/users` without a login | 0.24 s |

- **After 17 quiet minutes:** the first `/api/health` took 0.21 s, so the web service had not gone to sleep, though the free plan sleeps after 15 (D21). We do not know what reached it in between. The first `/api/health/db` took 0.92 s and the next 0.13 s: most likely the database waking.
- **Not measured:** a first request that wakes the web service (D21 expects about a minute), and the screens after login (`runbook.md`, "Waiting for the owner").
- **The database is close:** in five pairs of requests in a row, the one with a query was at most 0.03 s slower than the one without. That fits both being in Frankfurt; the owner still confirms the database's region.
- **Done about it:** nothing. A warm page is fast enough for a demonstration, and the slow first request is accepted (D21).

## D30. The roster is solved exactly: positions first, then what a shift needs to go out, then what people asked for

**Decided:** 2026-12-08 and 09, by the owner. Replaces D2's choice of the greedy for the app and D17's order of choice.

- **The requirement:** every run fills the most positions the hard rules allow. Falling short on preferences is acceptable; falling short on positions is not.
- **Why the greedy could not:** it never takes a choice back, and its repair never empties a filled position. In a week of four shifts it filled two where three fit (`tests/test_scheduler_exact.py`). On made-up weeks the best of three options left positions empty that could have been filled in 3% of ordinary weeks, 19% of short ones and 35% of large ones; trying 200 seeds recovered few of them.
- **So:** OR-Tools CP-SAT solves the week in stages (`app/scheduler/exact.py`). The problem is NP-hard in general, so an exact solver is the way to a guarantee. Finding the maximum was proven on every week measured, in under 0.6 s even at twice the department's size.
- **The order:** positions; shifts that have their essentials (shift manager, technical lead, a driver for each vehicle); those essentials on the other shifts; everyone evenly near the number of shifts they asked for (least sum of squared shortfalls); weekly priorities; contracts; preferred days; extra drivers; a seeded draw. Fairness replaces D17's sharing by contract: the contract is now a later wish.
- **Positions before complete shifts:** the owner wants as many people on shifts as possible, with the essentials. The two rarely pull apart: putting complete shifts first would have changed 3 of 100 ordinary weeks and 11 of 100 short ones, gaining a few complete shifts and losing one or two positions in each. Swapping them is a change of order in `exact.py`.
- **Proving it:** complete shifts were left unproven on 11 of 30 large weeks until the solver was told to reason about whole rules (`linearization_level = 2`); then all were proven, in 2.5 s at most.
- **Honest when unsure:** if the first three stages are not proven in time, the run is marked and the screen says the maximum was not proven.
- **The time limit is 60 seconds** (was 10). A developer's Mac needs a few seconds for a large week. In the production image limited like free staging (512 MB, a tenth of a CPU), a large week proved its positions in under 10 seconds but needed about a minute for the wishes. There, fewer than three options may be offered, and applying one that the clock cut may ask to compute again. A smaller budget for wishes was rejected: missing drivers rose from 1.1 to 6.1 a week.
- **Repeatable:** one worker, a fixed seed, and limits counted in the solver's work units, so applying an option gives the roster that was shown.
- **Cost:** OR-Tools joins the production dependencies. Importing it takes about 70 MB, and a large week peaked around 200 MB on a developer's Mac; free staging has 512 MB, of which the scheduler peaked at 104 MB in a limited container. To be measured on staging itself.
- **Kept:** the greedy, as the solver's starting roster and the answer if the solver finds nothing; its helpers also answer "who could take this position".

## D31. Backups: one encrypted file, made by our own script

**Decided:** 2026-12-10. Prepares the open item of D12.

- `scripts/backup.py` runs `pg_dump`, encrypts the result in memory (Fernet: AES with a check that the file was not changed) and writes only the encrypted file. Restoring goes only into an empty database, in one transaction.
- **Why our own:** the free database restores only a few hours back, and a copy outside the database's provider also survives losing the account. The scripted part is short, and `tests/test_backup.py` restores a real copy on every CI run.
- **A symmetric key**, so the computer that makes copies can also read them. Accepted for its simplicity; a public-key scheme would be the next step if copies are made on a shared server.
- **Not decided:** where copies are kept, what runs the script daily, and for how long (30 copies suggested).

## D32. Google Cloud layout: a service, a release job and two identities

**Decided:** 2026-12-10. Carries out D16's choice of Google Cloud in Tel Aviv; nothing is created yet. Steps in `deploy-google-cloud.md`.

- The same image runs as a Cloud Run service with one instance always on and CPU always allocated, because the job worker runs inside it (D12), and as a Cloud Run job for `python -m app.release`.
- The service and the job have separate identities, and only the job can read the database owner's password.
- The app reaches Cloud SQL through Cloud Run's built-in socket, so the database needs no open network address of its own for the app.
- **Open:** the price (likely over the $30 of D12), whether a no-guarantee shared machine is acceptable, where request logs are kept, and a rehearsal with made-up data.

## D33. The record of logins: what it keeps and what it leaves out

**Decided:** 2026-12-15. Carries out regulation 10 of D16 (automatic records of access, kept 24 months).

- **One append-only table, `login_record`**, protected exactly like the audit log (D9): triggers refuse every change, and refuse deletion until the row is two years old by the database's clock. The nightly cleanup removes it then. It is a table of its own and not audit rows, because a login is not an action a manager took, and one busy morning would bury the audit log.
- **Written:** every attempt that reaches the password check: success, wrong password, unknown user, and a right password for an account that may not enter (pending, blocked, deactivated). Each has the time (the database's clock), the account and username when the account exists, and the browser's name cut to 300 characters.
- **Not written, by choice:**
  - *Requests the limits turn away* (a locked username, a locked address). They never reach the password check, and writing them would let anyone fill a table that cannot be emptied for two years. The attempt that starts a lock is written, as a wrong password.
  - *The network address.* The app keeps addresses only for minutes, for the limits (D13). Keeping one for two years would be a new kind of personal data, and the privacy officer should decide it. **Open:** if the officer wants it, it is one column and one line in `login_records.add`.
  - *What was typed as the username, when no such user exists.* People sometimes type their password into that field, and a record that cannot be changed would keep it for two years.
- **No foreign key.** A rejected sign-up deletes its account, and a change to a protected row is refused. The username is copied into the row.
- **Failures are saved at once** (the login commits before it raises), and a success is saved together with its session, so a record never describes a session that was not created.
- **Examined:** general managers read it in the app ("כניסות למערכת", `GET /login-records`, newest first, in pages, by username or outcome). Nothing in the app changes it.
- **Bounded:** each wrong attempt costs one small row, and the address limit allows 30 in 15 minutes per address.

## D34. A cancellation has a kind and a reason, and leaves the plan at once

**Decided:** 2026-12-15, with the owner, for the weekly recap.

- **The manager names the kind:** ביטול 12, ביטול 24 or "other" (stored as `within_12`, `within_24`, `cancelled`). The dialog pre-selects the kind the notice gives, by the same rule as the red tag, and the manager may change it. The real notice stays computable (`report_at - cancelled_at`), so the recap can show both.
- **A description is required for every kind**, 1 to 100 letters after trimming. The database checks the length, that a kind exists only on a cancelled shift, and that the kind and the description come together. Shifts cancelled before this keep both empty, so the previous app version keeps working on the new schema.
- **The description stays out of the audit log**, which records the kind and the notice. It is free text and may name people, like an absence reason.
- **Cancelling takes the shift off the plan in the same transaction** (it reuses `hide_shift`, which writes its own audit row). Workers stop seeing it at once, in the plan, the published roster and "המשמרות שלי"; they are told by the existing notification. Who was on it stays in `cancelled_assignment` for compensation. The separate "take off the plan" step remains only for shifts cancelled before this.
- **Agents can never cancel a shift** (a hard rule set by the owner, 2026-12-15). There is no agent tool and no approvable action for it, so an agent cannot ask for it even to be approved: cancelling needs a person at the cancel dialog, choosing the kind and writing the reason. `tests/test_agent_shifts.py` fails if one appears. Hiding a shift that was cancelled earlier stays, with approval.
- **Cancelling twice keeps the first time, kind and description.** There is no undoing a cancellation.

## D35. Aircraft are separate from tools, and a tail number is one machine for good

**Decided:** 2026-12-15, with the owner, as the base for sortie records and the weekly recap.

- **A tool is a type (2C); an aircraft is one machine of that type**, told apart by tail number, so maintenance and flying hours can be kept per machine.
- **A tail number is unique across all aircraft, retired ones too, ignoring case** (a unique index on `lower(tail_number)`). A retired aircraft keeps its history, and a number that comes back is the same machine; two managers adding one number at once give one row and a 409 (tested).
- **Retire, never delete,** like tools and vehicles. The aircraft table is not touched by the nightly cleanup. An aircraft can move to another type (a wrong entry), and the audit row records both values.
- **Everyone may read, managers change.** The list holds no personal data.

## D36. Flights are recorded on the server, which changes D15 for this part

**Decided:** 2026-12-16, with the owner, for the weekly recap.

- **What is stored:** one row per flight (`sortie`): shift, aircraft, the shift manager, the pilot, the technician, who took off and who landed, the payload type and serial, takeoff and landing, the ground station serial, the antenna type and serial, who wrote it and when. D15 kept the shift report on the device so that no flight data would sit on a server. The weekly recap (flight hours per aircraft and per person, takeoffs and landings) cannot be built from a device's local storage, so this part is now stored.
- **What stays on the device:** the shift report (D15) is unchanged. A flight record is not the report: it holds no site, no free text, and no notes about people, only the fields above.
- **Before real use,** the organization must approve it as part of D16: the rows name employees and record when they flew. It is kept two years with the shift (the nightly cleanup removes a shift's flights first), like assignments. `docs/approval-pack.he.md` lists it.
- **Any worker writes, changes, deletes and reads any shift's flights.** The owner decided this for a small crew where one person writes up the shift. The list of people for the form (`GET /sorties/people`) returns only a name and the roles held.
- **In the database:** one aircraft cannot be in two flights at once (an exclusion constraint like the one on assignments); landing is after takeoff and within 24 hours; a flight needs a pilot or a technician; the text is 1 to 40 characters; the antenna is MR or LR.
- **Not decided for the owner, and easy to change:**
  - Writes leave no audit rows. Any worker may write, and the row records who and when; the audit log is for approvals, permissions and the like.
  - The aircraft's type need not match the shift's tool, and the times need not lie inside the shift's hours.
  - A flight on a cancelled shift is refused.

## D37. The aircraft logbook is built from the sortie records, and holds nothing of its own yet

**Decided:** 2026-12-16, from the owner's drawing.

- **A page is four flights, oldest first,** by takeoff time and then id; the newest page opens first, like the last page written in a paper book. A page number past the end gives the newest page.
- **Accumulated hours are summed by the database** over the first `4 × page` flights, each flight in whole minutes (floor), the same figure the page shows per flight. So the accumulated hours of a page always equal the sum of the page hours up to it. A total over the aircraft's whole life is not shown.
- **The site comes from the shift** (`location`), not from the record, so a correction to the shift shows in the book. The "manager" under the grid is the shift manager of the flights on that page (several names if the page spans shifts).
- **Everyone signed in reads it,** as with the aircraft list. It holds names of crew and times, nothing else, and is covered by D36.
- **The other tabs (history, specifications, component fitness) say "feature to come".** The owner has not yet said what goes in them; building them is a later slice.

## D38. Lodging belongs to the assignment, and only the person and managers see it

**Decided:** 2026-12-16, with the owner's request; the visibility rule is the developer's choice, easy to change.

- **A flag on the assignment** (`assignment.lodging`, off by default). It is the company paying a room so a person can make two close shifts, and is compensation. Removing the person from the position removes the assignment, so the room goes with it; a cancelled shift's assignments are removed too. A shared lead has an assignment per shift, so each is marked on its own.
- **Managers only change it** (`PUT /shifts/{id}/positions/{slot}/lodging`, with the employee shown on the position, so that someone put there since is not changed). An unchanged value writes nothing. It does not notify anyone and does not re-check the schedule.
- **Audit:** `roster_lodging_changed`, with who, which position and the new value. It never holds free text.
- **Who sees it:** the managers' week views show every room. In the published roster a worker sees **only their own**: others' rooms are compensation, which the owner did not say should be shown to everyone. `shifts_out` shows all unless a worker-facing caller passes `lodging_only_of`; the only such caller is `public-shifts`, and a test covers it.
- **Kept in the published copy** of the week (`roster[].positions[].lodging`) so a stored version says who had a room. Older stored versions have no such key and read as no room.
- **Not decided:** a price or a place for the room, and who gets it automatically. The weekly recap will list who had a room, per day and site.

## D39. Office work is its own record, staffed by hand, and counts as busy time

**Decided:** 2026-12-16, from the owner's answers; the counting rule below is the developer's safe choice and needs the owner's confirmation.

- **Separate tables** (`office_duty`, `office_assignment`), not a shift without a tool. Making `shift_demand.tool_id` optional would have touched about 48 files that assume a tool, a site and vehicles. An office duty is a day, a job role (operator or technician), a number of people, an optional project number and hours (09:00 to 18:00 unless the manager changes them in the screen).
- **Staffed by hand only.** The automatic run does not fill office posts. Managers only write them (`/office-duties`), each write audited, and a worker cannot read them yet.
- **One person is never on two things at once.** An exclusion constraint covers two office duties. A shift and an office duty are different tables, so a trigger (`office_shift_overlap_check`) takes the person's advisory lock and refuses the overlap either way, and the services read it as the same "overlap" refusal as for two shifts. The office assignment holds a copy of the duty's hours, kept true by a composite foreign key that cascades a change of hours.
- **Same rules as a shift for the rest:** a person of the other role, a deactivated person and a full duty are refused. A constraint or approved absence warns and can be confirmed. A short break before or after a shift is **not** asked for by hand (the owner did not ask for it); the automatic run keeps its 12 hours.
- **For the automatic run it is busy time:** `as_people` adds the office hours to the person's booked periods, so the run never overlaps it and keeps the 12 hours of rest around it. **Open question:** the owner's answer and the option text disagreed on whether it also counts toward the number of shifts the person asked for. The safe version does **not** count it (the person may still get all the shifts they asked for). Changing this means adding it to `already` in `as_people`.
- **Removed with the old data** after two years, with the nightly cleanup.
- **Not built yet:** showing a worker their office posts in "my shifts" and in the published roster, and a copy of office posts in the published week.

## D40. The weekly recap is a read computed on request, with these definitions

**Decided:** 2026-12-16, from the owner's drawing; the definitions are the developer's, easy to change in `app/services/planning/recap.py`.

- **Nothing is stored.** `GET /weeks/{week_start}/recap` (managers only) reads shifts, assignments, flights, rooms and office work each time, so a correction to a flight or an assignment shows at once. A week has a few dozen shifts, so no cache is needed.
- **"Went out"** means: not cancelled, and somebody was on it. A shift nobody was on is neither out nor cancelled, and is not listed. A cancelled shift is listed with its kind and reason whether or not it is hidden from the plan.
- **The week** of a shift is the week of its report time, in local time (a Saturday night shift that ends on Sunday belongs to its Saturday). The week of a flight is the week of its takeoff.
- **Flight hours** are the sortie records, summed per platform of the aircraft, in minutes (the screen shows hours). The top flight hours are per the operator of the record.
- **Top three** lists: hours on shifts that went out for shift managers (operator position 1), other operators and technicians; flight hours; takeoffs and landings by who took off and landed. Ties go by name, then id, so the order does not change between requests.
- **Not built:** the faults and unusual events section (waits for the unusual event record), and the pink note in the owner's drawing, which is not known.
- **Office work** of the week is listed with who is on it, as entered (D39).


## D41. A shift added after publication is a draft, with its own run

**Decided:** 2026-12-17, from the owner's request: a shift can pop up after the week is out; the coordinator rings people in the background, and the app should hint who to ring.

- **A draft is a column, not a copy.** `shift_demand.draft_at` (and who). A shift created in a week that already has a publication gets it set. A scramble never does (a database check), because a scramble is announced at once.
- **Workers cannot see a draft.** Every read for workers already goes through `week_shifts_public`, `own_assignments` and the swap check; each leaves drafts out, and the week recap and "needed days" do too. Managers read them with `week_shifts(drafts=True)`. Not a flag on each screen: one place decides.
- **Nobody is told while it is a draft.** `rosters_changed` and the time-change notice skip drafts, so assigning, removing and running the scheduler send nothing.
- **The run is the same scheduler on one shift** (`run_shift`): the same rules, the stored seed and the one advisory lock. People on other shifts, drafts included, still count for overlap and rest. A run of the whole week skips drafts. A normal shift is refused (`shift_not_draft`): changing it would tell the workers.
- **Adding it to the plan clears `draft_at`** and tells the people on it (`shift_added`). Workers see it from then on, because the published roster reads the live plan. **Removing it** deletes it with its people and sends nothing; it is a draft, so nobody was told. Both write an audit row with the shift's number only.
- **Not chosen:** assigning directly with notices (the coordinator has not yet rung anyone); a separate table of "proposals" (a second copy of a shift to keep in step).
