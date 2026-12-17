# Public Pilot Operator Runbook

## Purpose

This runbook covers the minimum operator steps for the public pilot deployment on Render Free with Supabase PostgreSQL and ORCID sign-in.

Uploaded JSON files are parsed into `JSONData` rows. The original uploaded files are not retained after processing.

## HDF5 storage

New uploads store one compressed HDF5 image in each object's PostgreSQL row.
The image, access settings and sharing records commit together. Include the
binary column in backups and restores. The SQL `data` column on converted rows
contains just the identifier and title lookup. Use the application's authorized
JSON exports for complete objects. Uploaded HDF5 files are not accepted.

Migration `0023_object_hdf5` adds nullable columns. Old workers can finish
writing JSON during the build. New workers can read both formats. Keep the
conversion command out of the build since the previous release cannot read
encoded objects. Verify that every web and upload process is running the new
release before admitting new writes or converting historical rows.

For an existing installation, verify a database backup and free space for the
rewrite, then run a small batch using the deployed application settings.

```bash
python manage.py backfill_hdf5 --limit 25
```

Each record is locked and checked by decoding its image and comparing it to the
original parsed object before the JSON column is reduced. The command keeps
quota sizes, source digests, graph summaries, identifiers and access intact.
Check the reported remaining count, an authorized JSON export and an existing
Study selection. Finish the conversion with the same application version.

```bash
python manage.py backfill_hdf5 --all
```

On failure the affected record keeps its JSON and earlier commits remain
valid. Correct the reported error and rerun the command. Reruns skip encoded
rows. A zero remaining count means the conversion is complete. Space released
inside the database can be reused before the database file shrinks. Allow for
indexes, transaction logs and backups when planning storage.

To roll back this release, stop traffic and upload workers, verify a recent
backup and allow room for complete JSON. With the HDF5 application still
installed, run `python manage.py migrate pages 0022`. This reconstructs full
JSON before removing the binary columns. Start the previous release with
traffic still paused and verify a complete export before reopening access.
Rolling back application code alone would expose only partial objects to the
old application.

## Background Uploads

Gunicorn automatically loads `gunicorn.conf.py` with the existing Render start
command. It uses four web threads and starts one separate
`python manage.py process_upload_jobs` process. The master assigns both processes
the same temporary `UPLOAD_INSTANCE_ID`; do not configure a fixed value in Render.
An unexpected upload worker exit also stops the web service so Render can restart it.
No paid service, queue provider, storage account, or extra credentials are required.

The browser still submits one multipart request. The worker checks the entire
submission before saving any data objects, then validates and saves files in
order. Confirmed file results are committed in the same transaction as their data
objects and sharing notifications. Status endpoints require the uploading account.

Original files are held in private directories under `/tmp/fair-materials-uploads`
while processing. `UPLOAD_STAGING_ROOT` may select another private directory; it
must not be exposed as static or media content. Staging has a separate 512 MiB
instance budget and keeps 64 MiB of free disk space as a reserve. One account can
have one active submission. These resource checks do not increase the hosting
plan's memory, disk, or database capacity, or change the documented upload limits.

Navigating within the app preserves the active transfer and background processing.
After the server accepts a submission, its task and confirmed file results remain
in PostgreSQL. Render Free local storage is temporary: restarts, deployment,
instance shutdown, or lost worker heartbeats can interrupt unfinished files.
Such files are marked Unconfirmed and are never retried automatically; confirmed
files remain saved. New deployments cannot claim the previous instance's originals.
This does not promise continued transfer after closing or reloading the browser.

The worker removes original files after completion or interruption. Abandoned
receipts expire after one hour; orphan local directories are cleaned after that
interval when the worker is running. Processing has a 30 minute deadline checked
between work steps and before committing a file. Task reports expire after seven
days; deleting a report does not delete its data objects. No cleanup can run while
a free service is asleep, so raw files on temporary disk are otherwise removed by
the instance lifecycle.

For a local background upload check, use the configured project interpreter to
run Gunicorn with `DEBUG=True`, for example:

```bash
DEBUG=True .venv/bin/python -m gunicorn config.wsgi:application --bind 127.0.0.1:8001 --workers 1
```

Ordinary `manage.py runserver` does not start this background process. The original
form submission route remains available without the background JavaScript.

## Local Assistant Model

`build.sh` runs `manage.py prepare_assistant_model` after installing dependencies
and before static collection and migrations. This downloads only the pinned
public ONNX model and SentencePiece vocabulary (about 118 MiB combined); each
asset must match its stored size and SHA-256 digest before atomic replacement.
A failed download fails the new build. Repeated setup reuses verified files.
No Hugging Face account, token or paid model API is required. Keep
`.assistant-models/` out of Git and outside static/media serving.

Runtime matching makes no external requests. A web worker lazily loads one CPU
model and public example index on its first semantic question. Matching uses one
CPU thread, at most 128 tokens per question and a lock with a two-second wait
limit. Exact help buttons do not require the model. Missing files, load/inference
failure or a busy matcher return an explicit unavailable notice and usable help
categories. Runtime never attempts to repair or download assets.

Model memory belongs to each web worker; the upload processor does not load it.
Keep the existing single web worker unless the instance has capacity for more.
Local measurements are recorded in the assistant implementation spec; they do
not establish capacity for concurrent large uploads on Render Free. The model
does not change upload allowances or hosting capacity. After deployment, verify
`data form` → `format` → `which fields?`, then a new question such as
`I want to erase my old simulations`, and check memory/restart metrics alongside
ordinary uploads. A successful Git push is separate from a completed deployment.

## Render Environment Variables

Set these non-secret defaults in Render exactly as shown:

| Render key | Value |
| --- | --- |
| `PYTHON_VERSION` | `3.12.13` |
| `DEBUG` | `False` |
| `DB_ENGINE` | `postgresql` |
| `DB_PORT` | `5432` |
| `DB_SSLMODE` | `require` |
| `TRUSTED_PROXY_HOPS` | `1` |
| `ORCID_BASE_URL` | `https://orcid.org` |

Keep these generated or manually entered only in Render:

| Render key | Source |
| --- | --- |
| `SECRET_KEY` | Render generated value |
| `DB_HOST` | Supabase Session Pooler host |
| `DB_NAME` | `postgres` |
| `DB_USERNAME` | `postgres.<supabase-project-reference>` |
| `DB_PASS` | Supabase database password |
| `ORCID_CLIENT_ID` | ORCID developer application client ID |
| `ORCID_CLIENT_SECRET` | ORCID developer application client secret |
| `ORCID_REDIRECT_URI` | `https://<render-public-host>/settings/orcid/callback/` |

Optional host settings:

- Leave `ALLOWED_HOSTS` blank for the initial Render hostname only
- Leave `CSRF_TRUSTED_ORIGINS` blank for the initial Render hostname only
- If you add extra hostnames later, set them as comma-separated values and use HTTPS origins only

## Password recovery email

The login page's Forgot Password? link opens the email recovery flow. Django
provides tokens with a one hour lifetime, password validation and token
invalidation after a password or saved email changes. A successful reset does not
automatically sign the user in and invalidates that account's existing sessions
on their next request. Account ownership, profiles and ORCID links stay unchanged.

Render Free blocks outbound SMTP ports 25, 465 and 587. The production default is
therefore the Resend HTTPS backend, which uses the existing requests dependency.
See [Render's limitations](https://render.com/docs/free) and
[Resend domain verification](https://resend.com/docs/dashboard/domains/introduction).

Configure these in the Render service's environment, never in Git:

| Key | Value |
| --- | --- |
| `RESEND_API_KEY` | A send-only key for your verified sender domain |
| `DEFAULT_FROM_EMAIL` | `Materials Platform <accounts@your-verified-domain.example>` |
| `PASSWORD_RESET_BASE_URL` | Optional canonical HTTPS origin; defaults to `https://` plus `RENDER_EXTERNAL_HOSTNAME` |

The origin must have no credentials, query, fragment or path prefix. It keeps a
visitor's Host header out of production reset links. Disable email click tracking
for recovery mail. Provider credentials and message bodies are not included in
delivery errors. The backend does not follow redirects or automatically retry.

Until the sender, key and origin are configured, the form explains that recovery
email is temporarily unavailable; POST returns 503 for every account. Production
console, file and test mail backends cannot be used for recovery. Unknown,
inactive and passwordless accounts receive no message and get the same neutral
acknowledgement when delivery is enabled. The acknowledgement is not proof of
delivery; provider failures are recorded for the operator without exposing them
as an account lookup result.

Requests are limited to five per IP per 15 minutes and three per normalized email
per hour using the existing HMAC-backed database limiter. The email limit returns
the same acknowledgement without another send. No background delivery queue is
provided: the request performs the provider call with a ten second timeout.
Eligible and unknown addresses therefore have different response timings even
though their acknowledgement pages are identical. This is a remaining account
enumeration risk constrained by the request limits. Eliminating the timing
channel requires durable background delivery, not artificial delays or threads
that can lose requests during a restart.

On another host, select `django.core.mail.backends.smtp.EmailBackend` using
`EMAIL_BACKEND`, then set `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
`EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` and `EMAIL_USE_SSL`. Production requires
exactly one of TLS or SSL; plaintext SMTP is unavailable. The default port is 587
with TLS. This does not bypass Render Free's port restrictions. The recovery
form logs a generic failure for all mail transports without recipient addresses,
provider diagnostics or exception tracebacks.

Before announcing real email delivery, send a deliberate test to an authorized
test recipient through the public form, open the email, change the test account's
password, verify login with the new password and verify that the old link fails.
Local mail-outbox tests do not prove inbox delivery. Accounts without a usable
saved email can use an already connected ORCID identity or an established
administrator contact; matching email addresses never merge accounts.

## Supabase Session Pooler Mapping

Copy the Supabase Session Pooler values into Render like this:

| Supabase field | Render key |
| --- | --- |
| Host | `DB_HOST` |
| Port `5432` | `DB_PORT` |
| Database `postgres` | `DB_NAME` |
| User `postgres.<project-reference>` | `DB_USERNAME` |
| Password | `DB_PASS` |
| SSL mode `require` | `DB_SSLMODE` |

Use the IPv4 Session Pooler, not a direct connection string. Do not commit, print, or paste real secrets into repository files.

## ORCID Configuration

The production ORCID base URL is `https://orcid.org`.

The callback must match exactly, including HTTPS and the trailing slash:

```text
https://<render-public-host>/settings/orcid/callback/
```

Set the same exact URL in both:

- Render `ORCID_REDIRECT_URI`
- ORCID Developer Tools redirect URI configuration

## First Administrator Creation

Create the first administrator only from a trusted local shell that uses the same production Supabase connection as Render.

Do not put `SECRET_KEY`, `DB_PASS`, or the administrator password on the command line. Command-line arguments can leak into shell history and process listings. Even environment variables can be visible to other trusted processes under the same account while the command is running, so use a trusted local shell, keep the session private, and unset secrets immediately afterward.

ORCID credentials are not needed for `createsuperuser`.

Example local flow with placeholders only:

```bash
cd /absolute/path/to/public-pilot

read -rp "Supabase Session Pooler host: " DB_HOST
read -rp "Supabase DB username (postgres.<project-reference>): " DB_USERNAME
read -rsp "Supabase DB password: " DB_PASS
echo

SECRET_KEY="$(
  .venv/bin/python - <<'PY'
import secrets
print(secrets.token_urlsafe(50))
PY
)"

export DEBUG=False
export SECRET_KEY
export DB_ENGINE=postgresql
export DB_HOST
export DB_PORT=5432
export DB_NAME=postgres
export DB_USERNAME
export DB_PASS
export ALLOWED_HOSTS='<render-public-host>'
export CSRF_TRUSTED_ORIGINS='https://<render-public-host>'

.venv/bin/python manage.py createsuperuser

unset DB_PASS SECRET_KEY DB_HOST DB_USERNAME
```

Do not add any public bootstrap route for administrator creation.

## Free-Tier Pilot Caveats

- Render Free can sleep after idle time, so the first request after inactivity can be slow
- Supabase Free can pause low-activity projects
- Neither free tier provides a production-grade uptime or backup guarantee for this pilot
- No pilot data should be assumed recoverable if the Supabase project is deleted

## Before Ending the Pilot

Before intentionally ending the pilot, export the database or explicitly accept deletion of the trial data.

Minimum expectation:

1. Create a full PostgreSQL export from Supabase
2. Store the export in an operator-controlled location
3. Confirm whether the pilot data should be retained or deleted

## Smoke Test Sequence

### Local PostgreSQL verification

SQLite development checks do not exercise PostgreSQL row locks. Before releasing
collection changes, run the collection tests against a separate local PostgreSQL
instance with a role that can create test databases. Use synthetic records only.
Create a base database whose name starts with `collection_test_`, for example
`collection_test_graph`, and use the project's configured interpreter:

```bash
DEBUG=True LOCAL_POSTGRES_PORT=55439 LOCAL_POSTGRES_DB=collection_test_graph \
LOCAL_POSTGRES_USER=collection_test CHARTJS_TEST_BUNDLE=/tmp/ronak-chart.js \
.venv/bin/python manage.py test apps.pages.test_research_collections \
  apps.pages.test_collection_navigation apps.pages.test_collection_graph \
  apps.pages.test_collection_browser --settings=config.settings_postgres_test --noinput
```

Choose the port and role of the local instance; `55439` is an example. If that role
requires a password, provide `LOCAL_POSTGRES_PASSWORD` only in the process
environment. The test settings force `DEBUG=True`, disable loading `.env`, fix the
host to `127.0.0.1`, and ignore production `DB_*` variables. Missing local settings
or an unrelated database name abort before a connection. Django creates a separate
`test_<LOCAL_POSTGRES_DB>` database for the run and removes it afterward. Do not
point a tunnel at a production database or reuse a database containing real data.

Keep both PostgreSQL concurrency evidence and ordinary SQLite/browser results.
These local checks do not establish Render capacity or confirm a completed hosted
deployment; verify the running release and its authenticated workflow separately.

### Hosted workflow

Run this sequence in two stages:

First deployment:

1. Register a new local account
2. Log in with username and password
3. Log in with ORCID
4. Upload a valid JSON file
5. Search for the uploaded object
6. Share a private object with another user
7. Export selected data

Then run one deliberate redeploy for the persistence check:

8. Trigger a redeploy
9. Confirm the created account still exists
10. Confirm the uploaded/shared data still exists

For later redeploys, repeat the persistence tail and spot checks from steps 8 to 10 rather than repeating the full first-deployment flow every time.

## Operational Notes

- Production requires `DEBUG=False`, a non-default `SECRET_KEY`, and all required `DB_*` values
- The application stores parsed data objects in PostgreSQL with SSL required
- Render builds install dependencies, prepare the model, run `collectstatic --clear` and apply migrations. They then run `python manage.py backfill_collection_summaries --all` and `python manage.py backfill_graph_facets --all` in that order
- Both preparation commands resume after interruption. Check that the final command reports zero records waiting for indexing. If a scope includes unindexed records, Related data returns HTTP 503 with an indexing message until preparation finishes. Rerun the commands if records were changed during the build
- Static collection clears generated output before copying current sources, so cached timestamps cannot retain old JavaScript or CSS
- The application should not be used as a long-term archival store during the free pilot
