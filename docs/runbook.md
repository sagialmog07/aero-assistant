# Runbook

How to put Aero-Assistant in the cloud and look after it. The choices behind it are in `decisions.md` (D11 to D14, D21). For now only **staging** exists, a demonstration with made-up data (D21); the production steps stay below for when an organization takes the app into use. Secrets are typed into Neon, Render or your own terminal, never into a file in this repository or a chat.

**Real use on Google Cloud** (D16): the steps are in [`deploy-google-cloud.md`](deploy-google-cloud.md).

## Names used here

| Name | What it is |
|---|---|
| production | later, not created yet (D16, D21): real staff, Neon branch `main` |
| staging | `aero-assistant-staging` on Render, free, made-up data only, Neon branch `staging` |
| owner | Neon's own database user. Runs migrations |
| app role | `aero_app`. The app logs in as it; it can read and write data only |

## First deployment

### 1. Database (Neon)

1. Create a **new** project `aero-assistant`, region **Europe (Frankfurt)**. Do not reuse another project.
2. In the compute settings, set both the minimum and maximum size to **0.25 CU**, and leave autosuspend on, so the free plan's monthly hours last.
3. While the database is still empty, create a branch named **`staging`** from `main`. Never create or reset staging from `main` once real data is there: it would copy staff's personal details.
4. For **each** of the two branches, prepare two connection strings:
   - `MIGRATION_DATABASE_URL`: in "Connect", choose the owner, turn **connection pooling off**, and copy the string.
   - `DATABASE_URL`: turn **connection pooling on** and copy the string; then replace the user name with `aero_app` and the password with a new one from `openssl rand -hex 24` (a different one per branch). Keep `?sslmode=require`.

   You do not create `aero_app` yourself: the release step creates it. Do not create it in Neon's console, because console users get owner-like rights and the release refuses them.

### 2. Hosting (Render)

1. Create a Render account and connect it to GitHub.
2. **New > Blueprint**, choose this repository. Render reads `render.yaml` and shows both services.
3. Type the two secrets for staging, both from the **staging** branch: `DATABASE_URL` and `MIGRATION_DATABASE_URL`.
4. Staging is a free instance. If Render shows any price, stop and check before confirming.

### 3. Demonstration data (staging)

Staging has no shell, so run the command from your own computer, after staging's first deploy has run the migrations. The first line asks for the staging branch's **owner** string without showing it or saving it in the shell history:

```
read -rs "URL?Owner connection string: " && DATABASE_URL="$URL" uv run python -m app.cli demo-data; unset URL
```

It shows the database's name and host and asks you to type the name, then asks twice, without showing it, for one password shared by every demo account (at least 10 characters, a capital letter and a symbol). It creates the general manager (`manager`) and workers (`worker1`, `worker2`, ...) with made-up names. It refuses a database that already has people.

For production (later), run `create-manager` the same way instead, never `demo-data`.

### 4. Check staging

1. `uv run python scripts/smoke.py https://<address>` passes: the app and the database answer, the security headers are there, the API description is closed and private requests need a login.
2. Log in as `manager`.
3. **The trusted proxy count.** From your phone, try to log in once with a wrong password. In Neon's SQL editor (same branch) run `SELECT * FROM address_attempt;`. The address must be your phone's public address (search "what is my IP" on it). If it is some other address, raise `TRUSTED_PROXY_HOPS` by one in `render.yaml` and repeat. Too low makes everyone share one limit; too high lets a client fake its address.
4. On a phone, open the address and "Add to Home Screen".
5. Go through the main screens as `manager` and as a worker: the published week, next week's planning with the three options, constraints, the calendar.
6. Note how long the first page takes after staging slept, and a normal page after it; record both in `decisions.md` (D29).

### 5. Phone notifications (when wanted)

1. On your computer: `uv run python -m app.cli push-keys`. It writes both keys to `.env.push-keys`, which git ignores.
2. In Render, set `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` (`mailto:` and your address) for the service, with a **different pair for staging**. Delete the file.
3. In the app, open **הודעות** and allow notifications. On an iPhone, first "Add to Home Screen" and open the app from there.

Changing the keys makes every phone subscribe again.

## Connecting an agent

An agent that supports remote MCP servers with OAuth connects to `https://<address>/mcp` (D22).

1. In the agent, add a custom connector (or MCP server) with that address.
2. It opens the app: log in, check the name and address on the approval screen, and press **אישור**.
3. Ask it for your shifts. The connection appears in **הפרופיל שלי**, where it can be disconnected.

On staging, the first request after a quiet period takes about a minute (D21), and an agent may give up before that: open the site in a browser first.

To try it on your own computer the production way (the development server does not serve these addresses): `npm run build` in `frontend/`, then `APP_ORIGIN=http://localhost:8765 COOKIE_SECURE=false uv run uvicorn --factory app.serve:production --port 8765`.

## Releasing a new version

1. Merge to `main`. When CI passes, **staging** deploys by itself and runs the migrations as it starts.
2. Run `uv run python scripts/smoke.py https://<staging address>` (it also wakes staging, which takes about a minute), then try what changed.
3. Production (later), only after the smoke test passed on staging: in Render, open the production service, **Manual Deploy > Deploy latest commit**. The release step (`python -m app.release`) runs first; if it fails, the old version keeps running.

**Migrations must work with the previous version too** (add before you remove), so that a release can be rolled back and so that the old version keeps working while the new one starts. `tests/test_migrations_compatible.py` refuses a migration that drops, renames or requires; to remove something, first release code that no longer uses it, then remove it in a later release.

## Rolling back

In Render, open the service, find the last good deploy under **Events**, and choose **Rollback**. The database is not rolled back; that is why migrations stay compatible. Four migrations from before the app went online are not (listed in `tests/test_migrations_compatible.py`), so do not roll back to a version older than 2026-12-06.

## Restoring data

Neon can restore a branch to an earlier moment (**Backup & Restore**), but the free plan reaches back only a few hours. Restore into a **new** branch first, check it, and only then point the app at it.

### Encrypted backups (D31)

`scripts/backup.py` copies the whole database into one encrypted file and restores it. It needs `pg_dump` and `pg_restore` of the **same major version** as the database (for example 16): an older `pg_dump` refuses a newer database, and a newer `pg_restore` cannot restore into an older one. If they are not the ones on the `PATH`, name them in `PG_DUMP` and `PG_RESTORE`.

**Once:** `uv run python scripts/backup.py new-key`. Keep the key in a password manager, **not** next to the backups. Without it a backup cannot be read, and anyone who has both can read everything.

**Making a copy**, with the owner's connection string (the direct one, without `-pooler`):

```
read -rs "BACKUP_KEY?Backup key: " && echo && read -rs "BACKUP_DATABASE_URL?Owner connection string: " && echo
export BACKUP_KEY BACKUP_DATABASE_URL
uv run python scripts/backup.py backup ~/aero-backups --keep 30
unset BACKUP_KEY BACKUP_DATABASE_URL
```

`--keep 30` deletes all but the 30 newest. A person deleted by the two-year cleanup stays in the old copies until they are deleted this way.

**Restoring** goes into a **new, empty** database, never over the one in use; the script refuses a database that has tables.

1. Create the empty database, set `BACKUP_KEY` and `RESTORE_DATABASE_URL` (its owner) as above, and run `uv run python scripts/backup.py restore ~/aero-backups/<file>`.
2. Create the app's role and rights: run `python -m app.release` with `MIGRATION_DATABASE_URL` (the owner) and `DATABASE_URL` (the app's role) pointing at the new database.
3. The data is as old as the copy: a block, password reset or logout made after it is undone. Block again whoever should be blocked, and end every login and agent connection, as the owner: `DELETE FROM user_session; DELETE FROM agent_grant;`
4. Point the app at the new database and run the smoke test.

**Not set up yet (owner):** where the copies are kept, which always-on computer or service runs the command every day, and a first rehearsal against a real copy. Do not keep them in GitHub: the repository is public. A managed database with its own backups (Cloud SQL, D16) can replace this.

## Changing secrets

- **App role password:** put a new password in `DATABASE_URL` and deploy; the release step sets it.
- **Owner password:** reset it in Neon, then update `MIGRATION_DATABASE_URL`.
- **Push keys:** make a new pair as in step 5 above; every phone then subscribes again.
- Changing the database passwords does not log users out.

## Locked-out managers

From your computer, with the branch's **owner** string. Each command asks which manager:

```
read -rs "URL?Owner connection string: " && DATABASE_URL="$URL" uv run python -m app.cli reset-manager-password; unset URL
```

For a blocked manager use `unblock` instead of `reset-manager-password`; one who also forgot the password needs both (README, "When every manager is locked out").

## Watching

- Neon: the month's compute hours and storage. The free plan stops the database when its monthly hours are used up.
- Render: the request log. Each line has a request id, which the app also returns in the `X-Request-ID` header.
- Do not point a monitor at `/api/health/db` more than a few times a day: it keeps the database awake. `/api/health` is free to poll.

**Staging watch** (`.github/workflows/staging-watch.yml`) runs the smoke test four times a day, and again five minutes later if it fails. It does nothing until the owner sets the address: in GitHub, **Settings > Secrets and variables > Actions > Variables > New repository variable**, name `STAGING_URL`, value the site's address with `https://`. Then try it once: **Actions > Staging watch > Run workflow**.

- GitHub emails a failed scheduled run to whoever last changed the schedule; check that **Settings > Notifications > Actions** is on for your account.
- It notices an outage within about six hours, not minutes: enough for a demonstration, not for production.
- GitHub pauses scheduled runs of a public repository after 60 days without activity; enable it again in **Actions**.

## Waiting for the owner

Only your Neon and Render accounts, or your login, can do these. Tick each one here and in `backlog.md` (slice 12) when done. Never paste a connection string or password into this file, an issue or a chat.

- [ ] **Region.** In Neon, the project's region is Europe (Frankfurt). In Render, the service's region is Frankfurt.
- [ ] **Database roles and connections** (staging). In Render's environment, `DATABASE_URL` has the user `aero_app`, a host containing `-pooler` and `sslmode=require`; `MIGRATION_DATABASE_URL` has the owner and a host without `-pooler`. The last deploy's log says "The app's role is ready."
- [ ] **One restore.** In Neon, create a **new** branch from the `staging` branch as it was an hour ago, check in its SQL editor that `SELECT count(*) FROM employee;` answers, then delete the new branch. Do not restore over `staging`. Write the date in `decisions.md` (D29).
- [ ] **Uptime monitor.** Watch `https://<address>/api/health` for the word `ok`, and `/api/health/db` no more than a few times a day. Checking `/api/health` more often than every 15 minutes also stops free staging from sleeping, which uses up free hours: check Render's limit first.
- [ ] **Times after logging in.** Open the main screens as `manager` and as a worker (published week, next week's planning, constraints, calendar), then read the `ms` of those requests in Render's log and add them to `decisions.md` (D29).
- [ ] **Trusted proxy count** (step 4.3 above), if not checked yet.
