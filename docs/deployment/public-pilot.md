# Public Pilot Operator Runbook

## Purpose

This runbook covers the minimum operator steps for the public pilot deployment on Render Free with Supabase PostgreSQL and ORCID sign-in.

Uploaded JSON files are parsed into `JSONData` rows. The original uploaded files are not retained after processing.

Before opening registration, complete the [release checks](../qa/2026-12-17-release-readiness.md).
Use approved test inboxes and synthetic records. Do not copy production data to
an unmanaged workstation.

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

To roll back to an application from before HDF5, stop traffic and upload workers, verify a recent
backup and allow room for complete JSON. With the HDF5 application still
installed, run `python manage.py migrate pages 0022`. This reconstructs full
JSON before removing the binary columns. Start the previous release with
traffic still paused and verify a complete export before reopening access.
Rolling back application code alone would expose only partial objects to the
old application.

Restoring an application from before migration `0024` also removes the session
and email safeguards. Keep external traffic disabled during any such rollback.
Reconcile account changes, invalidate old sessions and restore verification
requirements before reopening. Never rely on reverting the Git revision alone.

## Upload capacity

Configure positive whole values on the web service and its worker. Settings
ending in `_MIB` use MiB. The database budget uses exact bytes.
The file limit must fit within the request limit and the request limit within
the staging budget. Restart both processes together after changing settings.

| Variable | Default | Scope |
| --- | ---: | --- |
| `UPLOAD_MAX_FILE_MIB` | 100 | One original file |
| `UPLOAD_MAX_REQUEST_MIB` | 250 | Sum of submitted files |
| `UPLOAD_STAGING_BUDGET_MIB` | 512 | Temporary staged files per service instance |
| `UPLOAD_USER_QUOTA_MIB` | 10240 | Compact JSON currently owned by one account |
| `UPLOAD_SITE_QUOTA_MIB` | Unset | Compact JSON across all accounts |
| `UPLOAD_DATABASE_CAPACITY_BYTES` | 500000000 in production, unset during local development | Space allocated to the connected database |

The application also checks 20 files, 1,000 objects per submission, a maximum
depth of 100 and 30 upload attempts per account per hourly window. Set a body
limit at the trusted reverse proxy and allow the same extra 1 MiB for multipart
headers as the application. Check the proxy chain, request timeout, temporary
disk and memory under concurrent load. A single worker still shares the host
with the web application and assistant.

Render and other hosts use the same defaults. Explicit environment limits
take precedence. Check peak memory on the actual service before allowing
large uploads. For smaller batches, use
`python manage.py split_upload /private/source.json --output-dir /private/parts`
on a workstation with memory for the full input. Inspect visibility before
uploading each batch. Each part is a separate transaction. The tool preserves
complete objects and cannot split a single large record. Never place parts
under public files or in Git.

### Storage warnings and upload pauses

Set `UPLOAD_DATABASE_CAPACITY_BYTES` to the usable allocation for this database.
The 500 MB production fallback is a pilot budget. Confirm the provider's limit
and any space shared with other projects. If IT allocates a dedicated 10 TB
to this database after allowing for other uses, set the value to
`10000000000000`. If the allocation includes backups or other services,
deduct their space first. A network share alone does not move PostgreSQL rows.

The database check uses [PostgreSQL database size](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADMIN-DBOBJECT)
including tables and indexes. The optional site quota separately counts
compact JSON before compression. The stricter of the two controls uploads.
The personal allowance does not reserve any part of either budget.

| Highest usage | Effect |
| --- | --- |
| Below 70% | Normal uploads |
| 70% to below 90% | Warn superusers in the navigation, Upload and admin dashboard. Request more storage |
| 90% to below 95% | Also pause uploads for accounts created since this restriction began |
| 95% or more | Pause uploads for everyone, including superusers |

The worker checks on startup and about once a minute while idle. The site also
checks before creating an account and before accepting uploads. A database row
keeps the original 90% cutoff across restarts and escalation to 95%. Falling
below 95% restores uploads to earlier accounts. Once all budgets fall below
90%, the cutoff clears. The next restriction starts a new period. Each change
of warning level generates a log entry after commit. No alert email is sent.

Run `python manage.py check_upload_capacity` to read current usage and limits
without changing the cutoff or exposing research data. The optional logical
quota sums stored sizes across the database. Check query time on large sites.
If the measurement fails, the platform pauses uploads. Registration still
requires email verification. Sign in, browsing, permitted downloads, deletion
and upload status checks keep their usual access rules.

Before saving each file, the server uses its compact JSON size to estimate
whether it would exceed the 95% boundary. A large file can therefore be refused
even if compression would make it fit. The server rechecks measured usage in
the transaction before commit and rolls back an overrun with its grants and
notifications. Earlier committed files remain saved.

Monitor the actual volume, WAL, temporary space, provider limits and backups
separately. The application cannot reserve disk blocks or prevent database
growth by other processes. PostgreSQL may reuse space internally after a
deletion or rollback without shrinking its files. If uploads remain paused,
inspect database usage and confirm capacity with IT before raising a limit.
Review [Supabase disk and database limits](https://supabase.com/docs/guides/platform/database-size)
when using the pilot host.

## Background Uploads

Gunicorn automatically loads `gunicorn.conf.py` with the existing Render start
command. It uses four web threads and starts one separate
`python manage.py process_upload_jobs` process. The master assigns both processes
the same temporary `UPLOAD_INSTANCE_ID`. Never configure a fixed value in Render.
An unexpected upload worker exit also stops the web service so Render can restart it.
This process also runs the password recovery queue on a separate thread.
Upload processing does not depend on the email provider.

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
| `DB_SSLROOTCERT` | Path to the trusted CA file supplied by IT or the database provider |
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
| `UPLOAD_DATABASE_CAPACITY_BYTES` | Confirmed usable bytes for the connected database. See [storage warnings and upload pauses](#storage-warnings-and-upload-pauses) |
| `ORCID_CLIENT_ID` | ORCID developer application client ID |
| `ORCID_CLIENT_SECRET` | ORCID developer application client secret |
| `ORCID_REDIRECT_URI` | `https://<render-public-host>/settings/orcid/callback/` |

Optional host settings:

- Leave `ALLOWED_HOSTS` blank for the initial Render hostname only
- Leave `CSRF_TRUSTED_ORIGINS` blank for the initial Render hostname only
- If you add extra hostnames later, set them as comma-separated values and use HTTPS origins only

## Account protection

A new login leaves other browsers signed in. Account Settings offers **Sign out
other devices**. This changes the server side account revision and rotates the
current session key. Other sessions are refused on their next request. Browser
tabs sharing a cookie also share login state. With JavaScript enabled, open
pages check on focus, tab changes and every two minutes while visible. Data
already downloaded or visible cannot be recalled remotely.

Ordinary logins last 30 days. Remember me extends this to 365 days and can
renew on a page visit at most daily. Staff sessions end at browser close or
after eight hours. Require personal accounts and managed devices for staff.
Limit administrators to named operators. Enforce multifactor authentication
through the institution's access controls for privileged access.

Keep proxy and service logs free of credentials, request bodies, query strings,
account paths, reset tokens and OAuth codes. The example Gunicorn format logs
only method, status, duration and bytes. Check independent hosting logs and
retention with IT. Configure the edge to replace forwarded headers and match
`TRUSTED_PROXY_HOPS` to the actual trusted chain. Test rate limits from campus
networks where many users may share an outward address.

## Password recovery email

New registrations require email verification, including first use of an
unlinked ORCID iD. Verification takes place in the requesting browser before
account creation. A code has eight digits and lasts up to ten minutes. Password
signup then allows ten minutes to choose credentials. A fresh code replaces the
previous one. The server stores a keyed proof in the session. Messages are sent
directly for this step so delivery errors are visible to the person registering.

Each fixed hourly window allows ten registration sends per client address,
three verification messages per destination across registration and settings,
and five local credential submissions per client address. Registration code
checks allow five attempts per session and thirty per client address per ten
minute window. The settings flow allows three sends per account per hour and
five confirmation attempts per account per ten minute window.

Existing accounts keep login access. Verify an existing address in **Account
Settings** before relying on password reset. A change of address requires fresh
confirmation. Matching email addresses never link identities. Coordinate any
`SECRET_KEY` rotation with IT because it invalidates stored email proofs, queued
lookups and sessions. Plan a supported route for existing users to sign back in.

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

Keep registration closed until sender, transport and origin are configured.
Registration shows an unavailable notice when email is disabled. Returning
users can still sign in. The password reset page checks the configuration and
a recent worker heartbeat. An unavailable service or queue write returns 503
on submission. Production rejects console, file and test email backends.

Password recovery allows five requests per client address per 15 minutes and
three per normalized email per hour. The email limit returns the usual neutral
acknowledgement. Hosted requests queue only a keyed destination digest and
receipt time for any valid address within those limits. The public request does
not look up an account or wait for the email provider. A worker checks active
accounts, verified addresses, password eligibility and recent logins before
sending. Unknown addresses also receive the same acknowledgement.

The worker claims each request once. Claims expire after ten minutes. Delivery
failure or interruption after a claim can require a new request. An
acknowledgement is not confirmation of delivery. Monitor generic failures,
provider status and worker health. The upload worker also removes expired
sessions, limiter rows and stale requests in batches. Standalone local
`DEBUG=True` without a worker uses synchronous password recovery.

During routine maintenance, run `python manage.py clear_expired_graph_selections`
to remove expired selection membership and abandoned browser selections. This
command compares selection records with live sessions, so plan it outside
peak hours. It leaves saved research collections intact.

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
| Trusted database CA certificate file path | `DB_SSLROOTCERT` |

Use the IPv4 Session Pooler for this pilot. Keep secrets out of the repository,
shell history and logs. With `DB_SSLROOTCERT` set, the application enforces
[PostgreSQL certificate and hostname verification](https://www.postgresql.org/docs/current/libpq-ssl.html).
Use the hostname on the certificate. Without a CA file the pilot requires
encrypted transport but does not check the server hostname. The legacy
`DB_SSLMODE` variable does not override this choice.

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

### Distinguish a failed wake from an application error

Compare the running revision with the intended Git commit in the
[Render deployment log](https://render.com/docs/deploys). A successful build
can still time out during startup. Check the home page and `/healthz/`
on the deployed origin. Allow for a [free service waking up](https://render.com/docs/free).

* HTTP 200 with `{"status":"ok"}` means Django completed a database query.
  Verify the revision and the user workflow separately.
* HTTP 503 with `{"status":"unavailable"}` comes from the readiness view
  when the database query fails. Check application logs, database availability
  and connection settings in a private operator session.
* An empty HTTP 503 with `x-render-routing: hibernate-wake-error` is a
  different response. Check [Render status](https://status.render.com/)
  for the configured region and instance type. Pause retries if the host
  rate limits requests. Once service resumes, check the live commit again
  and redeploy the intended revision if it is still missing.

## Readiness and restore checks

Run `python manage.py check --deploy` with the production configuration in a
trusted shell. Address `pages.W001` (email), `pages.W002` (database identity),
`pages.W003` (logical site quota) and `pages.W004` (default database budget).
These are configuration checks. They do not
send a message, authenticate to the database or measure free capacity. Review
Django's HSTS warnings for the actual domain with IT before applying a policy
to all subdomains or enabling preload.

Run `python manage.py check_public_sharing` before opening existing records to
new accounts. The check reads public objects and reports counts without
changing data. A nonzero result needs review. In a restricted operator shell,
add `--show-ids` if needed. Resolve conflicting historical grants with owners.
Owners can use **Make private** to withdraw public access and remove grants.
Recheck downloads as another user. Uploaded `shared_with` stays in the JSON
export and may contain historical usernames or grants. Review before reuse.

Use this read only storage check on a restricted host. A small batch verifies
decoding, consistency of HDF5 lookup fields and readability of older JSON. It
also reports the logical and HDF5 byte counts. To continue, pass the last
reported ID to `--after-id` with another `--limit`.

```bash
python manage.py check_object_storage --limit 25
```

For a complete restore rehearsal, pause writes and take a full baseline just
before the backup. Save the SHA256 result independently of the archive. Run the
comparison in the isolated restore destination using the same application
version. Reading and decoding every row can be expensive. Plan the window with
IT or use equivalent consistent snapshots.

```bash
# Source, with writes paused
python manage.py check_object_storage --all

# Restore destination, with workers and external traffic stopped
python manage.py check_object_storage --all --expect "$BASELINE_SHA256"
```

The digest covers row IDs, owner IDs, object images, legacy JSON, label and
summary fields, recorded sizes, timestamps, access types and explicit grants.
It changes after a legitimate HDF5 conversion. It cannot verify identities,
collection membership, a complete backup history or whether recorded access
reflects the owner's intent. Retain the independent permission checks below.

1. Agree on recovery time and acceptable data loss with IT. Maintain encrypted,
   access restricted backups and an independent restore environment. Include
   the complete database, binary columns, profiles, relationships and migrations.
2. Follow the [PostgreSQL backup procedure](https://www.postgresql.org/docs/current/backup-dump.html)
   suitable for the managed service. Restore into an empty isolated database
   with outbound email disabled and workers stopped. Verify the destination
   before changing it. Preserve the source database and original archive.
3. In the restore destination, invalidate recovered sessions and discard
   pending recovery requests. Reconcile interrupted upload jobs, stale worker
   heartbeats, password changes, deleted objects and revoked grants against the
   incident record. A restored backup can bring back earlier access rights.
4. Compare object counts, ownership, HDF5 checksums and decoded JSON with the
   saved baseline. Check public, private, explicitly shared and revoked objects
   with approved test accounts. Include search, direct links, collections and
   downloads. Record the restore duration and sign off before reconnecting users.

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
LOCAL_POSTGRES_USER=collection_test \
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

Before allowing external users, use approved test accounts on the target host.

1. Confirm the deployed revision, TLS origin, health check, disabled debug
   pages and redirects from protected pages when signed out. Open **Preview
   example figure** on the home page. Check 300 K and 350 K, save both SVG
   and PNG, and confirm the synthetic label survives export.
2. Register through an authorized inbox. Check a wrong code first, then the
   correct one. Exercise both existing and new ORCID identities with test iDs.
   Complete password recovery and reject reuse of the link.
3. Use two browsers. Check concurrent login, remote sign out and signing out
   from a second tab. Confirm that a revoked browser cannot download a file.
4. Download the example separately for each test account. Verify that each
   file creates two private objects, reusing a file triggers the duplicate
   check, and only the owner can see the new objects. Select the pair in
   My Data and compare all six samples per curve in Study. Remove the practice
   records. Upload synthetic private, shared and public objects. Verify exact JSON,
   charts and collection behavior as owner, recipient and unrelated user.
   Remove a grant, make a public object private and repeat checks from old links.
5. Exercise a rejected batch, duplicate identifiers, quotas, worker interruption
   and report cleanup in staging. Measure memory and database headroom. In an
   isolated copy, vary the configured budget to exercise each threshold and
   recovery. Verify access for accounts created before and during the pause.
6. Redeploy in a planned window. Verify accounts, ownership, revocations and
   data persistence again. Record results separately from Git push status.

## Operational Notes

- Production requires `DEBUG=False`, a non-default `SECRET_KEY`, and all required `DB_*` values
- The application stores parsed data objects in PostgreSQL with SSL required
- Render builds install dependencies, prepare the model, run `collectstatic --clear` and apply migrations. They then run `python manage.py backfill_collection_summaries --all`, `python manage.py backfill_graph_facets --all` and `python manage.py backfill_chart_summaries --all` in that order
- The preparation commands resume after interruption. Check that graph indexing and chart preparation each report zero pending records. If a scope includes unindexed records, Related data returns HTTP 503 with an indexing message until preparation finishes. Charts reads any missing summaries from the source objects, which can slow the page. Rerun the commands if records changed during the build
- For a large existing installation, `python manage.py backfill_chart_summaries --limit 100` prepares at most 100 records. Each transaction locks one object. Check the original object and grant digest before and after preparation with `check_object_storage --all` during a quiet maintenance window
- Static collection clears generated output before copying current sources, so cached timestamps cannot retain old JavaScript or CSS
- The application should not be used as a long-term archival store during the free pilot
