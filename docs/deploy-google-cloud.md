# Running on Google Cloud in Tel Aviv (D32)

For real staff, once the organization approves (D16). **Nothing here has been run.** Commands and facts were checked against Google's documentation on 2026-12-10 where marked ✓; the rest is untested and is marked ✗. Rehearse the whole guide with made-up data before any real data goes in.

## What gets built

| Part | Google service | Notes |
|---|---|---|
| The app (web, API and jobs) | Cloud Run service | the existing `Dockerfile` |
| Database changes at each release | Cloud Run job | `python -m app.release` |
| Database | Cloud SQL for PostgreSQL 16 | daily backups and restore to a point in time |
| Passwords and keys | Secret Manager | |
| The image | Artifact Registry | |

All in `me-west1`. ✓ Cloud Run (price tier 1), Cloud SQL and Secret Manager are offered there. ✗ Artifact Registry: check its locations page. Cloud Run cannot use Secret Manager's regional secrets ✓, so secrets are replicated automatically and may be stored outside Israel. They hold database passwords and keys, not staff data.

**No custom domain directly:** ✓ Cloud Run domain mappings are not offered in `me-west1`. The app gets a `run.app` address. An own domain needs a load balancer, at extra cost, and then step 7 again.

## Cost

✗ **Not verified:** Google's price pages could not be read. Price these in the [calculator](https://cloud.google.com/products/calculator) for Tel Aviv before deciding: one Cloud Run instance that is always on with CPU always allocated (1 vCPU, 1 GiB), the smallest suitable Cloud SQL instance with storage and backups, and Artifact Registry. The app's owner set a limit of $30 a month (D12); this setup may well exceed it.

## 1. Once: project and services

Create a project with billing in the **organization's** Google Cloud account, install `gcloud`, then:

```
PROJECT=<project id>
REGION=me-west1
IMAGE=$REGION-docker.pkg.dev/$PROJECT/aero/app
gcloud config set project $PROJECT
gcloud services enable run.googleapis.com sqladmin.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com   # ✗
gcloud artifacts repositories create aero --repository-format=docker --location=$REGION   # ✓
```

## 2. Once: database

```
gcloud sql instances create aero-db --database-version=POSTGRES_16 --edition=enterprise \
  --tier=db-g1-small --region=$REGION --backup-start-time=01:00 --enable-point-in-time-recovery
gcloud sql databases create aero --instance=aero-db
OWNER_PASSWORD=$(openssl rand -hex 24); APP_PASSWORD=$(openssl rand -hex 24)
gcloud sql users create aero_owner --instance=aero-db --password="$OWNER_PASSWORD"
```

- `--edition=enterprise` matters: PostgreSQL 16 otherwise gets Enterprise Plus, which has no small machines. ✓
- ✓ Shared machines such as `db-g1-small` carry **no uptime guarantee**. If the organization needs one, choose a dedicated machine with `--availability-type=regional` ✗, which costs much more.
- Do **not** create `aero_app` with `gcloud`: users made that way get wide rights ✓, and the release refuses them. The release creates it.

## 3. Once: secrets and accounts

The app and the release get separate service accounts, so the running app cannot read the database owner's password (an improvement on D14's limit).

```
INSTANCE=$PROJECT:$REGION:aero-db
printf 'postgresql://aero_app:%s@/aero?host=/cloudsql/%s' "$APP_PASSWORD" "$INSTANCE" | gcloud secrets create database-url --data-file=-   # ✗
printf 'postgresql://aero_owner:%s@/aero?host=/cloudsql/%s' "$OWNER_PASSWORD" "$INSTANCE" | gcloud secrets create migration-database-url --data-file=-
unset OWNER_PASSWORD APP_PASSWORD

gcloud iam service-accounts create aero-app          # ✗
gcloud iam service-accounts create aero-release
for SA in aero-app aero-release; do
  gcloud projects add-iam-policy-binding $PROJECT --role=roles/cloudsql.client \
    --member=serviceAccount:$SA@$PROJECT.iam.gserviceaccount.com
  gcloud secrets add-iam-policy-binding database-url --role=roles/secretmanager.secretAccessor \
    --member=serviceAccount:$SA@$PROJECT.iam.gserviceaccount.com
done
gcloud secrets add-iam-policy-binding migration-database-url --role=roles/secretmanager.secretAccessor \
  --member=serviceAccount:aero-release@$PROJECT.iam.gserviceaccount.com
```

For phone notifications, also store the two keys from `python -m app.cli push-keys` as secrets, let `aero-app` read them, and add `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` and `VAPID_SUBJECT` in step 5.

## 4. Each release: build and update the database

From a clean copy of `main` that passed CI:

```
TAG=$(git rev-parse --short HEAD)
gcloud builds submit --tag $IMAGE:$TAG      # ✓
gcloud run jobs deploy aero-release --image=$IMAGE:$TAG --region=$REGION \
  --service-account=aero-release@$PROJECT.iam.gserviceaccount.com \
  --set-cloudsql-instances=$INSTANCE --command=python --args=-m,app.release \
  --set-secrets=DATABASE_URL=database-url:latest,MIGRATION_DATABASE_URL=migration-database-url:latest \
  --max-retries=0   # ✓
gcloud run jobs execute aero-release --region=$REGION --wait     # ✓
```

**Go on only if the job succeeded** and its log says "The app's role is ready." ✗ If it fails on rights in schema `public`, connect as `aero_owner` (step 6) and run `ALTER DATABASE aero OWNER TO aero_owner;`, then run the job again.

## 5. Each release: the app

```
gcloud run deploy aero --image=$IMAGE:$TAG --region=$REGION \
  --service-account=aero-app@$PROJECT.iam.gserviceaccount.com \
  --set-cloudsql-instances=$INSTANCE --set-secrets=DATABASE_URL=database-url:latest \
  --set-env-vars=TRUSTED_PROXY_HOPS=1 \
  --cpu=1 --memory=1Gi --min-instances=1 --max-instances=2 --no-cpu-throttling \
  --timeout=300 --allow-unauthenticated   # ✓
```

- `--min-instances=1` with `--no-cpu-throttling` keeps the job worker running between requests (D12) ✓. Without them reminders and notifications are late or lost until someone opens the app.
- `--allow-unauthenticated` lets browsers reach the app; the app does its own login.
- **First time only:** the address is known after the first deploy. Set it, or every change is refused: `gcloud run services update aero --region=$REGION --update-env-vars=APP_ORIGIN=https://<the address>`. Add `APP_ORIGIN` to `--set-env-vars` above for later releases.
- Never set `MIGRATE_ON_START` here: the job does it.

Then: `uv run python scripts/smoke.py https://<address>`.

## 6. Once: the first manager

`create-manager` asks questions, so run it from your computer through Google's [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy) ✗:

```
cloud-sql-proxy $PROJECT:$REGION:aero-db --port 5433     # in a second window
read -rs "URL?postgresql://aero_owner:<password>@localhost:5433/aero : " && DATABASE_URL="$URL" uv run python -m app.cli create-manager; unset URL
```

The owner's password is in Secret Manager. Never run `demo-data` here.

## 7. Once: checks before real data

- [ ] **Proxy count.** From a phone, try one wrong password, then in Cloud SQL Studio: `SELECT * FROM address_attempt;`. The address must be the phone's public one. If not, raise `TRUSTED_PROXY_HOPS` and repeat. ✗ Google does not document what a `run.app` address adds to this header, so this check is required.
- [ ] **Request logs.** Cloud Run logs every request by itself ✓. Those logs likely hold users' addresses and the paths asked for ✗. Decide with the privacy officer how long they are kept and where (Cloud Logging's default storage may be outside Israel ✗), or exclude them. The app's own log holds no address (D13).
- [ ] **A restore.** Clone the database to a point an hour ago, check it answers, delete the clone. ✗
- [ ] **A reminder arrives** after an hour with nobody using the app: the worker is alive.
- [ ] **Times.** "Compute options" for a full week finishes well within the 60-second limit (D30).
- [ ] **Alerts.** Point the `STAGING_URL`-style watch, or a Cloud Monitoring uptime check on `/api/health`, at the new address, and set a billing budget alert.

## Rolling back

```
gcloud run revisions list --service=aero --region=$REGION                      # ✗
gcloud run services update-traffic aero --region=$REGION --to-revisions=<revision>=100
```

The database is not rolled back; migrations stay compatible with the previous version (`docs/runbook.md`).
