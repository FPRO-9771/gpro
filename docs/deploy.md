# Deployment (Google Cloud Run)

GPRO runs on Google Cloud Run. This is the one document for deploying it,
looking after its database and rebuilding it from nothing.

| | |
|---|---|
| Site | https://cnc.fpro.team |
| Direct address | https://gpro-941125348169.us-central1.run.app |
| Cloud Run service | `gpro` |
| Google Cloud project | `fpro-web` |
| Region | `us-central1` |
| Google account | `admin@fpro.team` |
| Database bucket | `gs://fpro-web-gpro-db` |

ScoutPro (`scoutpro`, scout.fpro.team) lives in the same project and is set up
the same way.

**Every `gcloud` command needs `--account admin@fpro.team --project fpro-web`.**
Do not change the machine's gcloud defaults; they belong to other work. The
commands below use this shorthand:

```bash
G="--account admin@fpro.team --project fpro-web"
```

(In zsh write `$=G` where the commands say `$G`, or paste the two flags in full.)

## Deploy a new version

1. Commit the work and run the tests (`pytest`).
2. Back up the live database (see [Back up](#back-up)).
3. From the repository folder:

   ```bash
   gcloud run deploy gpro --source . --region us-central1 $G
   ```

4. Open https://cnc.fpro.team and check the parts list loads.

That is all. The command uploads the folder, builds it and switches traffic to
the new version. Settings from earlier deploys (memory, bucket, environment
variables) are kept, so they are not repeated here.

Things to know:

- **What gets uploaded** is the folder as it is on disk, minus what
  `.gcloudignore` lists. Uncommitted changes go too, so deploy from a clean
  checkout. `gcloud meta list-files-for-upload` shows the list.
- **Migrations run on startup**, before the site takes traffic. If one fails,
  the new version never starts, the old version keeps serving, and the saved
  database is untouched.
- **A deploy is a restart.** The site is briefly slow or answers "Rate
  exceeded" while the new instance starts; that passes in a few seconds.
- **Deploy when nothing is being sent to a 3D printer.** A print sent in the few seconds of the switch can be
  lost from GPRO's list. It still prints, and GPRO says to go and look.
- **`seed_data.py` does not run in production.** It would re-add default tools
  the team has deleted.

### The slicer

3D printing needs a second service, which makes the print files
(`docs/architecture/README-PRINTING.md`). Deploy it again only when `slicer/` changes.
**These steps have not been run yet** (25 December 2026).

```bash
IMAGE=us-central1-docker.pkg.dev/fpro-web/cloud-run-source-deploy/gpro-slicer:$(git rev-parse --short HEAD)
gcloud builds submit --config slicer/cloudbuild.yaml --substitutions _IMAGE=$IMAGE $G .
gcloud run deploy gpro-slicer --image $IMAGE --region us-central1 $G \
  --no-allow-unauthenticated --concurrency 1 --max-instances 2 --cpu 2 --memory 2Gi --timeout 300
```

The first time only, let GPRO call it, and tell GPRO where it is:

```bash
gcloud run services add-iam-policy-binding gpro-slicer --region us-central1 $G \
  --member serviceAccount:941125348169-compute@developer.gserviceaccount.com --role roles/run.invoker
gcloud run services update gpro --region us-central1 $G \
  --update-env-vars SLICER_URL=<the slicer's https address>,PRINT_FILES_DIR=/mnt/gprodb/prints
```

It costs nothing while nobody is slicing. Without `SLICER_URL` the rest of GPRO works, and
"Get it ready" says there is no slicer.

### If a deploy fails

Read the startup log of the newest revision:

```bash
gcloud logging read 'resource.type="cloud_run_revision" AND resource.labels.service_name="gpro"' \
  --limit 60 --freshness 30m --format="value(textPayload)" $G
```

### Go back to the previous version

```bash
gcloud run revisions list --service gpro --region us-central1 $G
gcloud run services update-traffic gpro --region us-central1 --to-revisions <revision>=100 $G
```

If the failed version had already changed the database, also restore the
backup taken before the deploy (see [Restore](#restore)).

## How it works

There is no Dockerfile. Cloud Run builds the app from source using these files:

| File | Purpose |
|---|---|
| `Procfile` | The start command (below) |
| `.python-version` | `3.13`; picks the Python version for the build |
| `requirements.txt` | Dependencies; must include `gunicorn` |
| `.gcloudignore` | What stays out of the upload (`.venv/`, `.git/`, `tests/`, `docs/`, `.env`, `*.db`, ...) |
| `web/db_backup.py` | Keeps the database across restarts (below) |

The start command, in order:

1. `python -m web.db_backup restore` - copy the saved database from the bucket
2. `flask db upgrade` - run any new migrations
3. `python -m web.db_backup save` - copy the result back to the bucket
4. `gunicorn --workers 1 --threads 8` - serve the site

### The database

The database is one SQLite file. Cloud Run's disk is wiped on every restart,
so the file is kept in a bucket:

- The live copy is a local file: `DATABASE_URL=sqlite:////tmp/gpro.db`
- The bucket is mounted as a folder at `/mnt/gprodb`, and the saved copy is
  `DB_SAVE_PATH=/mnt/gprodb/gpro.db`
- On startup the saved copy is copied down. After every request that changed
  data, a snapshot is copied back up before the response is sent
- If the bucket is not mounted the app refuses to start, so an empty database
  can never overwrite the real one

**The service must stay at one instance and one gunicorn worker.** Two copies
of the app would each hold their own database and overwrite each other's
saves. Never raise `--max-instances` or `--workers` without first moving to a
real database server (Cloud SQL).

### Service settings

- 1 CPU, 1 GiB memory (512 MiB until 3D printing, which draws pictures), second-generation execution environment, startup CPU
  boost, at most 1 instance
- Open to the public (`--no-invoker-iam-check`); the app's own sign-in is
  the only gate (see "Sign-in" below)
- Runs as the project's default compute service account
  (`941125348169-compute@developer.gserviceaccount.com`), which has
  `roles/storage.objectUser` on the bucket
- The bucket is private, with object versioning on

Environment variables on the service:

| Variable | Value |
|---|---|
| `FLASK_ENV` | `production` |
| `SECRET_KEY` | Random; signs login sessions |
| `DATABASE_URL` | `sqlite:////tmp/gpro.db` |
| `DB_SAVE_PATH` | `/mnt/gprodb/gpro.db` |
| `ONSHAPE_ACCESS_KEY`, `ONSHAPE_SECRET_KEY` | Secret: the Onshape API key. Without them nothing can be read from Onshape. Give the site a key of its own, not the one in anyone's `.env`, able to read and write but not delete |
| `ONSHAPE_SAVE_DIR` | A folder on the mounted bucket, e.g. `/mnt/gprodb/onshape`. The copy of Onshape is kept here; without it every restart loses it and spends calls copying it again |
| `SLICER_URL` | The slicer's address ("The slicer", above) |
| `PRINT_FILES_DIR` | A folder on the mounted bucket, e.g. `/mnt/gprodb/prints`, for 3D models and print files |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | Secret: the FPRO sites' shared OAuth client for Google sign-in |

Change one with (this restarts the site):

```bash
gcloud run services update gpro --region us-central1 --update-env-vars NAME=value $G
```

## Sign-in

Everyone signs in, as a user a mentor has added under Settings > Users: with their
Google account (any domain), or with a username and password the mentor sets. How it
works is in `docs/architecture/README-SERVER.md`.

**Google's side.** The FPRO sites share one OAuth client, named "FPRO", in the Google
Cloud console for project `fpro-web` (Google Auth Platform > Clients; sign in as
`admin@fpro.team`). ScoutPro uses the same one (its `docs/mcp.md`). It is of type "Web
application". People signing in see the app name "FPRO Robotics" (Branding). Each site
adds its own redirect addresses to the client's list; GPRO's are:

- `https://cnc.fpro.team/login/google/callback`
- `http://localhost:5001/login/google/callback` (development; macOS keeps port 5000
  for AirPlay, so run `flask run --debug --port 5001`)
- `http://localhost:5002/login/google/callback` (a second copy running beside the
  first, e.g. from a worktree)

Google only sends someone back to an address on that list, so a new site or port
means adding one. Changing the client's secret means updating it on every site.

**Who Google lets through.** The app is published ("In production" under Google Auth
Platform > Audience, since 2026-12-14), user type External, so anyone with a Google
account can reach the sign-in and GPRO's own user list decides who gets in. Publishing
needed a home page and a privacy policy on the Branding page: `https://fpro.team` and
`https://fpro.team/privacy` (the page is in the `fpro-website` repo and covers every
FPRO site; keep it true when a site starts storing something new). No logo is set,
because uploading one sends the app to Google for review. Sign-in asks only for name
and email, which needs no review. If the status is ever put back to "Testing", only
the listed test users can sign in.

Its id and secret go in `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` (`.env` in
development). Without them the Google button is not shown and only usernames and
passwords work.

**Mentors** are users with the mentor box ticked, and the Users page is the only
place that changes. No setting names them. There is always at least one, because a
mentor can't remove themselves or stop being a mentor themselves.

**The first mentor of a new database** is added to the database file before it goes
to the bucket ("Rebuild from nothing", step 2), from the command line:

```bash
export DATABASE_URL=sqlite:////absolute/path/gpro.db
flask db upgrade
flask add-user "Your Name" --email you@example.com --mentor
```

The same command is the way back in if the only mentor can no longer sign in: run it
on a downloaded copy of the database, then put the copy in place as a restore
("Restore").

- A forgotten password is set again by a mentor on the Users page. The site sends no
  email.
- Changing `SECRET_KEY` signs everyone out.
- Wrong-password lockouts are kept in memory and are forgotten on a restart.

## Database tasks

### Back up

Do this before every deploy and before any bulk change to the data:

```bash
gcloud storage cp gs://fpro-web-gpro-db/gpro.db \
  gs://fpro-web-gpro-db/backups/gpro-$(date +%Y%m%d-%H%M).db $G
```

`backups/` also holds the data as it left Heroku on 2026-12-07:
`heroku-postgres-20261207.dump` (the Postgres dump) and
`gpro-heroku-import-20261207.db` (the SQLite file made from it).

### Look at the data

Download a copy and open it; never edit the bucket's file directly.

```bash
gcloud storage cp gs://fpro-web-gpro-db/gpro.db /tmp/gpro-copy.db $G
sqlite3 /tmp/gpro-copy.db
```

To change live data, use the site or its API (`POST /api/ops/<name>`), so the
change goes through the app and is saved properly.

### Restore

A running instance saves its own copy over the bucket's, so the order matters:

1. Copy the backup over the saved database:

   ```bash
   gcloud storage cp gs://fpro-web-gpro-db/backups/<backup>.db gs://fpro-web-gpro-db/gpro.db $G
   ```

2. Straight away, restart the site so it loads that file, before anyone
   changes data on the old instance:

   ```bash
   gcloud run services update gpro --region us-central1 --update-labels restored=$(date +%Y%m%d-%H%M) $G
   ```

3. Check the site shows the restored data.

### Bring data in from another database

`scripts/copy_database.py` copies every row from one database into an empty
one at the same migration. This is how the data came off Heroku Postgres:

```bash
export DATABASE_URL=sqlite:////absolute/path/gpro.db
flask db upgrade <migration the source is at>
python scripts/copy_database.py "$SOURCE_URL" "$DATABASE_URL"
flask db upgrade
```

Then put the file in place the same way as a restore.

## Rebuild from nothing

Only needed if the service or bucket is deleted. With the bucket gone, start
from a backup copy of the database.

```bash
# 1. The bucket: private, versioned, writable by the service
gcloud storage buckets create gs://fpro-web-gpro-db --location us-central1 \
  --uniform-bucket-level-access --public-access-prevention $G
gcloud storage buckets update gs://fpro-web-gpro-db --versioning $G
gcloud storage buckets add-iam-policy-binding gs://fpro-web-gpro-db \
  --member serviceAccount:941125348169-compute@developer.gserviceaccount.com \
  --role roles/storage.objectUser $G

# 2. The database. It must hold at least one mentor, or nobody can sign in
#    (see "Sign-in"). To start empty, make one locally first: flask db upgrade,
#    python seed_data.py, flask add-user ... --mentor
gcloud storage cp /path/to/gpro.db gs://fpro-web-gpro-db/gpro.db $G

# 3. The service
gcloud run deploy gpro --source . --region us-central1 $G \
  --no-invoker-iam-check --max-instances 1 --cpu 1 --memory 512Mi \
  --execution-environment gen2 --cpu-boost \
  --add-volume name=gprodb,type=cloud-storage,bucket=fpro-web-gpro-db \
  --add-volume-mount volume=gprodb,mount-path=/mnt/gprodb \
  --set-env-vars FLASK_ENV=production,SECRET_KEY=$(python3 -c "import secrets;print(secrets.token_hex(32))"),DATABASE_URL=sqlite:////tmp/gpro.db,DB_SAVE_PATH=/mnt/gprodb/gpro.db,GOOGLE_CLIENT_ID=<id>,GOOGLE_CLIENT_SECRET=<secret>

# 4. The domain
gcloud beta run domain-mappings create --service gpro --domain cnc.fpro.team \
  --region us-central1 $G
```

The domain also needs a DNS record where fpro.team's DNS is managed:
`cnc CNAME ghs.googlehosted.com.` The certificate is issued by Google and can
take up to an hour after the record exists; until then the address does not
load.

Two mistakes to avoid, both made the first time:

- Without the `storage.objectUser` grant the app can read the database but not
  save it, and fails on startup with `PermissionError`.
- `--allow-unauthenticated` is refused in this project; use
  `--no-invoker-iam-check` to open the site to the public.

## History

GPRO ran on Heroku (app `fpro-gpro`, Heroku Postgres) until 2026-12-07, when
the data was moved here and the Heroku app was deleted.
