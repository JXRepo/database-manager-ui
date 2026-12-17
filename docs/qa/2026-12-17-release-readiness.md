# Public release review, 17 December 2026

## Release decision

Keep the service in pilot use with sample data until the target infrastructure
passes the [operator checklist](../deployment/public-pilot.md#readiness-and-restore-checks).
This review used local databases, synthetic accounts, test inboxes and
representative MiMeDat objects. It made no changes to hosted research records.
A healthy public page alone cannot establish that a private upload, a delivered
email or an institutional backup works.

| Before opening access | Evidence to collect |
| --- | --- |
| Registration and recovery | Approved sender and inbox, a real code, successful account creation, reset link delivery, invalidation of the old link and old sessions |
| ORCID | Registered callback on the actual HTTPS origin. Confirm sign in, new account verification, linking and disconnection with approved test identities |
| Legacy public records | Run `check_public_sharing` privately. Resolve flagged entries with their owners before allowing new readers |
| Private data | Named operators, institutional approval for the hosting and data classes, published contact and retention terms, access to logs and backups restricted by role |
| Storage | Actual PostgreSQL volume and CA file, site quota, alarms, capacity for indexes, WAL and backups, representative concurrent traffic and a timed independent restore |
| Deployment | Match the deployed Git revision, review `check --deploy` and complete the [hosted workflow](../deployment/public-pilot.md#hosted-workflow) |

## What changed

### Accounts

1. New registrations require a code in the original browser before account
   creation. This includes unlinked ORCID identities. No new account or
   saved password awaits verification. Username previews require the same
   verified registration. Sending, confirmation and account creation have
   independent limits.
2. Existing accounts keep their sign in. Account Settings can confirm a saved
   address. Changing a username or address requires the current password.
   Changing an address clears its verification. Password reset checks the
   current proof when sending and again on redemption.
3. Hosted password recovery queues a keyed destination digest and timestamp.
   The web request performs the same queue write for eligible and unknown
   addresses. A worker resolves recipients and rechecks account state.
   This removes the inline email delay described by
   [Django's password reset documentation](https://docs.djangoproject.com/en/5.2/topics/auth/default/#django.contrib.auth.views.PasswordResetView).
   Provider interruption after a claim can require a new request.
4. Ordinary browsers may coexist so a second login does not interrupt work
   on a lab computer. Tabs in one profile normally share a session.
   **Sign out other devices** revokes other sessions on their next server
   request. A visible page checks on focus and every two minutes with
   JavaScript. Activity in another tab can trigger an earlier check.
   Revocation cannot recall earlier downloads or erase an offline screen.
   This follows the concurrent login design choice in
   [OWASP session management guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#simultaneous-session-logons).
5. Staff sessions are limited to eight hours or browser close. Account
   administration is restricted to superusers. Generic admin forms no longer
   expose research records, tokens or session controls. Account deletion
   cannot cascade through a user's uploads and research collections.

### Visibility and storage

* Mixed `all` and `c` once allowed a public result. New uploads reject the
  affected file. They also reject duplicate keys, invalid text and ambiguous or
  inactive recipients. A transactional recheck covers account identity,
  identifiers, user quota and any configured site quota. Other valid files can
  still commit after the batch passes its global checks.
* Access is checked on the server for research views and exports. Revoking a
  share removes that recipient's notification from the visible list and unread
  count. Account emails are omitted from sharing controls. Owners can withdraw
  public access and clear old grants with **Make private**. JSON exports retain
  original sharing metadata. Inspect it before redistributing the file.
* Authenticated pages and downloads disable HTTP cache storage. Local script
  and font assets avoid requests to third parties from research pages.
  Application scripts use a per response content security policy. Production
  request logs omit raw paths, posted values and database diagnostics.
  Check proxy logs and provider retention separately.
* Search and My Data show 100 objects by default, with a choice of 1,000.
  Short metadata projections avoid decoding curves during ordinary listing.
  Complex filters can still scan accessible records. Bulk JSON exports stream
  records. Downloads already in progress cannot be recalled.
* Quota usage counts compact JSON. HDF5 stores the complete object separately
  from small lookup fields. The uploaded file is temporary. Background reports
  can retain names and validation details for seven days. The worker also
  clears stale account recovery requests, expired sessions and limiter entries.
* A failed decode on a direct object page or download returns a generic 503
  to an authorized reader. A reader without permission still receives 404.
  A failure after a streamed response starts can interrupt that download.
  Use the storage check on a restricted host before reopening access.

## Measurements

Three local input sets were split at complete object boundaries with a 24 MiB
target. Each set used a separate fresh PostgreSQL 16.2 test database on the
same Windows workstation. Files were staged and processed in batches of at
most five through the background worker. Every decoded record was compared
with its original parsed JSON, including object keys, numeric values and array
order, allowing the normal completion of missing identifiers. The first and
last JSON downloads in each set were checked separately.

| Objects | Original MiB | Parts | Compact JSON MiB | HDF5 MiB | Database growth MiB | Worker peak MiB |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 295 | 86.97 | 4 | 46.532 | 10.801 | 14.438 | 158.9 |
| 96 | 112.49 | 5 | 112.485 | 35.484 | 37.820 | 193.9 |
| 305 | 357.51 | 16 | 357.509 | 112.787 | 119.668 | 194.3 |
| **696** | **556.97** | **25** | **516.526** | **159.072** | **171.926** | **194.3 max** |

Growth uses `pg_database_size` before and after each import. It includes local
table, index, graph and report growth. It excludes external WAL storage,
backups, network transfer and other service processes. The combined increase
was about one third of compact JSON in these samples. Small or less compressible
objects can have very different costs. Do not extrapolate a guaranteed object
count from a 10 TB allocation.

In the SQLite worker experiment, the 295 object file used about 346 MiB at
peak as one input and about 161 MiB as four parts. Releasing numeric buffers
and clearing debug SQL history between files reduced the 305 object run from
about 405 MiB to 200 MiB. On that same local dataset the first keyword results
page took about 0.08 seconds after the listing changes, compared with about
3.1 seconds to render all results previously. These are single workstation
observations with different result sizes. Repeat load tests behind the target
proxy with the web process, model, email and database active.

### Upload limits

Render and other installations use the same configurable defaults of 100 MiB
per file and 250 MiB per batch. The optional local splitter produced the
24 MiB parts used in the measurements above.
The defaults allow 20 files, 1,000 objects, depth 100 and 30 hourly attempts
per account. Review shared campus IP limits before group onboarding.
The 10 GiB personal allowance counts compact JSON before compression. It does
not reserve physical space. Confirm the database allocation with IT and review
[storage warnings and upload pauses](../deployment/public-pilot.md#storage-warnings-and-upload-pauses).

For a separate boundary check, 212 records from the 305 object sample were
grouped into three JSON files. Trailing whitespace brought them to exactly
100, 100 and 50 MiB. The authenticated local Django upload page and picker
reported the expected limits. A multipart submission through the job endpoint
and local PostgreSQL worker saved all 212 objects. Their contents and key
order matched the source, and the first and last exports matched. One extra
byte in the batch prevented staging. A file one byte over its own limit failed
without saving any records, and the worker removed the temporary file.

Checking text while visiting JSON keys and values removed a redundant copy
of the entire file during precheck. For this batch, peak process memory fell
from 493.1 MiB to 393.6 MiB. Per object quota accounting was unchanged.
Measure the web process, worker and proxy together under concurrent load on
each host before relying on maximum size uploads.

### Capacity rehearsal

The boundary tests accepted 20 files containing 1,000 objects in total and
rejected a submission with 21 files. Tests used recorded byte counts to check
the 10 GiB allowance and a single extra byte. The hourly limit admitted 30
attempts and rejected the next one.

Another PostgreSQL run used the same 212 objects across 20 files, including
two files of exactly 100 MiB, at the 250 MiB batch limit. With both site
budgets active the worker saved every object. The stored JSON values and key
order matched the inputs. The first and last JSON exports matched as well. HDF5 payloads
used 78.275 MiB and the database grew by 83.613 MiB. Peak worker memory was
393.3 MiB. Adding a file or one byte over the batch limit prevented staging.
An extra byte on one maximum size file caused that file to fail with no
objects saved or staged files left behind.

An isolated PostgreSQL rehearsal measured the actual database size while
varying the configured budget. At 76% the operator saw a warning. At 91%
earlier accounts could still upload. At 97% all uploads stopped, including
a job already waiting for the worker. Test inboxes confirmed registration at
both restricted levels. The owner could still download a private record and
an unrelated account could not. The original signup cutoff survived a database
reconnection and a worker restart. Returning to 91% and then 83% restored the
two groups in turn. All 24 saved objects passed the HDF5 storage audit.
The final 10 TB setting simulated a larger allocation on a small database.

Separate tests checked simultaneous attempts to use the last available space,
registration before the next worker poll, a failed usage check, and rollback
of a file and its sharing notifications after unexpected database growth.
Sixteen PostgreSQL connections made 128 checks over eight rounds. They agreed
on the signup cutoff, and each change of level triggered a single alert.
Simulated first ORCID logins with a test inbox followed the same restrictions.
Desktop Chrome checks covered the warning, disabled upload controls and
administration dashboard at 1280, 1440 and 1920 pixels.

## Recovery rehearsal

A local PostgreSQL custom archive was restored into a separate empty database.
Four records covered owner only, currently shared, public and revoked access.
The full storage digest agreed before and after restore. A deliberate grant
removal in the isolated copy caused the comparison to fail as expected.
Both copies passed 16 download decisions across four viewer roles, two
collection checks, verification of all 4,096 samples per test curve, and
confirmation of the saved recovery email state. Recovered sessions and pending
recovery messages were cleared only in the isolated copy.

A second disposable database started with the previous release `c24fba6`.
After applying migration 0027, all four HDF5 payloads, grants and account
records passed the same checks. Repeating the 16 download decisions with
all uploads paused at 96% gave the same results. This rehearsal used
synthetic records and no hosted credentials.

## Verification

Run the [local checks](../../README.md#verification) and repeat the suite using
the [local PostgreSQL settings](../deployment/public-pilot.md#local-postgresql-verification).
Chrome used desktop widths 1280, 1440 and 1920. Registration, code confirmation,
password recovery and sign in also ran with JavaScript disabled.

| Full release review | Passed | Skipped | Failed |
| --- | ---: | ---: | ---: |
| Django with local PostgreSQL | 1,441 | 0 | 0 |
| Django with SQLite | 1,422 | 19 | 0 |
| JavaScript with Node and Chrome | 169 | 0 | 0 |

All browser checks ran. The 19 cases requiring database capabilities absent
from SQLite ran in the PostgreSQL suite.

**Additional checks**
* `pip check`, `manage.py check`, `makemigrations --check --dry-run` and
  `migrate --check` passed. Local SQLite applied migrations 0024 through 0027.
* Static collection in an empty directory produced 351 files. A synthetic
  production settings check with no database connection confirmed distinct
  warnings for missing mail, database identity checks, the optional logical
  quota and use of the default database budget.
  With those settings supplied, Django retained `security.W005` and
  `security.W021`. IT must decide HSTS scope and preload for the chosen domain.
* The published package metadata review covered 66 installed dependencies.
  After the [Django 5.2.20 update](https://docs.djangoproject.com/en/5.2/releases/5.2.20/)
  and [Django REST framework 3.18.3 update](https://www.django-rest-framework.org/community/release-notes/#3183),
  the repeat check returned no listed advisories for those versions at review
  time. Recheck on the release date and on the server platform.

### Regression checks during the review

* A signup could finish between a change in storage usage and the next
  worker check. Account creation now refreshes the restriction before setting
  the join timestamp. A test registers an account in this interval.
* `test_saved_analysis_and_difference_navigation` exposed a source link moving
  out of view when saved curves loaded above it. A delayed response reproduced
  a shift of 573 pixels. The curve panel now leaves browser scroll anchoring
  to the visible table while the reader is working there. The test holds the
  response until the link is in view and checks its position before clicking.
  The measured shift was under one pixel at all three desktop widths.
* `test_current_schema_example_has_direct_fields_and_unchanged_download` and
  `test_detail_and_download_keep_access_rules_and_original_json` caught a
  change in single download formatting. Restored the original JSON layout.
* `test_selection_comparison_navigation_exports_and_native_controls` needed
  a deliberate failure of the local Chart.js asset to test fallback.
  `test_help_navigation_and_desktop_layout` and
  `test_upload_explains_visibility_and_accounts_only_for_the_owners_logical_usage`
  were updated for the session wording and usage markup.
* `test_device_revocation_and_logout_across_tabs` exposed a test server
  blocked by an idle browser connection. A concurrent test server now
  serializes application access only for a shared in memory SQLite connection.
* Recovery queue tests now use real transactions because the worker closes
  old connections. Simultaneous PostgreSQL claims delivered exactly one test
  email. Disabled delivery still allowed expired requests to be removed.
* Early runs overlapping route and migration edits produced stale module
  errors. Affected migration, upload feedback and background processing
  checks passed after restarting from the current source.
* A provisional progress update failed once during the large local replay.
  Windows also refused replacement of a file held open by a reader. A single
  bounded retry covers a brief lock. Tests verify that persistent progress
  errors cannot alter the final saved result. The second PostgreSQL replay
  completed all 696 records without a progress warning. The storage and
  public sharing checks passed for all three sets. Both summary and graph
  preparation commands reported zero pending rows.
