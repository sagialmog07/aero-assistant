# Runbook

How to put Aero-Assistant in the cloud and look after it. The choices behind it are in `decisions.md` (D11 to D14, D21). For now only **staging** exists, a demonstration with made-up data (D21); the production steps stay below for when an organization takes the app into use. Secrets are typed into Neon, Render or your own terminal, never into a file in this repository or a chat.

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

1. `https://<address>/api/health` and `/api/health/db` answer `{"status":"ok"}`.
2. Log in as `manager`. `https://<address>/api/docs` answers "not found".
3. **The trusted proxy count.** From your phone, try to log in once with a wrong password. In Neon's SQL editor (same branch) run `SELECT * FROM address_attempt;`. The address must be your phone's public address (search "what is my IP" on it). If it is some other address, raise `TRUSTED_PROXY_HOPS` by one in `render.yaml` and repeat. Too low makes everyone share one limit; too high lets a client fake its address.
4. On a phone, open the address and "Add to Home Screen".
5. Go through the main screens as `manager` and as a worker: the published week, next week's planning with the three options, constraints, the calendar.
6. Note how long the first page takes after staging slept, and a normal page after it; record both in `decisions.md` (backlog, slice 12).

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
2. Wake staging (the first load takes about a minute) and try what changed.
3. Production (later): in Render, open the production service, **Manual Deploy > Deploy latest commit**. The release step (`python -m app.release`) runs first; if it fails, the old version keeps running.

**Migrations must work with the previous version too** (add before you remove), so that a release can be rolled back and so that the old version keeps working while the new one starts.

## Rolling back

In Render, open the service, find the last good deploy under **Events**, and choose **Rollback**. The database is not rolled back; that is why migrations stay compatible.

## Restoring data

Neon can restore a branch to an earlier moment (**Backup & Restore**), but the free plan reaches back only a few hours. Restore into a **new** branch first, check it, and only then point the app at it.

**Open (D12):** before real staff rely on the app, choose a longer restore window (a paid Neon plan) or a daily encrypted backup, and rehearse one restore.

## Changing secrets

- **App role password:** put a new password in `DATABASE_URL` and deploy; the release step sets it.
- **Owner password:** reset it in Neon, then update `MIGRATION_DATABASE_URL`.
- Changing either does not log users out.

## Locked-out managers

From your computer, with the branch's owner string as above, run `reset-manager-password` or `unblock` instead of `create-manager` (README, "When every manager is locked out").

## Watching

- Neon: the month's compute hours and storage. The free plan stops the database when its monthly hours are used up.
- Render: the request log. Each line has a request id, which the app also returns in the `X-Request-ID` header.
- Do not point a monitor at `/api/health/db` more than a few times a day: it keeps the database awake. `/api/health` is free to poll.
