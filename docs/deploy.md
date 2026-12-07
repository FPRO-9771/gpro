# Deployment (Google Cloud Run)

GPRO runs on Cloud Run: service `gpro`, project `fpro-web`, region `us-central1`,
served at gpro.fpro.team (https://gpro-941125348169.us-central1.run.app).
There is no Dockerfile; Cloud Run builds from source. ScoutPro is deployed the
same way.

## Files that make it work

- `Procfile` - the start command: restore the database, run migrations, save,
  then start gunicorn with one worker
- `.python-version` - `3.13`, which the build uses to pick the Python version
- `requirements.txt` - must include `gunicorn`
- `.gcloudignore` - keeps `.venv/`, `.git/`, `tests/`, `.env`, `*.db` and
  similar out of the upload

## Deploy

From a clean `main`:

```bash
gcloud run deploy gpro --source . --region us-central1 \
  --account admin@fpro.team --project fpro-web
```

Pass `--account` and `--project` on every command rather than changing the
gcloud defaults. Migrations run on startup; a migration that fails stops the
new revision from starting and leaves the saved database untouched.

## Database: SQLite kept in a bucket

Cloud Run's disk does not last, so:

- The live database is a local file: `DATABASE_URL=sqlite:////tmp/gpro.db`
- Bucket `fpro-web-gpro-db` is mounted at `/mnt/gprodb`, with
  `DB_SAVE_PATH=/mnt/gprodb/gpro.db`
- `web/db_backup.py` copies the saved file down on startup and copies a
  snapshot back after every request that changed data. It refuses to start if
  the mount is missing, so an empty database never overwrites the real one
- This only works with **one instance and one gunicorn worker**; two would
  overwrite each other's saves

Back up before a release:

```bash
gcloud storage cp gs://fpro-web-gpro-db/gpro.db \
  gs://fpro-web-gpro-db/backups/gpro-$(date +%Y%m%d-%H%M).db \
  --account admin@fpro.team --project fpro-web
```

## Service settings

- 1 CPU, 512 MiB, second-generation execution environment, at most 1 instance
- Environment variables: `FLASK_ENV=production`, `SECRET_KEY`, `DATABASE_URL`,
  `DB_SAVE_PATH`, and optionally `APP_PASSWORD`. Changing one starts a new
  revision, which is a restart

## First-time setup

```bash
gcloud storage buckets create gs://fpro-web-gpro-db --location us-central1 \
  --account admin@fpro.team --project fpro-web

# The service runs as the default compute service account; let it write the bucket
gcloud storage buckets add-iam-policy-binding gs://fpro-web-gpro-db \
  --member serviceAccount:941125348169-compute@developer.gserviceaccount.com \
  --role roles/storage.objectUser --account admin@fpro.team --project fpro-web

gcloud run deploy gpro --source . --region us-central1 \
  --account admin@fpro.team --project fpro-web \
  --no-invoker-iam-check --max-instances 1 --memory 512Mi --execution-environment gen2 --cpu-boost \
  --add-volume name=gprodb,type=cloud-storage,bucket=fpro-web-gpro-db \
  --add-volume-mount volume=gprodb,mount-path=/mnt/gprodb \
  --set-env-vars FLASK_ENV=production,SECRET_KEY=...,DATABASE_URL=sqlite:////tmp/gpro.db,DB_SAVE_PATH=/mnt/gprodb/gpro.db

gcloud beta run domain-mappings create --service gpro --domain gpro.fpro.team \
  --region us-central1 --account admin@fpro.team --project fpro-web
```

The domain mapping needs a DNS record: `gpro CNAME ghs.googlehosted.com.`

The bucket is private, with object versioning on. The original Heroku data is in
`backups/` (a Postgres dump and the SQLite file made from it).

## Moving data in from another database

`scripts/copy_database.py` copies every row from one database to another at the
same migration. This is how the data came off Heroku Postgres:

```bash
export DATABASE_URL=sqlite:////absolute/path/gpro.db
flask db upgrade <migration the source is at>
python scripts/copy_database.py "$SOURCE_URL" "$DATABASE_URL"
flask db upgrade
gcloud storage cp /absolute/path/gpro.db gs://fpro-web-gpro-db/gpro.db \
  --account admin@fpro.team --project fpro-web
```

Upload only while the service is stopped or before its first deploy: a running
instance saves its own copy over the bucket's.
