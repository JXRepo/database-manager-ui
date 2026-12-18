# FAIR Materials Data Platform

**[MiMeDat on GitHub](https://github.com/Ronakshoghi/MiMeDat)** · [Required JSON fields](#required-json-fields) · [Example structure](static/assets/examples/private-example.json) · [Preparing figures](#preparing-figures)

This platform builds on the
[DatabaseManager](https://github.com/Ronakshoghi/DatabaseManager) web application
developed by [Ronak Shoghi](https://github.com/Ronakshoghi).

A Django platform for uploading, validating, searching, sharing, and exporting
materials simulation data as JSON.

The platform is currently a public pilot for a small group of research users.
Development focuses on the core data workflow and access control. Research
collections support browsing declared references and shared metadata labels
across accessible records, with separately saved manual relationships between
collection members. Ontology validation, full Studio
integration, and production AI features remain future enhancements.

## Try the Platform

[Open the pilot website](https://fair-materials-data-hub.onrender.com/).

Choose **Preview example figure** to try the print controls without an account.
The browser loads only the two invented curves in the downloadable example.
The figure retains its synthetic label even if you hide the title and note.

1. Sign in with an existing account or connected ORCID iD. New accounts
   require a verification code sent to your email. Registration pauses if
   the operator has not configured email delivery.
2. On Upload Data, choose **Download example JSON**. Each download adds fresh
   practice identifiers to the [example structure](static/assets/examples/private-example.json).
   Check the two private `shared_with` entries. Submit the file once and check
   that it says Uploaded. Replace or remove both identifiers if you adapt the
   file for your own research. Uploading the same file twice still triggers
   the ordinary duplicate check.
3. In **My Data**, select the two example rows and choose **Compare 2 to 4**.
   The first selected row in display order is the reference. Open **Result
   curves** in Study. Compare the units, try **Overlay**, then **Export**.
   Delete the test objects in My Data when you finish.

The first time you enter the platform, a welcome dialog starts a short tour.
Next introduces Search, Upload Data, My Data, and Share in that order, with an
arrow pointing to each sidebar button. Back revisits the previous step; Finish
or Skip tour closes the guide without leaving the current page. Your account
remembers completion or skipping across browsers and future logins.
Existing accounts also receive the guide once when it becomes available. ORCID
accounts finish their required username and password setup before seeing it.
Reopen it using the help icon in the top bar. On small screens, the tour opens
the sidebar temporarily and restores it when closed. The Quick start page
provides the same four descriptions without JavaScript.

Use test data and keep your original files. The pilot is not a permanent archive.
Accounts and data created on a local development server are separate from those
on the hosted website; deploying the code does not copy them to the cloud.

### Accounts

- Usernames contain 1 to 150 characters: letters, numbers, or `@ . + - _`.
  Spaces are not allowed. Registration rejects duplicate usernames, including
  names that differ only in letter case.
- Passwords must contain at least 8 characters. Special characters are allowed,
  but no particular combination of character types is required. Passwords cannot
  consist only of numbers, be commonly used, or be too similar to account details.
- Verify your email before registering, including when you start with an
  unlinked ORCID iD. Request an eight digit code and enter it in the same
  browser within ten minutes. Only the latest code in that browser works.
  Complete the username and password step within ten minutes of verification.
  An ordinary account is created only after both steps. A new ORCID account
  is created upon verification and must then complete its local credentials.
- Existing accounts keep their sign in and data. For an older account or
  after changing your email address, verify it in **Account Settings** before
  using **Forgot Password?**. Changing your username or email requires
  your current password. Email addresses never merge accounts.
- A reset link expires after one hour. Using it to change the password
  ends other sessions on their next request. You must sign in again.
  Recovery requests are limited to five per IP per 15 minutes and three
  per destination address per hour. Unknown addresses receive the same
  acknowledgement. If you have lost access to your inbox, try an already
  connected ORCID identity or contact the platform administrator.
- Remember me is off by default. Without it, a password or ORCID login lasts
  30 days from sign in, even across browser restarts. Activity does not extend
  this limit. Selecting Remember me starts a persistent session lasting 365 days.
  Normal page visits renew it for another 365 days, at most once a day;
  background refreshes do not renew it. Regular use therefore avoids a fixed
  monthly or quarterly sign in requirement. A remembered session can still
  expire after a long absence, and clearing cookies or security changes may
  require signing in again. Sign out ends the session immediately; always
  sign out on shared or public computers.
  Local registration starts a fixed 30 day session. Staff sessions end
  after at most eight hours and normally end when the browser closes.
- Separate browsers can stay signed in concurrently. Tabs in the same browser
  profile typically share cookies. Use **Account Settings** and **Sign out
  other devices** to revoke other sessions. The server checks each subsequent
  request. With JavaScript enabled, open pages check for account changes on
  focus, across tabs and every two minutes while visible. Revocation cannot
  recall downloaded files or data already displayed.
- To connect ORCID to an existing account, sign in locally and select
  **Connect ORCID** in Account Settings. Signing in directly with an
  unlinked iD starts registration for a separate account. Linking and
  disconnecting can require your current password after five minutes.
- Signing in or connecting with ORCID fills empty name, email, institution,
  department, position, website and research keyword fields from public profile
  information. Name is separate from the login username. Account Settings lets
  users edit these details. Existing values are preserved. For an existing
  account with an empty address, ORCID can supply a public verified email,
  preferring the primary one. Confirm it on this platform for password
  recovery. New registrations always use the independently confirmed address.
  Name uses the published name when available, otherwise the given and family names.
  Website uses the first valid public HTTP or HTTPS link in the researcher's
  preferred order; public keywords are deduplicated in that order.
- Institution comes from one distinct current public employment organization.
  An existing institution restricts department and position imports to matching
  employment records; existing department and position values must also agree.
  Ambiguous roles are left for manual entry. Missing, private, invalid or
  oversized details remain editable in Account Settings. Up to two optional
  requests read the person and employment sections, with timeouts and size
  limits; their failure does not prevent sign in. Tokens are used during the
  callback only and are not stored.
- One verified ORCID iD can belong to only one platform account. Disconnect
  removes the link while retaining your username, password and uploaded data.
- After signing in with ORCID, accounts without a local password must choose a
  username and enter a password twice before using the platform. This also
  applies to existing accounts that previously used only ORCID. The setup dialog
  cannot be skipped or closed; Sign out is available. These credentials are for
  this website and do not change your ORCID login details.
- Saving your username and password takes you into the platform and leaves ORCID
  connected. Your existing account and data are retained. Later ORCID logins go
  directly into the platform once these credentials have been set.
- Registration and login submissions are rate limited. Repeated attempts can
  temporarily block further submissions.

### Upload and Storage Limits

The application uses these defaults. The Upload page shows the active limits
and your current personal usage. See [operator controls](docs/deployment/public-pilot.md#upload-capacity).

| Item | Limit |
| --- | --- |
| JSON files per upload submission | 20 |
| Size of each file | 100 MiB |
| Combined file size per submission | 250 MiB |
| Data objects per submission | 1,000 |
| JSON container depth | 100 |
| Compact JSON per user before compression | 10 GiB |
| Upload attempts per user | 30 per hourly window |

One MiB is 1,048,576 bytes; one GiB is 1,024 MiB.
The per-user storage quota counts each object's compact UTF-8 JSON before HDF5
compression. It applies to currently stored data, independently of the size and
formatting of the uploaded files. Deleting your records frees your personal quota. Failed
upload submissions also count toward the upload rate limit.

Your allowance does not reserve space on the server. At 70% of a site budget
the platform alerts administrators. At 90% it pauses uploads for accounts
created from that point onward. At 95% it pauses all uploads. Registration
with email verification, browsing and authorized downloads remain available
when their services are working. After capacity recovers, reopen Upload to
see whether your account can upload again.

For large batches, prepare smaller files locally with the project interpreter.
The optional splitter targets the smaller of 24 MiB and the configured file
limit to reduce memory use. Set `--max-mib` to choose another size within the
file limit. Keep confidential files in a private folder outside the repository
and public web directories.

```bash
python manage.py split_upload /private/source.json --output-dir /private/parts --max-mib 24
```

The destination must be new. Each complete object stays together. The command
preserves the original JSON tokens inside the objects and does not upload
anything. The server still validates the schema, users, identifiers and limits.
Check sharing in every part. Submit up to 20 files together within the
combined file and object limits. Each part is
an independent save unit. An individual object too large for a part requires
a higher limit on a host with sufficient capacity.

On the hosted service with JavaScript enabled, one multipart submission reports
actual transferred bytes,
then a background task reports parsing, completed object checks and atomic file
results. A completed transfer does not mean the data has been saved. Each file is
labelled saved only after its data and task result have committed together.

You can navigate to other platform pages during an upload and return to Upload
for its results. During transfer, a temporary page frame keeps the sending
document alive; once the server accepts the files, the task can be queried from
another page. Reloading, closing the tab or leaving the site before server
receipt can interrupt transfer. No submission or interrupted task is retried
automatically. Ordinary form submission remains available without JavaScript.
Local `runserver` sessions without an upload worker retain the existing NDJSON
upload flow with actual object checking and saving counts; use the Gunicorn
command in the operator runbook to test background uploads locally.

Task status and confirmed outcomes are private to their owner and retained for
seven days. Original files are temporarily staged outside public static files
and deleted after processing. On the current Render service this temporary disk
is ephemeral: a restart or redeploy can interrupt unfinished files. Confirmed
results remain available, and unfinished files are marked unconfirmed rather
than silently repeated. Hosting failures are not resumable uploads.

These are initial application allowances, defined in
[`config/settings.py`](config/settings.py), rather than verified capacity for
the current hosting plan. There is no quota expansion request feature yet.
Large JSON files expand in memory during parsing; production deployment needs
enough worker memory, temporary disk space, and database storage for the actual
data and concurrent users.

### Current Pilot Hosting

The hosted pilot's infrastructure is separate from the application allowances
above. As of September 2026:

- [Supabase Free](https://supabase.com/pricing) provides a 500 MB database shared
  by the whole website. Accounts, indexes, and other database content use part of
  this space. It is not 500 MB per user. The free project can pause after a week
  of inactivity.
- [Render Free](https://render.com/docs/free#spinning-down-on-idle) puts the web
  service to sleep after 15 minutes without inbound traffic. The next visit can
  show a loading page while the service starts, usually for about a minute.

Keep uploads small even if your personal quota has not been reached. A full
database can prevent uploads, registration, and other operations that need to
write data.

## Current Scope

The home page remains available after signing in. Use the sidebar logo or a
Home breadcrumb to return to it without signing out. Its
header and footer show Register and Login buttons before sign-in, then a single
account avatar after sign-in. Clicking it opens Account details, Enter platform,
and Log out; logging out returns directly to the home page. Opening the logout
address directly shows a logout form while signed in and returns home when
already signed out. A protected POST is still required to end the session.
Footer account access sits between the platform introduction and section links. Get started
opens registration for visitors and the workspace for signed in users. Upload,
search, and data management controls remain inside the workspace.
Use **Assistant** in the top bar for local help. The magnifying glass opens
a keyword search across accessible records.

- Upload one or more JSON files.
- Unwrap individual objects, lists, dictionaries keyed by identifier, and nested collections.
- Validate required top-level fields and applicable nested requirements before saving.
- Save every object in a fully valid file as a separate `JSONData` record.
- Search accessible data by metadata, nested fields, and numeric comparisons.
- View compact detail pages with plots and mechanical boundary condition summaries.
- Manage owned data in My Data.
- Share private data with specific usernames.
- Export an individual data object or a selected list of accessible objects as JSON.

Each data object becomes a separate `JSONData` record. The service stores one
compressed HDF5 image per object and discards the original upload after processing.
The objects in a file and their sharing notifications commit together. An error
in any object rejects the whole file, including its other valid objects.

Review the file list and the total size before submitting. **Add files** and
dropping additional files extend the list. **Replace files** starts a new list.
Remove individual files to correct a selection. The expandable field guide
lists the 24 required fields. Review access separately for every object.

Every file is checked in the selected order, including files after a failure.
Within each readable file, validation examines every data object and collects
independent field, identifier, and sharing errors. Finding an error prevents that
file from being saved but does not stop checking its remaining objects.

After processing finishes, results below the upload form show every file's status
and all detected errors grouped by file and data object. Fix and resubmit only
failed files; successful files remain saved. A final identifier conflict, quota
failure, or database save error also rejects that whole file while other files
continue. Failed files do not reserve identifiers or consume storage quota.

Both background uploads and the NDJSON upload flow show `Checking 37 / 100`,
then `Saving 70 / 100`, using actual completed work. Fast operations can skip
intermediate displayed counts; final file rows retain `Checked 100 / 100` even
when validation fails. Checking and saving use numbers without a spinner;
reading and processing indicate activity while no object count is available.
Counts appear beside each file, without a second checking counter beneath the
Upload button. The compact file picker grows to fit multiple selected files.
Saving counts remain provisional until the whole file transaction commits.
Only then is the file labelled Uploaded. A private temporary progress file lets
other pages observe saving counts without waiting for that transaction; it
contains no uploaded data and never overrides confirmed database results.
The NDJSON response emits counts during the same checking and save operations.
Updated clients request these events with `X-Upload-Progress: objects`; already
open older pages keep receiving the original file event protocol.
Closing that stream during a save rolls back its current file and notifications,
while keeping earlier committed files. It does not create a background task;
ordinary submissions without JavaScript still receive the final report.
Errors appear directly beneath the form, before upload limits. Identical fixes
across multiple objects appear once, with the affected count or exact positions.
Missing and empty fields use short actions: `Add` and `Fill in`. For example,
100 objects missing the same three fields receive one shared correction line.
Individual objects stay available in an expandable list in their original order;
a single failed object opens immediately. Extra technical reasons can be expanded
without repeating field paths in the main list. All titles, identifiers and
distinct source locations remain available. The final result appears once;
failed file sections go straight to corrections without repeating that nothing
was saved.

The browser sends the selected files in one submission so batch limits are
checked before saving. It then reads progress from the server as each file is
processed. Duplicate submissions and changes to the selection are blocked while
processing. After completion, select files again to start another upload. If the
connection is interrupted, confirmed results stay visible and unfinished files
are marked Unconfirmed; check My Data before retrying. Uploads are never retried
automatically. Browsers without streaming support use the ordinary form and
receive the final results after processing.

Request resource checks run before any files are saved. Exceeding the file count,
combined size, or total object count limits rejects the submission. File size,
JSON syntax, depth, unsupported numeric values, and invalid Unicode errors reject
the affected file while the remaining files continue. Invalid syntax can prevent
the objects inside that file from being read and checked.

The server reads each file to count objects before saving, releases that parsed
data, then reads the current file again for validation and its atomic save.
It does not retain the parsed JSON for the entire submission at once.
The precheck retains only record paths. Recognition stops at a simulation record
instead of treating its nested metadata as more records. Incomplete collection
members remain available for validation; mixed or unrecognizable entries cause
errors rather than silently importing only their valid neighbors. Field names
and values are not converted, and wrapper keys are not substituted for identifiers.

Upload errors follow the selected file order, then the original data object order
within each file. Each object is identified by its title and supplied identifier
when available, with its position in the file for reference. Missing fields,
empty values, identifier problems, and sharing problems remain distinct, with
short correction instructions and complete details on demand. Missing or blank
identifiers are assigned automatically and are not reported as errors.

## Search

Search and My Data show 100 objects per page. **Show up to 1000 per page**
allows a larger selection. Filters and repeated conditions stay in the page
links. Totals include all matches. Select, export or delete only the rows on
the displayed page. Search places public results first, newest within each
group. Changing pages starts a new selection. The selection bar shows the count
and lets you clear all checks. Use **Details** to go straight to a record.
**Compare 2 to 4** opens Study. **Open in Graph** supports up to 500 objects.
While adding members to an existing selection, use **Add selected objects**.

The main search box and common Advanced Search fields require every whole word
you enter to appear in the matching record or selected field. Word order and
letter case do not matter. For example, `isotropic` does not match `anisotropic`.
This is the same whole word rule used by new Data field filters.

In **Advanced Search**, **Common filters** starts with Identifier, Access, and
Owner (uploaded by), followed by Creator, Software, Phase, and Title. Owner
matches the platform uploader's username; Creator matches the creator recorded
in the JSON metadata.
The Search buttons above and below the filters submit the same combined search.
Both Clear links reset all conditions while keeping Advanced Search expanded
or collapsed as it was. The main keyword can be left blank.

**Data field filters** uses preset simulation parameters, following the preset search approach in
[Ronak Shoghi's DatabaseManager](https://github.com/Ronakshoghi/DatabaseManager).
The 12 choices are grouped within one dropdown and search these field names:

| Group | Data field | JSON field | Match type |
| --- | --- | --- | --- |
| Microstructure | Texture type | `texture_type` | Text |
| Microstructure | Grain number | `grain_count`, or the count alias `grain_number` | Number |
| Microstructure | Crystal structure | `lattice_structure` | Text |
| Microstructure | Orientation identifier | `orientation_identifier` | Text |
| Discretization and boundaries | Discretization type | `discretization_type` | Text |
| Discretization and boundaries | Discretization count | `discretization_count` | Number |
| Discretization and boundaries | RVE continuity | `RVE_continuity` | Is: Periodic or Non-periodic |
| Material models | Elastic model | `elastic_model_name` | Text |
| Material models | Plastic model | `plastic_model_name` | Text |
| Loading and temperature | Loading type | `loading_type` within `mechanical_BC` | Text |
| Loading and temperature | Loading mode | `loading_mode` within `mechanical_BC` | Text |
| Loading and temperature | Global temperature | `global_temperature` | Number, in K |

Presets recursively traverse objects and arrays, including extra nesting levels,
up to the search depth limit of 32. Field names ignore letter case, whitespace,
underscores, hyphens and other separator punctuation, using the same recognition
as uploads: `Grain Count` and `grain_count` are equivalent.
Only explicit aliases are recognized; arbitrary synonyms are not inferred.
`grain_number` must mean a count, not a grain identifier. Loading fields stay
within mechanical boundary conditions and do not match thermal boundary conditions.
Common metadata such as owner and software version is not duplicated here.
A small synthetic search fixture in `apps/pages/fixtures/search_fields.json`
covers all 12 fields, including `lattice_structure: "FCC"`; it is not a complete
upload template. Local example files, when available, provide additional coverage.

Choose a parameter and enter its value. Text fields automatically require every
entered word; they do not need a Match selection. Numeric fields retain a
comparison dropdown. You can add up to 10 conditions.
All conditions, common fields, and the main search box must match the same data
object. The preset choices are available even before any data is uploaded;
records missing the selected field do not match.

Metadata keywords are included in the main search. Existing bookmarked URLs with
the older `keywords` parameter keep an editable Keywords input while it is active.

- Text presets match **whole words**, ignoring order and letter case. Separate
  search terms with spaces; all terms must appear among the selected field's
  text values. For example, `elasticity isotropic` matches `Isotropic Elasticity`
  but not `Anisotropic Elasticity`. Punctuation within a term is literal, so an
  identifier such as `orientation-123` does not match `orientation-1234`.
  The search does not include parameter names or arbitrary objects.
- Saved **Contains words** and **Equals text** searches retain their previous
  comparisons. Contains words requires all terms but permits substrings;
  Equals text compares a complete value, ignoring letter case. Their Match
  selection stays visible while the saved comparison is active.
- **Match** follows the selected field: counts and temperature offer number
  comparisons, including Greater than or equal to and Less than or equal to;
  identifiers, models, types, and modes use the automatic whole word search.
  **RVE continuity** uses **Is**, with Periodic (`true`) or Non-periodic (`false`).
  Only actual JSON booleans match; strings and zero or one do not.
- Number comparisons support equals, greater or less than, inclusive limits,
  and **Between** with both endpoints included. Numeric strings are accepted;
  booleans and values containing units are not treated as numbers. A comparison
  or range must match one value, not different values for its two bounds.
- **Global temperature** inputs are in kelvin (K). Stored values with explicit
  Kelvin, Celsius, or Fahrenheit units are converted before comparison. The
  nearest enclosing `units.Temperature` declaration takes precedence; units from
  a sibling object are never borrowed. Missing or unknown units and values below
  absolute zero do not match. Negative search bounds are rejected.
- Separate conditions can match different array entries within the same data
  object; they do not require the same phase or boundary condition entry.
  Existing bookmarked JSON paths keep their exact location and original value
  semantics, including raw numeric comparisons without unit conversion. Older
  Ronak field tokens, such as `Grain_Number`, remain usable in existing URLs
  with their original recursive key matching; active legacy fields are marked
  in the form and are not offered as new presets. Retired elastic and plastic
  parameter selectors remain editable under Saved filters when present in a URL,
  retaining their original exact paths and Contains words behavior. These old
  dictionary searches do not bind a parameter name to its particular value.
- Without JavaScript, Match stays visible so a different comparison can be
  selected when changing field types. Use All words for text presets. An
  incompatible comparison produces an error and must be corrected before searching.
- Invalid or incomplete conditions show an error and do not run a broader search.
- **Clear** resets the search, errors, and results while preserving whether the
  Advanced Search panel is open. Submitted conditions remain in the URL, so browser
  refresh and bookmarks preserve them. Do not put secrets in search terms.

Results only include records you own, public records, and private records
explicitly shared with you. Public results appear before private results, with
the newest uploads first within each group. Each result shows Public or Private
without expanding it, and the Search Results heading shows the total number of
matching objects. Search results appear directly below the search form, above
**Live Data Objects**, a separate, compact feed of
the latest 20 public uploads; it excludes all private data, including your own
and data shared with you. Its total counts all public objects, including those
beyond the latest 20, and refreshes with the list every ten seconds while the
page is visible. Individual feed rows omit the repeated Public badge.
It is not filtered by the search form. Longer feeds
scroll within the panel rather than stretching each card.
The feed and notification labels use the identifier and title lookup without
decompressing HDF5 images. Search applies access controls in the database.
Search and My Data show 100 objects per page by default. When more match,
select **Show up to 1000 per page** to work with a larger group. Selections
apply to the displayed page. Filters and total counts cover all matching data.

Common filters and short keyword searches use stored summaries. Advanced
conditions and missing summaries can still require reading each accessible
object. See the [current measurements](docs/qa/2026-12-17-release-readiness.md#measurements)
and the [earlier search measurements](docs/qa/2026-11-01-search-performance.md)
from before HDF5 storage.

## Preparing figures

The browser prepares print figures locally with JavaScript. Check the data
scope, units, labels and any private names or values before sharing a file.

| Where | Control | Contents |
| --- | --- | --- |
| Charts | **Export** on a populated card or additional category page | Plotted counts, distributions or coverage in the current scope. Figure CSV keeps the numeric summary and the mapping for abbreviated labels |
| Study | **Export** in Result curves | Ordered pairs in separate panels or on compatible shared axes. The figure distinguishes supplied and calculated series, reports unmatched tails and identifies coincident traces |
| Study | **Export** by the parameter map | Current axis pages, including empty cells. CSV preserves exact coordinates and counts |
| Graph | **Download**, then **Preview print figure** | All branches for an object, or the displayed page for a collection or selection. Review short labels and remaining metadata |
| Object details | **Export matrix** or **Export XYZ** | One applied tensor record or up to six scalar conditions in supplied order. The diagrams show recorded values, independently of any animation |
| Object details | **Download PNG** beside a curve | Complete selected curve with equal margins, sized for 85 mm. Use the separate curve CSV for full precision |

In the print preview, try **85 mm** or **180 mm** at the journal's final size.
Large graphs offer wider sheets to keep their labels readable. Check the
displayed dimensions before placing a figure. Add an optional panel letter,
edit short labels, hide the title or note, and check **Grayscale**. Any short
codes need a clear definition in the caption. **Suggested caption** describes
the plotted data. Review it against the source before using it.

**Download SVG** keeps text editable. **Download PNG** normally renders at
600 dpi and records the intended size in the file. Large graphs may offer
450 or 300 dpi. If the image exceeds the pixel budget, use SVG. **Save again**
reuses the last file while the preview is unchanged. Figure CSV contains only
the plotted summary. For complete objects and arrays use the original JSON
or the curve exports.

## Charts

The Charts page provides a dataset overview for two scopes. **Public database**
is the default and includes all public objects in the database. **My data**
includes only the signed-in user's public uploads; **Include private data** adds
that user's private uploads. Received private shares are excluded. Public access
still requires a platform account. Other users' private records never contribute
to statistics or linked lists. Old scope=all and scope=shared bookmarks redirect
to Public database; saved selections are retained only on the separate object list.

The overview shows **Data objects**, **Material phases**, **Texture types**
and **Objects with matching components**.
Phase and texture totals count distinct reported names, ignoring case. Missing
names contribute no category. An object counts as matched once if any supported
component appears in both stress and total strain. The scope description above
the totals identifies whose data is included. **View data** opens the objects in
that scope. **Search data** starts a separate search of all accessible objects,
including received private shares. Empty scopes keep search and upload guidance.
Card headings provide coverage counts and inclusion rules on hover or keyboard
focus, with native titles when JavaScript is unavailable. Repeated per-card totals
and explanatory footers are omitted from the visible dashboard.

### Find data objects

The links below the first two charts open the objects behind each count.
**View matches** and **Review unmatched** show the two coverage groups.

* Under **Components**, each object counts once per matching component.
  **Different lengths** shows the subset where the two series have unequal
  sample counts. An unrelated series of a different length does not affect it.
  Equivalent pairs distinguish two supplied series from pairs requiring at
  least one calculation. The separate output links include unpaired results.
* Use **Phases** to open all, matched or unmatched objects reporting a phase.
  A match belongs to the object. It cannot attribute a mechanical response
  to one phase of a material.
* **Setup & texture** links to complete loading combinations, reported software,
  texture and model names. The loading links require a single boundary entry.
* Use **Numeric ranges** for temperature, grain number and discretization
  intervals. **Frequent values** lists up to three exact settings occurring
  in at least two distinct objects when several values exist. Settings are
  ranked by object count, then by ascending value. Temperature matching uses
  kelvin. The full bounds are retained even for labels shortened with ≈.
* Open **Data notes** to see one main reason for each missing match. The
  separate counts under **Fields to check** can overlap. They include conflicting metadata, missing units, unreadable
  values and unrecognized arrays. A field such as `S11` remains available for
  inspection without assigning it a physical meaning.

On a filtered list, **Narrow these results** shows conditions that reduce the
selection and how many distinct objects meet each one. For example, open a
frequent temperature, then choose a matching component or an output type that
occurs in only part of that selection. Each step retains the preceding conditions. Remove an individual condition to widen the
list or choose **Back to Charts** to see the whole scope.

### Reading the eight charts

- **Phase** shows a dot at the total object count for each name and a green
  segment for the subset with matching components on the same axis. Both
  counts appear next to each row. Hover details include the share of the
  selected scope and the matched share within that phase. The trailing
  `(synthetic reference)` test marker is ignored
  when grouping names: `Copper` and `Copper (synthetic reference)` share one
  category, and each object counts once even if it supplies both names. Saved
  phase filters use the same grouping. Other parenthetical qualifiers remain
  part of the name. Full names wrap onto multiple lines, including in expanded
  categories. Object lists, detail pages, stored JSON and downloads keep the
  original names.
- **Stress–strain coverage** uses a donut chart for the exhaustive, disjoint
  classes with and without matching components.
- **Constitutive models** compares reported elastic and plastic model names
  with separately colored horizontal bars. Elastic models come first, then
  plastic models; each family is ordered by object count. Up to three models
  from each family appear initially, with the rest under **More categories**.
  Each object counts once per model and can appear in both families. The heading
  reports how many objects name at least one model. The explicit fixture marker
  `No plasticity in this elastic reference` is excluded from model counts;
  original metadata, downloads and saved filters retain it. Complete model names
  wrap onto multiple lines, including expanded categories; row heights grow with
  the text so names and bars remain aligned. The Elastic and Plastic color legend
  identifies families without repeating them after every model name; hover
  details retain the family. Specific models remain separate.
- **Loading types & modes** uses a heatmap of type and mode combinations reported
  together in the same mechanical boundary entry. Each object counts once per
  combination, even when several entries repeat it. Incomplete or nontext pairs
  do not enter the matrix or its axes. Hover over a cell to read the pair and its count.
  Mode is centered below the columns; Type is vertical and centered beside the rows.
  Both titles use the same gap from the names. The type label column fits its text
  so short names do not leave a large blank area beside Type. Cells retain their
  exact counts; the separate gradient scale is omitted.
- **Temperature** shows a histogram in kelvin. The heading tooltip reports objects
  with a usable temperature out of all selected objects. The summary shows
  the median and both extrema in K or a single value when all observations agree.
  The chart uses 12px text at its maximum width of 420px, with Objects vertical
  beside the count axis and equal gaps between the two axis titles and their ticks.
- **Grain number** shows a box plot of phase observations. Quartiles use linear
  interpolation at positions `(n - 1) × p`, where `p` is 0.25 or 0.75; the median
  is the central observation or the mean of the two central observations.
  Whiskers show the actual minimum and maximum, with no outlier classification.
  A constant value is shown as one point, with no whiskers or box legend.
  The heading tooltip keeps phase observations and distinct-object counts separate
  and explains the box, median line and extrema. The summary shows Q1 and Q3,
  the median and both extrema, or one value for constant observations.
- **Texture types** uses independently sized bubbles; circle area is
  proportional to object count, rather than a share of a disjoint whole.
  Counts and complete wrapped names appear beside the circles; the heading tooltip
  explains their area and reports the number of objects with texture metadata.
- **Software** compares reported software names with vertical columns.
  Complete names wrap below the columns. Abaqus and Abaqus CAE spellings, ignoring
  case and separator punctuation (including `abaqus/cae`), share the **Abaqus**
  category. Multiple aliases within one object count once; old software filters
  use the same grouping. Other names stay distinct, and stored JSON, exports and
  object-list descriptions retain the supplied names.

Long category labels also wrap in expanded charts. Plot areas scroll vertically
when unusually long uploaded text needs more space, keeping the dashboard compact.

The dashboard has no chart filter strip, Filters form or category selector.
Old overview URLs containing chart conditions or preferences redirect to the
overview for the same data scope, clearing those conditions and pagination.
Explicit private inclusion is preserved; repeated or invalid scope arguments
remain invalid. All eight charts describe the selected data scope.
Chart marks, category labels and the coverage legend show an immediate floating
tooltip with JavaScript. Keyboard focus shows the same information; moving away,
scrolling or pressing Escape clears the tooltip. Clicking a chart does not
navigate, add conditions or reload the page. Without JavaScript, the SVG charts,
native hover descriptions and ordinary controls remain available.

**View data** opens a separate object list for the current scope. Saved selections
remain supported only on that list (`show=objects`), combining conditions with AND
on the same accessible object. Invalid conditions show errors and no records;
individual removal links and clearing remain available there. Loading type and
mode bookmarks match labels across the same object, while heatmap counts require
them together in one boundary entry. Returning to Charts restores the scoped
overview. Private inclusion and access checks remain intact through pagination.

Each chart retains its denominator and units. Per-card **Data table** sections
are omitted. Hover over marks or labels to read full category names, exact
counts and percentages. **More categories** appears only when a category chart
has more than six labels; it expands a bounded scrolling chart of the remaining
categories. Loading initially shows up to six types and four modes;
**More combinations** shows observed combinations outside that initial matrix.
Lists of more than 24 additional categories or combinations have page links.
The first page and later pages use the full scope for counts and percentages.
These expansions and hover details work without JavaScript. The compact coverage
legend beside the donut retains its two counts and percentages, with a visible
explanation that availability requires stress and total strain for the same
component. The dashboard has no Additional statistics or Source records sections.
Object titles on **Data objects** open detail pages; **Back to Charts** returns
to the complete data scope. Historical model, loading, discretization,
equivalent-output and note filters remain valid on bookmarked `show=objects`
lists. Data with no usable temperature or grain number retain explicit empty
chart cards instead of a fabricated value.

Category counts deduplicate each object per case-insensitive label. Multiple
phases, software descriptions, models or loading conditions can contribute to
several labels, so their percentages can sum to more than 100%; they use bars,
lollipops, independent bubbles, a heatmap or tables, never a misleading
composition pie. Output availability includes all
supported components and supplied equivalent arrays. Calculated equivalents
require an absent equivalent field and all six components, following the detail
page. Matching stress–strain requires a common component in both groups; the
legacy result=paired filter continues to mean both groups are present.

Numeric histograms retain exact Decimal boundaries, equal-width intervals,
empty bins and an inclusive final maximum. A constant value has one frequency
column in the temperature histogram or one point in the grain box plot.
Temperatures convert only from explicit supported Kelvin, Celsius or
Fahrenheit units; missing, unknown, invalid and below-zero values are excluded.
Grain counts are phase observations. Bookmarked intervals deduplicate matching objects.
Numeric summaries retain original extrema and precise interval bounds, including
large neighboring integers and fractional medians and quartiles; labels may use
a visible axis or interval offset for readability. Category and grain interval
bookmarks count distinct objects; the box describes phase observations.
Integer ranges in the finder show the first and last eligible integers,
both inclusive. The links and hover descriptions retain the original Decimal
bounds. Existing numeric interval bookmarks keep their exact comparisons.
For numeric strings, Charts reads the original scalar at the recognized
metadata path before any binary rounding. Counts must be whole and nonnegative.
Chart observations support up to 512 significant digits, a minimum adjusted
exponent of −512 and a magnitude that fits a finite double. These bounds limit
the cost of interval arithmetic for extreme input. Stored values are unchanged.

Plots use server-rendered SVG with native hover details, remain visible without
JavaScript, and need no chart-library network dependency. Statistics read shared
metadata compatibility summaries without retaining raw curves. Functional
conflicts never select a value silently. Notes and availability are not upload
validation results or evidence of physical comparability. Individual response
curves and downloads stay on the detail page; stored JSON and exports are
unchanged.

### How Charts reads large datasets

On write, Charts and Study share the scan of the supplied mechanical arrays.
Migration `pages.0028_chart_summary` adds a nullable binary field for compressed
descriptive labels, exact numeric metadata, lengths and availability flags.
This summary contains no curve samples, user IDs, object titles, grants or
object identifiers. It is derived from the original metadata and can be rebuilt.

Each request applies the current scope in the database, groups equal summaries
and weights them by the number of objects. A single pass counts categories and
numeric frequencies. The list reads titles and identifiers only for its visible
page. No private result cache is shared between users. New uploads, changes in
visibility and deletions appear on the next request.

The deployment runs `backfill_chart_summaries --all` after migration. For a
bounded pass use `backfill_chart_summaries --limit 100`. The command locks
one pending row per transaction and can resume. Until it finishes, Charts
reads the remaining source objects individually, so existing records continue
to count. See [measurements and verification](docs/qa/2026-12-18-charts.md)
and the [earlier measurements](docs/qa/2026-11-01-charts-performance.md).

## Graph

Open **Graph** at `/graph/` to find an accessible object by title or identifier.
Its graph uses the same nodes, inspector and downloads as **Graph** on the
object detail page. Opening a saved collection from here goes directly to
**Explore relationships**. The separate **Collections** entry at
`/graph/collections/` opens saved collections at their **Parameter map**.

Choose a scope before searching or browsing. **All accessible data** is the
default. It includes public objects, your own private objects and private
objects shared directly with you. **Public only** includes objects visible
to everyone signed in to the platform. **My data** covers all your uploads,
including public ones. **Shared with me** shows only private objects that
other people have shared with you.

The globe marks public objects, the lock marks your private uploads, and
the people icon marks private objects shared with you. These indicators
appear on object cards and in graph images. They reflect your access when
you opened the page. They do not change sharing settings or become part of
the original data or the object graph JSON-LD.

In Search or My Data, select objects on the displayed page and choose
**Open in Graph**. Explore
the selection immediately, save it with a name and optional description, or add
it to an existing collection. One object can belong to several collections.
Collections are private to their owner; their membership never grants access to
the underlying data. Each authenticated browser retains eight temporary selections,
with at most 500 objects per selection; saved collections hold at most 1,000 objects.
Temporary membership is stored in a locked database bucket so simultaneous additions
from different tabs cannot overwrite each other. Temporary selections expire seven
days after creation or their last change, or when the bound session expires. Viewing
a selection does not extend that deadline. Existing session selections remain
readable and are adopted once during the next selection change.

The **Parameter map** uses supplied
global temperature and discretization count; **Swap axes** reverses their placement.
Each populated cell shows its exact accessible record count. Click a cell or row
to filter the member browser, pin records across cells, then open **Compare records**.
Rows include all horizontal values, including those on other axis pages. Each axis
shows eight values per page; empty windows and unavailable parameters remain explicit.
**Explore relationships** remains available beside the map and comparison.

Temperature units stay separate, with an explicit unit selector and units attached
to the temperature axis. Exact decimal sorting preserves large integers and numeric
text without converting units or parsing formatted labels. Missing, ambiguous,
invalid and unsupported-unit records appear in coverage counts outside the grid.
An empty cell means no visible records in this collection, not a recommended future
experiment. Map coordinates describe recorded values and do not establish scientific
comparability. Multi-phase grain counts are not collapsed into one coordinate.

**Select more data** opens Search with the current collection or selection as
the destination; **Select from My Data** does the same for owned uploads.
**Add selected objects** adds directly to that destination, deduplicates members
and returns to the original group, page and presentation. Temporary selections
keep the same selection URL. Filters and Clear retain this destination. The
**Save or add selection** disclosure keeps optional saving controls compact;
saving records collection membership, not an exported research package.

Each workspace has **Parameter map**, **Explore relationships** and **Compare records**. Browse or
search accessible members and select up to four records across pages. The first
record is the reference; **Use as reference** changes its position. Compare shows
16 recorded metadata fields, grouped by topic, including phases, model names, discretization,
temperature, loading conditions and mechanical output availability. **Differences
& gaps** hides matching rows while retaining missing, ambiguous and partial values.
The member browser can collapse to leave more room for the comparison.

**Inspect detailed parameters** opens the actual supplied
constitutive model parameters, recorded model units, loading values and steps,
and top-level units for the complete comparison. The brief overview shows actual
differing or incomplete values; the expandable table retains each source field.
Model-name and loading-type summaries remain clearly labeled as such. Phase,
condition and array positions stay in their supplied order; equal names do not
align different phases, and arbitrary model units are not assigned to parameters.

The detailed table has **All fields**, **Differences** and **Incomplete** views,
plus field-name and path search. The visible count follows those controls while
the overall inspection counts and limits stay visible. **Show field** in a
difference card opens the table and focuses that exact field, clearing incompatible
filters. Field and reference columns stay fixed while scrolling across additional
records. Native GET forms work without JavaScript; the enhanced controls filter
the existing bounded rows immediately, without reading source JSON again.

**Save analysis**, above the workspace, saves the selected records in reference
order, map position, candidate criteria, comparison and detail filters, curve
component, strain and presentation, plus a name and optional personal notes.
Open an item from **Saved analyses** to continue it; **Save changes** explicitly
updates it and **Save as new** preserves the earlier analysis. The compact editor
stays collapsed until requested or a form error needs attention. Actual unsaved
name or note edits receive browser navigation protection; routine view changes do
not. Unconfirmed saves retain the entered text and require checking saved analyses
before another attempt, with no automatic mutation retry.

Analyses belong to the private collection and never grant access to its records.
Saving requires two to four currently accessible members. Temporary selections
must first use **Save collection**, which retains their study choices. Each
collection holds at most 100 analyses; the list has 12 entries per page. Names are
limited to 120 characters on one line, notes to 5,000 characters, and validated
view state to 16 KiB. Deleting an analysis leaves the collection and source records
unchanged. Migration `0019_savedstudyanalysis` adds its table.

Opening checks the entire saved selection and warns if accessible source JSON
changed since saving. It never silently accepts a new baseline. Source checks
compare digests only after current access and uncompressed byte checks, with
16 MiB combined JSON per saved selection. No source JSON is copied into an
analysis. Missing access or membership prevents reopening the selected set rather
than dropping records. Concurrent edits require matching revisions; conflicts
return 409 and retain the submitted name and notes. Source changes and matching
digests are technical revision checks, not scientific identity claims.

Detailed inspection is an explicit native GET action. It rechecks ownership,
membership and current access under collection and ordered object locks, and checks
uncompressed JSON byte lengths before loading the complete selected set. Requests
over 16 MiB retain source links without a partial inspection. Traversal is bounded
to 6,000 nodes and depth 30, with 32 entries per array, 300 table rows and 512
characters per cell. Missing, conflicting and shortened content stays incomplete;
the interface reports omissions and links to complete source data. Original numeric
text, scalar types, zero/false, arbitrary parameter names and uploaded JSON are kept.

Map coordinates and inspection choices survive signed source navigation, manual
relationship actions and temporary collection saves. Current version 3 collection
summaries contain a small map projection; warm map aggregation does not load raw JSON. Map and
comparison preparation share the existing request allowance, and an incomplete
preparation shows progress without partial map counts. Deployment backfill prepares
outdated summaries in restartable batches. Without JavaScript, grid links, pinning,
parameter inspection and source return remain ordinary forms and links.
Enhanced presentation changes refresh signed return links through an authenticated,
non-cacheable endpoint. Saving and ordinary source navigation wait for that state
to be confirmed; a connection failure preserves inputs and offers an explicit
retry. Bounded compressed tokens also support valid multibyte search text.

Comparison means recorded values, not scientific equivalence. Phase and loading
entries retain their order; explicit units and original numeric text remain
distinct. Each field shows up to eight entries of 240 characters, within a 32-KiB
projection. Incomplete or shortened summaries are never classified as complete
matches. **Recognized fields** shows schema locators; **Metadata** and **Curves**
open the source record with a return link to the same comparison.

**Find comparison candidates** searches the accessible records in the current
collection or temporary selection against the first pinned record. Choose at least
one recorded field to keep the same and a different field that must vary. Results
show the reference and candidate values behind every decision, separating matches,
incomplete information and contradictions. Only selected fields are checked; names
and matching settings do not establish physical comparability. Open a candidate
with its reference or add it to the current comparison. Matching results have
25-entry pages; the incomplete-information section previews up to ten records.
Candidate search prepares the complete accessible scope before returning results,
sharing the existing 25-record, 16-MiB, one-second preparation allowance with the
graph and selected comparison. A bounded preparation step never presents partial
candidate counts as a completed search.

**Result curves** loads arrays only when opened in a two-to-four-record comparison.
Choose equivalent or tensor components and total or plastic strain. Separate panels
retain each curve's own scale; an explicit overlay uses shared axes only when all
records have the requested pair and recognized matching stress and strain units.
There is no unit conversion or claim of scientific equivalence. The full paired
samples retain their original order, including loops; hover and keyboard inspection
show a recorded sample index and values. Selecting a curve highlights its record
and settings column. Supplied equivalents take precedence; eligible calculated
equivalents and unpaired tails are identified. Missing or conflicting sources stay
visible with an explanation and links to the original record.

Curve requests recheck the complete selected membership and current access, reject
more than 16 MiB of uncompressed JSON or 100,000 paired samples in total, and return
no partial curve preview when over budget. Larger records remain available through
their individual detail pages. Native criteria forms, selectors and source links
work without JavaScript; drawing and sample inspection need JavaScript. Candidate
criteria and curve selectors survive signed source navigation and relationship
editing. Uploaded JSON, permissions and existing exports remain unchanged.

Selecting two to four records focuses Explore on those objects and their existing
manual relationships. Clear the selection to return to whole-collection browsing.
Comparison selection, reference order and browser scope survive detail navigation
and relationship editing. Saving a temporary selection retains its comparison.
**Download comparison (CSV)** exports the displayed metadata snapshot and states,
with spreadsheet formula protection. Original JSON exports are unchanged. A
revoked or nonmember comparison object rejects the whole comparison rather than
silently dropping a selected record.

Collection views distinguish **Declared relations**, **Software names**,
**Phase names** and **Collection members**. Declared relations come only from
supplied top-level `relation` strings, with explicit DOI spelling variants
recognized as the same reference. Other reference text remains case sensitive.
Software and phase names are discovery groups, not proof of shared scientific
identity, matching model parameters or a dependency between simulations. Missing
metadata has its own group. Selecting a group reveals its objects; group and
object lists each use 25-entry pages. A compact table shows supplied identifiers,
phase names, software versions and loading types and modes. Graphs retain small
metadata summaries, not raw mechanical arrays.

Overviews with at most eight accessible objects automatically show their object
nodes when the complete graph fits within 25 nodes. An object shared by several
groups appears once with all its group connections. Without supplied references,
the default view shows collection members; explicit grouping choices are retained.
Large collections continue to use bounded group and member pages.

Collection graphs read internal scalar metadata summaries instead of repeatedly
loading mechanical arrays. Uploads and data saves prepare these summaries; raw
data updates invalidate them. Deployment prepares existing records with
`backfill_collection_summaries --all`, using a fixed starting range and batches of
100. The command upgrades missing and outdated summaries to version 2, including
the bounded comparison projection. Ordinary graphs can still use legacy summaries;
comparison requests prepare only their selected outdated records. The command can
be interrupted and rerun without changing original JSON.

If old summaries are still missing, the page prepares a bounded batch and shows
actual progress until the complete graph is available. Each web request checks at
most 25 missing records, permits at most 16 MiB of verified JSON bytes, and checks
a one-second work budget between records. This is not a hard timeout for an
individual database operation. Unknown or oversized old records require the
operator preparation command; the page reports that requirement without fetching
their arrays or presenting a partial graph. Without JavaScript, Continue preparing
performs the next bounded step. Interrupted automatic preparation stops until Retry.

Operators can run `clear_expired_graph_selections` to clear expired membership and
remove buckets whose actual Django session is no longer live. Empty expiry markers
remain while a live session could still contain old entries; stale session writes
cannot restore evicted or expired selections.

Use **Edit collection** to change its description, and the member table to
remove selected objects from the displayed page. **Delete collection** removes
only the grouping, never its data objects. Saving or adding a temporary
selection rechecks every object and rejects an unavailable member without
partial changes. Reads, counts and exports exclude inaccessible members after
access is revoked. **Edit collection → Clear unavailable members** explicitly
removes those references and frees collection capacity without deleting data or
revealing hidden member names or counts. Collection JSON downloads stream currently accessible
members' original JSON as an array; a stale temporary selection instead asks
the user to select again rather than silently exporting a partial selection.
Collection graph images export the current page and view, including offscreen
nodes, and explicitly label that scope. Copy link retains the collection,
group, pagination, selected node and card presentation; collection links remain
private and temporary links belong to the current session. RO-Crate packaging,
actual input and output file storage, collection sharing and ontology validation
are not part of this release.

Saved collections support **Manual relationships** between their accessible
data objects. Choose **Draw connection**, drag a purple connection point to
another object, enter a name such as “uses output from”, and choose **Save
relationship**. The **Link** tab lets you enter a custom label, choose a
standard predicate, or do both. The Dublin Core terms **References**,
**Is part of**, **Is version of** and **Requires** describe the relationship
from the first selected object to the second. For **Is derived from**
(`prov:wasDerivedFrom`), put the output in **From** and the documented input
in **To**. Supply an optional evidence note of up to 1,000 characters, such
as a methods section or workflow identifier. Clicking or
pressing Enter on the source and destination also
works. **Add relationship** provides From / Relationship / To controls for all
accessible members, including objects on different pages. Save temporary
selections as collections before editing their relationships.

Manual links use dashed purple arrows and explicit Manual labels. Click a link
or its **Show / edit** entry to change its name or endpoints, or delete it.
Selecting a saved relationship focuses both objects even across member pages.
**Show collection members** returns to the ordinary member view. Original
metadata-derived connections remain read only. User-entered relationship names
are annotations, not ontology validation or inferred scientific facts.

Names must contain 1–120 characters on one line. A collection supports up to
1,000 manual relationships; self-links and identical directed links are rejected.
The relationship list uses 12-entry pages and a graph shows at most 100 manual
connections among its visible objects, with exact scope counts. Each save checks
current access, membership and revision. A stale tab receives a conflict and must
reload the saved relationship; an interrupted request keeps the entered values
and asks the user to check saved state before retrying. Ordinary forms work
without JavaScript.

Annotations belong to the private collection and never change uploaded JSON.
Removing a member deletes its incident annotations, while revoking data access
hides affected annotations until access returns or unavailable members are
cleared. **Download relationships (JSON)** exports a separate versioned document
with accessible endpoint IDs, supplied identifiers/titles, display labels and
any evidence notes.
Typed links also include the selected term's URI in `predicate`.
**Typed relationships (JSON-LD)** exports the owner's standard assertions with
the same object addresses used in each **Object graph (JSON-LD)** download.
Evidence notes and links with only custom labels stay in the manual JSON export.
Original-object JSON downloads remain unchanged. Graph SVG/PNG downloads retain
manual arrow styling and omit editing handles.

Individual objects have a **Graph** tab on their detail page. Existing
`/graph/?object=...` links still open the standalone object workspace, and
`/graph/?choose=1` opens its chooser. The object graph maps selected workflow
metadata from one record. It shows creators, references, simulation software, phases,
constitutive models, loading conditions and available mechanical outputs.
When the record includes `origin`, its node describes how the geometry was
generated. The top-level `software` field identifies the tool used to run
the simulation.

Each recorded `microstructure` snapshot has its own node in the supplied
order. Use the inspector for snapshot metadata and the original JSON for
the full grain and voxel arrays. To document a known relationship between two
objects, the collection owner can add a directed assertion.

Repeated branches start folded to leave room for the workflow. Open a group
or an output card to see the individual entries. **Find nodes**, direct links
and browser history reveal the selected entry even inside a folded branch.
Use **Collapse group** to return to the overview for that branch. Image
downloads include every branch, regardless of which ones are open.

Select a connection to see **Why are these connected?** Blue lines indicate
recorded fields. Amber lines identify calculated series and the inspector
links to the six component series used at each sample index. **View curves
and download data** opens the selected series in the detail plot. If the
chart library cannot load, raw values and CSV remain available. **Unmapped
fields** previews up to five entries in each of up to 20 unrecognized result
fields. Names such as `S11` alone do not determine their units or meaning.

### Find related data

Select a node and choose a field under **Find related data**. The record
card also offers shortcuts to the first occurrence of several fields. Opening
an object from a collection or temporary selection starts within that group.
**Match within** lets you switch to any of the four scopes. Changing scope
clears the current picks and starts at the first page of matches.

The source stays visible so you can compare a private simulation with public
results. When you choose **Public only** with a private source, the page
shows a reminder and a link to choose a public source. For a presentation
with only public objects, start with a public source and use **Public only**
for the matches. Check collection names and annotations before sharing any image.

The server reads the chosen field from the source record. Supported matches
include software name, software with an exact version, phase name, model name
within a model family, loading type and mode within one entry, creator name,
an unambiguous valid ORCID iD, a declared reference and an explicit state ID
on an undeformed grid. The inspector explains the normalization rule and
shows the field paths and values from both objects. Paths use compatibility
names with positions starting at zero. Each result shows its first matching
entry. Empty, conflicting or oversized labels are excluded.

Gray dotted connections mean only that the recorded values match. They
establish neither scientific equivalence nor derivation. The graph shows up
to five matches. The list below it shows 25 objects per page. Follow
**Explore object** to inspect another record or keep up to three matches
beside the source across pages. **Compare**, **View curves** and **Save as
collection** open a new temporary selection with the source first. Saving
membership requires a separate confirmation. The starting collection stays
unchanged.

The internal index stores matching keys, paths and short evidence values.
Uploads and ordinary data saves refresh it. After a direct database update
through the application queryset, run both preparation commands in Local
Setup. The commands can resume after interruption. An incomplete index
within the current access scope produces an explicit preparation message
instead of a partial count.

### Navigate the object graph

Object links from a collection retain a **Back to ...** link across Details,
the Graph tab, the standalone workspace and copied node links. It restores the
collection's grouping, group page, object page, Compact/Detailed presentation,
comparison selection/reference order and member-browser scope.
The signed navigation context is user-bound and rechecks ownership and current
access; an unavailable context does not reveal a private collection title or
block an otherwise accessible object's detail page.
The object chooser combines title or identifier search with a bounded list of 25
objects per page. Click a record row to open its graph directly. **Change data**
opens the same list above the current graph, and **Close chooser** returns to the
canvas. Searches require all entered whole words, ignoring case and word order.
Browsing pages or clearing search words keeps your scope and current graph.
Switching to a scope that excludes the open object closes its graph. With
JavaScript, the selected node and card view also survive chooser navigation
and searches. **Copy link** retains **Public only** and omits personal
filters and search words. Recipients need their own access to the object.

Models connect to their own phase; equal phase names do not merge distinct
entries. Select a node with the mouse or Tab and Enter to read its complete name
and details. The inspector shows supplied model parameters and model units,
phase texture and grain number, recorded creator affiliations and software
versions. Large parameter containers are labelled summaries with a link to the
complete data; model parameters show up to 20 fields before a remaining count.
Loading conditions stay separate and show their supplied type, mode, vertices,
constraints and load record count without interpreting signs or steps. Output
nodes report each available series' full sample count and units, distinguishing
supplied series from calculated equivalents used by the plots. Links return to
the record's metadata, available loading panel or curves and downloads.

Incoming relationship names appear at each card's connection header, so links
such as **Has phase** and **Uses elastic model** can be read directly on the
canvas. **Compact** shows names and relationships. **Detailed** adds up to three
supplied fields per card, including available model units before parameter
previews. Full labels and all inspector details remain available in both views.
Cards use only the space needed for their supplied previews; no missing fields
are added. Switching views updates the layout immediately and retains the
selected node. Detailed inspection starts at a readable zoom of at least 100%;
use Fit for a full overview.

The **Find nodes** tab searches node names and displayed details using all
entered words and an optional node type. Selecting a result brings a readable
node into view. The **Details** tab lists incoming and outgoing connections as
links. Selection is bookmarkable with **Copy link**, survives reload and browser
Back, and keeps the record's existing access requirements. The optional
`view=detailed` URL argument preserves the expanded cards in shared links.

Drag the canvas background to pan, use **+ / −**, **100%**, **Fit**, **Center node**
or Ctrl/Command + scroll to navigate, and use **Focus connections** to emphasize
the selected node's immediate neighbors. With the canvas focused, + / − zoom,
0 fits and / opens node search. **Download** saves the complete single-object graph as SVG or
PNG, including nodes outside the current viewport or focus. Exported images use
the chosen Compact or Detailed layout and include its visible relationship
names and field previews. Filenames identify the layout. The direct SVG download keeps
complete names and preview values in titles. PNG is bounded to 8,192 pixels per side and
16 million pixels total. Original JSON uses the existing permission checked export.

**Preview print figure** starts with editable short labels for records, collections,
creators, jobs, references and geometry origins. It removes their detail fields,
the access badges and all node and connection tooltips from the print file.
Other values such as model and phase names are still visible. Check these before
sharing. **Include names and SVG tooltips** restores source labels and can reveal
identifiers, full field values and manual link text. This choice resets on close.

Use **Full view** to expand the graph and its inspector together. The arrow
buttons by the node query move between matches. Esc returns from the
foremost dialog while keeping the selection and draft edits.
Large graphs scroll inside the canvas and long names wrap in the inspector.
Empty selectors and records without related metadata have explicit empty states.
Without JavaScript, GET search, record links and the two view links remain
usable, and graph links reach ordinary node detail sections. Graph uses the
shared metadata compatibility view and the same access rules as detail pages;
malformed or repeated object selections are
rejected. The graph summarizes metadata and availability, not scientific
comparability or validation results. It does not modify uploaded JSON, infer
scientific dependencies, or require an ontology service or graph database.

### Explore a strain series and relate two objects

The vocabulary at `/graph/vocabulary/` defines the node types and predicates
used in the mapping. It identifies project terms and terms adopted from Dublin
Core and W3C PROV, and provides the project definitions as RDF Schema in JSON-LD. Integration
with external materials ontologies and automated modeling workflows remains
future work. Within an object, the inspector
links each relationship to its definition. An explicit `job` entry forms a
job node with its supplied attributes, including `user` when present.

1. Open `02-Edge-Force-Steel` in **My Data** and choose its **Graph** tab.
   If you need a sample, upload the [synthetic steel example](example_json_files/boundary_condition_examples_20261008/02_edge_compression_steel.json).
2. Select the **force · static** loading condition. The inspector shows its
   recorded fields and the meaning of its connection to the data object.
   Expand the field mapping to compare source fields, node types and relationship
   definitions across this record.
3. Select **Total strain** and follow **strain_11** in its outgoing connections.
   This node represents one supplied series with 51 samples and recorded unit
   `1`. Its sample values retain their original order. **Object graph
   (JSON-LD)** exports the full ordered series with its node type and relationships.
4. For a cross-object example, select two documented versions of a dataset in
   **My Data**, open the selection in **Graph** and save a collection. In **Add
   relationship**, choose the revision as **From**, **Is version of** as the type
   and the earlier dataset as **To**. Save and open **Download relationships
   (JSON)** to see the two endpoints and the `dcterms:isVersionOf` URI. Each
   member's **Graph** tab opens its own internal structure.

## Data Object Details

**Details / Graph** beside the record title switches between metadata and
visualizations, and that object's relationship graph. **Open in Graph workspace**
opens the same object in the standalone workspace. Graph links return to its
metadata, boundary conditions or curves. The Graph tab does not embed curve
arrays or load the plot and 3D scripts; all existing detail exports remain.

The FAIR Data Assistant button is available inside the signed in workspace,
including search, upload, details, My Data, and account settings. It is absent
from the home, login, and registration pages. Upload and detail pages retain
their specific suggestions and data context; questions require authentication
and data access.

Press Enter to send a question or Shift+Enter to add a new line. Confirming
an input-method composition does not send. **Browse help topics** stays below
the input beside **Send**.

The assistant matches English and Chinese questions to maintained platform
answers with a small multilingual model running inside Django. It uses no
external model API, API key, model training or live support handoff. Answers
remain in English. **Browse help topics** opens nine general categories:
Getting started, Prepare data, Upload, Search, Access and sharing, My Data,
Reading data and plots, Charts, and Account. Current object is also available
on detail pages. There are 76 prepared guides and six current-object summaries.
Each category offers at most six questions per page, with page buttons and
`more`/`back` navigation. Exact menu choices work even when semantic matching
is unavailable. See the [coverage and maintenance guide](docs/assistant-coverage.md).

Ambiguous questions offer choices: `data form` asks about JSON format or the
upload form; `format`, `which fields?` and `how big?` can continue that conversation.
Numbered choices such as `the second one` refer to the last suggested questions,
up to the sixth question on a category page. Password and ORCID questions can
offer more specific choices before answering. Answers link to relevant pages
and suggest the next related tasks, including troubleshooting and current limits.
A complete new question can change topics. Low confidence produces clarification
or platform help choices; this is not a general chat or answer generation model.

The answer catalogue and representative phrases live in
[`apps/pages/assistant_knowledge.py`](apps/pages/assistant_knowledge.py), grounded
in these platform rules and the bundled schema profile. Upload allowances come
from active settings. [`apps/pages/assistant.py`](apps/pages/assistant.py) handles
matching and follow-ups. Object summaries recheck access on every request.
The assistant does not execute searches, modify data, fit curves or inspect
selected upload files. Questions and object contents are never sent to a model
service or retained in its example cache. Page memory holds the visible messages
and a signed topic/choice token bound to the user and current object, expiring
after 30 minutes. Browse help topics resets the topic; navigation or refresh
clears the page conversation.

Run `manage.py prepare_assistant_model` during setup as described below. It fetches
about 118 MiB of public model assets, pinned and SHA-256 checked in
[`apps/pages/assistant_semantics.py`](apps/pages/assistant_semantics.py), into the
ignored `.assistant-models/` directory. The model is the Apache-2.0 licensed
[multilingual MiniLM](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2),
using its quantized ONNX export and SentencePiece vocabulary. Questions never
trigger a download. See the [operator runbook](docs/deployment/public-pilot.md#local-assistant-model)
for deployment and resource limits.

Standard field names follow the
[MiMeDat schema, version 1.2.0](https://github.com/Ronakshoghi/MiMeDat/blob/511cb98b02270d7f31b55243ff49cfef6c7b240d/microstructure_sensitive_mechanical_metadata_schema.json):
`phase_name`, `processor_specifications`, and the underscore-separated names
inside `origin`, such as `software_version` and `input_path`.

Supplied top-level `$schema`, `$id`, `version`, `type`, and `description` appear
first, in that order, matching the schema document's opening fields. These rows
show uploaded values, not values copied from the schema. `description` appears
only once, near the beginning of the list.

The remaining fields follow the schema's `properties` order at every level,
whether required or optional. For example, `identifier` precedes `title`,
and the creator fields stay together. Nested order also covers the general
constitutive model and microstructure schemas referenced by the main schema.
Only supplied fields are shown; missing fields are not added as placeholders.

Fields not defined at that path follow the schema fields at the end of the same
object, retaining their relative stored order. They stay inside their original
parent without an Additional metadata group. Freeform parameter objects retain
their stored field order. Display ordering uses local field lists and does not
fetch uploaded schema URLs or validate nested data. Object key order in JSON is
not a validation requirement; the schema's declaration order is used here as a
consistent presentation rule.

Top level `mechanical_BC`, `stress`, `total_strain`, and `plastic_strain` are
omitted from the metadata list because the boundary condition view and plots
below use them. Fields with those names inside another object remain visible.

Collapsible groups follow actual JSON objects and arrays of objects, including
objects with only one child. Flat fields such as creator_affiliation,
creator_institute, and creator_group remain separate; shared name prefixes do
not create groups. Arrays containing multiple objects keep separate Item 1,
Item 2 groups. Short scalar lists stay inline, while long numeric and complex
arrays offer Show values. Strings, numbers, booleans, nulls, empty containers,
and mixed arrays remain displayable.
Expanded numeric arrays flow horizontally and wrap to fit the available width,
preserving all values and their order.

Each metadata group shares an aligned field-name and value column. Field names
use their natural width up to 48% of the group, leaving space for values; long
names and content wrap within their columns. Compact indentation and subtle
vertical guides keep expanded nesting readable without wasting page width.

Original names, literal punctuation, values, and array item order are preserved.
Download JSON exports the complete stored object, including the four fields
omitted from the metadata list and any values not used by the visualizations.
Upload validation and access rules are unchanged.

Plots read supplied `stress.equivalent_stress`,
`total_strain.equivalent_strain`, and
`plastic_strain.equivalent_plastic_strain` arrays. Supplied curves take precedence
over calculated values. Only absent equivalent fields are supplemented from
complete tensor components using the existing formulas; an explicitly empty
equivalent array stays empty.

The plot section can download the current X/Y series, all available curves, or
any checked subset as CSV. CSV columns use full field paths and available units;
calculated equivalent curves are marked `(calculated)`. Numeric values retain
their stored precision. The `index` column starts at zero and refers to array
position, not time. Columns of different lengths keep every sample, with blank
cells at the end of shorter columns; no interpolation or resampling is applied.

My Data and search results also offer CSV export for selected objects. One
object downloads as one CSV; multiple objects download as a ZIP containing one
CSV per object, with identifiers (or titles) and record IDs in the filenames.
These are UTF-8 CSV files, not Excel workbooks. Every selected object must still
be accessible and contain an exportable curve; otherwise the full download is
rejected with a message instead of silently omitting objects. Existing JSON and
PNG downloads remain available.

Detail curves use the Charts palette, with a blue line and no endpoint markers
or grid lines. Their canvas is centered at a fixed 720 × 480 CSS pixels on
desktop, with width capped by the available panel space to prevent overflow.
Two Cartesian axes intersect at the actual origin, without arrowheads,
and with a separate zero label for each axis; no rectangular
frame is drawn. Each range covers the paired data extrema and zero independently,
without making signed ranges symmetric. An entirely zero coordinate uses a
positive range. Small signed values retain their actual signs and scale.
Zero endpoints close at the origin; nonzero endpoints whose labels are readable
and clear of both zero labels leave another 16 CSS pixels of axis line beyond
their ticks. Tiny endpoints crowded against zero get no extension; their true
signed range and all data remain unchanged.
Adjacent quadrant pairs show the relevant half plane; diagonal pairs and curves
spanning three or four quadrants use all
four quadrants. This follows the actual signs, including tiny recorded reversals.
Nonzero tick labels sit 8 CSS pixels beside the actual axes. Internal axes use
fixed sides: X below and Y left. An X axis at the top edge has its ticks above;
a Y axis at the right edge has its ticks on the right. Readable range endpoints
take priority over regular ticks.
A near-zero endpoint label is omitted if it would collide with another label or need its
own scientific exponent; it is never moved away from its coordinate or shown
as a false zero. The complete signed range and all samples remain available.
Regular steps target seven intervals before rounding to readable values;
measured label bounds suppress collisions when longer numbers need more space.
Axes and numbers are black, with 20px tick labels. Nonzero tick labels use two
decimal places with half-up rounding. Regular steps that need at most two
decimal places use ordinary decimals; finer steps, including 0.025, use a single
shared power of ten beside that axis. Magnitudes of 10000 or greater also use
this scientific scaling. Each axis chooses its own exponent from its range;
ticks show plain decimal coefficients of that multiplier. An irregular endpoint's
extra decimals alone do not trigger scientific scaling. Multipliers use a centered
dot, `·10ⁿ`, and stay separate from titles. X factors stay on their tick side;
Y factors sit on the opposite side of the axis from their tick numbers.
The layout follows this table, where factor sides are relative to their own axis:

| Visible region | X ticks | Y ticks | X factor | Y factor |
| --- | --- | --- | --- | --- |
| I | Below | Left | Right end, below | Top end, right |
| II | Below | Right | Left end, below | Top end, left |
| III | Above | Right | Left end, above | Bottom end, left |
| IV | Above | Left | Right end, above | Bottom end, right |
| I + II | Below | Left | Right end, below | Top end, right |
| II + III | Below | Right | Left end, below | Top end, left |
| III + IV | Above | Left | Right end, above | Bottom end, right |
| IV + I | Below | Left | Right end, below | Top end, right |
| All four, including diagonal pairs and three quadrants | Below | Left | Right end, below | Top end, right |

The internal-axis positions do not switch with relative positive and negative
magnitudes. An axis within one CSS pixel of the top or right edge retains its
edge layout, so a subpixel signed reversal does not flip the labels; the complete
signed range remains unchanged. X factors align with their fixed end in a band
10 CSS pixels outside the X tick text. Y factors sit 8 pixels beyond their fixed
end and 8 pixels across the axis from their ticks. Place ticks and titles first,
then move a crowded factor outward just enough for an 8-pixel clearance without
switching its end or side. The measured canvas padding includes the factors
without moving titles, and PNG uses the same layout.
The two origin labels remain `0`.
This formatting does not round the data,
hover values or CSV exports.
Titles stay centered outside the plotting area, with a vertical Y title. Their
visible text edges stay 10 CSS pixels beyond their own axis's tick text or the
plot boundary, whichever lies farther out. Only neighbouring labels from the
other axis and nearby axis ends (including stroke width) are also considered,
so distant corner labels and scientific
multipliers cannot push titles away. This keeps the visible gap compact for
short numbers while accommodating longer numbers. Titles follow the tick sides
in the table above and stay centered outside the plotting area, including when
the axes cross inside the plot. Measured glyph bounds
include titles, multipliers and the extended axis ends in canvas padding and PNG
layout. Axis text is drawn before the curve and has no background masks. Curves retain original
sample order, including loops and reversals, selected variables, raw values and
all exports.

The webpage shows the complete paired curve, without initial sample count or
local zoom controls. Curves redraw immediately without animation and retain
the true origin and original sample values; no initial point is invented.
PNG exports the complete plot. CSV retains every sample of the selected
variables, including longer column tails. Raw-value panels retain their
existing behavior. The page does not automatically identify an elastic region,
yield point or Young's modulus.

Moving within 16 pixels of a detail curve highlights the nearest recorded
sample on that segment with a larger blue dot and white border. The tooltip
shows its zero-based sample index and exact X/Y numbers with variable names and
units. It also works between sparse samples and on loops without sorting the
curve or creating interpolated values. Moving away from the curve, into the
canvas margins, or outside the canvas clears the highlight and tooltip.

Plots and downloaded PNGs omit the figure title. Axis labels italicize only the
scalar symbols sigma and epsilon.
Subscripts, descriptions, and units stay upright, including in downloaded PNGs.
Axis labels and units use 21px text with 16px subscripts and scientific exponents.
At an exported image width of 85 mm, the smallest nominal font is just over
5 pt; placement at a smaller width reduces it further. Sigma and epsilon use
the same italic serif font, with their visible glyph heights matched. The
detail curve offers PNG as its only image format. It redraws the plot at
three pixels per CSS pixel with the same measured layout, equal white margins
and no hover marker or tooltip. The PNG records its 85 mm print width.
The interactive chart keeps its displayed dimensions. Stress units come from
the uploaded `units.Stress` value. For total and plastic strain, an explicit
`units.Strain` value of `1` is displayed as `(-)` on the axes. Missing units stay
unspecified; stored JSON and CSV exports retain their existing values and format.
Variable selectors, tooltips, and raw-value summaries use matching mathematical
italic glyphs for these two symbols; field keys and plotted values are unchanged.

Mechanical boundary conditions show the quantity name and explicitly supplied
unit in the table, whole cube captions and load hover. Force, displacement,
stress and strain retain distinct quantity labels. Scalar force/displacement uses
slim purple axis arrows; tensor actions appear directly on the large left cube,
with compact controls and a numeric matrix on the right. Missing units are labeled as not supplied.
The local legend uses `Local loads` and `Fixed constraint` without repeating
quantity names, units or an `x/y/z directions` label.

Whole cube stress and strain tensors retain the original translucent purple 3D
cube, glass edges and eight white corner spheres. The matrix stays to its right,
with `x/y/z` direction rows and `X/Y/Z` face columns.
Stress components use sigma and strain components use epsilon, with traditional
lowercase mathematical subscripts such as σ<sub>xy</sub> and ε<sub>xy</sub>.
The first subscript is the direction; the second is the face normal.
Original JSON keys such as `xx` and `xy` remain unchanged in storage and exports.
Face labels retain signs (`+X` and `-X`); direction signs use lowercase (`+x`
and `-x`). The bottom-right `x/y/z` guide keeps its existing orientation.
The scalar boundary table and hover labels also use lowercase directions.
No replacement cube or right-side examples are drawn. On opening a condition,
all supplied nonzero components are selected and the cube remains undeformed
until `Play action` is clicked.

Select all, Clear and individual component buttons support multiple selections.
The panel omits repeated Pull, Push and Shear group/action labels.
Supplied, equal reciprocal components share one upper triangle button; their
lower triangle cell is blank. Selecting or hovering that button links both
components and both pairs of opposing faces. The symmetry appears in the button
title. Missing, invalid or unequal counterparts keep their own cells, without
averaging or inventing entries. Faded cells are unselected. The row/column
labels distinguish directions from face pairs. Hover/focus link values to opposing
faces; shared faces retain all components and use purple for mixed actions.
Zero, missing and invalid components produce no highlighted faces.

The original cube locally tugs, squeezes or slides, holds briefly, rebounds and
returns exactly to its rest shape. Small gripping pads appear only while it is
displaced, including when paused; initial display, return and Reset hide them.
Original surface vertices, glass edges and white corner positions move together;
the cube is not uniformly scaled or replaced. No hands or tensor arrows are added.
The finite 2.4-second animation is illustrative: component signs and directions
determine the action, while its fixed amplitude and playback duration do not
represent numerical magnitude, material deformation or physical time. The
playback button's tooltip explains this behavior. The visible motion caption,
Calculated strain option, amplification controls and material estimation pipeline
have been removed at the user's request.

Play/Pause/Resume/Replay and Reset remain explicit, with no automatic playback.
Selections and records restore the original shape and cancel previous frames.
Inspection, camera interaction, hidden tabs, offscreen views and reduced-motion
preference changes pause the current action; manual playback remains available.
Scalar/local markers retain their reference coordinates, with a gray original
outline and a short reference legend in mixed views. The camera, bottom-right xyz,
original values, stored JSON and exports remain unchanged.

Each whole-cube tensor appears only in the upper tensor panel, never again in the
ordinary xyz table. The heading retains its quantity, supplied unit and loading
mode. Condition/record selectors appear only when multiple entries exist, retain
supplied order and exact optional step labels, and preserve selected keys across
records. Missing selected components produce a short status message. Steps are
labels rather than physical time; frequency/duration never create a load history.
The interactive tensor panel omits the supplementary Load details disclosure.
All supplied metadata remains in JSON downloads. Until initialization succeeds,
a native expandable fallback in the upper area retains all supplied load details,
including magnitude content outside the component cells, without JavaScript
or when the viewer cannot initialize.

Values and face hover use two decimals with half-up rounding; cell titles retain
full precision and selection state. Units are supplied metadata; strain 1 displays
as (-). A fixed envelope keeps the cube centered between selections. The positive
xyz guide follows camera rotation and Reset, with x down-left, y down-right and z
upward in the initial positive-corner view; it stays 124 × 102 CSS pixels on desktop.

Scalar point, edge and face force/displacement loads retain their axis display.
Scalar zero, missing and invalid magnitudes produce no load arrows; the supplied
constraint and value remain in the table. Mixed positive/negative scalar arrays
show both supplied signs without inventing an animation.
Edge and face loads use one arrow per supplied direction and sign. All arrow
shafts on an edge start at its midpoint; all arrow shafts on a face start at its
center. These shared origins have no dot or other center marker.
Scalar whole cube conditions use larger purple arrows and green T markers close
to the corresponding axis faces, leaving room for local outward arrows.
Each loaded direction and sign uses one large arrow;
each fixed direction uses one enlarged T. Local load arrows stay red and local
constraint markers stay blue; the scalar legend names the active quantity beside
the purple arrow and identifies the green T as `Whole cube fixed`. Each marker
group is centered on the normal through its corresponding
face center. Mixed-view vertex labels move locally in screen space when they
overlap these outer markers; the marker geometry stays centered. The shorter
outer offsets and reduced view padding make the cube larger on initial display
and Reset. Fixed-pixel vertex labels are excluded from the whole cube geometry fit.
Whole cube conditions
do not add eight corner labels; mixed views retain the labels needed by local point,
edge and face targets.
The outer markers rotate with the cube in the same perspective view, with no heading
or x/y/z text beside them. The table, hover and orientation guide retain the
directions. The side of each arrow group follows its load sign; fixed markers
use the positive axis side. These positions illustrate the whole cube axis
conditions; the uploaded XYZ data do not specify a loaded local face. Multiple scalar
whole cube conditions have a selector and remain separate; their original values
and all table rows are retained. A caption above the cube names the active scalar
quantity and its unit, including for a single condition. `xyz loads · sign shows
direction` distinguishes this representation from the tensor's opposing faces;
a negative force or displacement is not labeled as compression.
Whole cube conditions tint the existing cube surface translucent light purple,
for both scalar force/displacement and stress/strain tensors. The tint identifies
the whole affected region; its color does not encode magnitude or change with
component selection. Cube edges, arrows and mixed local markers remain visible.
The tinted surface does not intercept marker hover or add a center dot. Whole RVE
stress and strain tensors retain their separate component and face convention.
Edge loading uses a thick yellow edge and one arrow for each displayed
direction and sign. Their placement illustrates the loaded edge, not the load
magnitude or its spatial distribution.
Parallel and transverse edge arrows use the same shaft length, thickness and
arrowhead size for the same load sign pattern. Their shafts share the exact
midpoint, with the parallel arrowhead clear of the endpoint spheres.
Edges with a loaded or fixed direction use a yellow rod along the entire edge,
drawn behind the arrows and constraint markers. Their matching
default outline and halo segments are omitted to avoid overlapping pale-blue
cube outlines. Free edges retain the cube's default outline color.
Edge boundaries have no midpoint diamond or dot.
Each fixed edge direction uses one blue T marker. All fixed directions on an
edge share the midpoint, grouping up to three T markers together.
These markers illustrate the constraint on the entire edge,
without adding constrained points. Point and edge constraints
use one stem and one crossbar per blue T marker. The stem
retains its X, Y or Z direction while the crossbar turns with the camera to
remain perpendicular in the screen projection. An axis viewed directly along
its length is foreshortened. Face constraint markers retain their
existing style. The table and hover retain the complete x/y/z constraints.
Face boundaries use a translucent fill without extra thick perimeter rods or a
center dot. Each loaded direction and sign uses one arrow starting at the face
center, including both normal and tangential directions. The shared origin
illustrates the face condition without changing it into a point load or defining
a spatial distribution.
Ordinary xyz targets share one table, one header and one outer frame, with category
rows in the order Points, Edges, Faces, then Whole cube. Empty categories are omitted;
pure tensor data has no ordinary table. Tensor records are excluded without
changing the viewer data or source indexes.
Unspecified cube corners may appear as free Point rows; whole RVE tensor
conditions do not add these rows.
The Boundary Location column connects the two endpoint names of a cube edge
with a line and places the four corners of an external face around a small
frame. Connections follow the cube geometry even when vertex lists use a
different order. Unknown names or vertex sets that do not form a cube edge or
external face retain their text layout without connections; this does not add
upload validation or change the existing target classification. Whole cube
rows show `Entire cube` instead of listing eight corners. Long names can wrap.
Scalar load values appear below their field names. Conditions
within each group retain their supplied order; grouping does not change the
cube's condition indexes,
tensor load entries, stored JSON, or exports.
The native tensor fallback keeps each supplied record expandable in the upper
area; it is hidden when the interactive tensor panel initializes successfully.
The table labels the combined column `Loading Type / Mode`. x/y/z labels stay on
one line in evenly spaced columns. Load details expand independently below their
own labels, so multiple panels can stay open together. The row grows to fit the
panels without moving sibling labels or covering other rows; click a label again
to close its panel. Headings, vertex names, axis badges, load details and loading
labels are centered within their columns. Vertical separators align across all data rows; category headings span the table
inside the common border.
The table uses a pale blue header, fine continuous column separators and compact
group titles with point, edge, face or cube symbols. Axis states use equally
sized, softly colored badges; hover and keyboard focus highlight the active row.
Constraints retains the largest column for the three directions and their load
details; its labels stay at the top while panels expand below them.
Numeric load details,
including tensor components, display two decimal places with half-up rounding;
`step` retains its supplied value, including complete integers and fractional values.
Stored values, arrows, curves, and
JSON downloads use the original numbers.

Detail display tests use a synthetic example embedded in the test suite, so they
do not depend on a local uploaded JSON file or skip when that file is removed.
The boundary browser regression additionally exercises the five tracked boundary
examples and synthetic mixed, zero and multi-record cases in real Chromium at
1280, 1440 and 1920 pixels. Run `DEBUG=True python manage.py test apps.pages.test_bc_schema apps.pages.test_boundary_browser` with the configured
project interpreter; Chromium and Node with global WebSocket are required.
`BC_BROWSER_REPORT_DIR` optionally saves desktop screenshots outside the repository.

## My Data

My Data lists only your uploads, newest first. Use **Title or identifier**
to find all entered whole words across those two fields. Use the **Access**,
**Software**, **Phase**, and **Creator** dropdowns to narrow the list before
opening an object. Creator refers to the creator recorded in the JSON metadata,
not the platform uploader. Private includes your private objects shared with
other users.

Software, phase, and creator options come from your uploaded data. Text values
ignore case and surrounding whitespace; each selected value must match a complete
name. Lists contribute individual names, and named metadata objects contribute
their name rather than their parameter values. Every active filter must match
the same object.

Each option shows how many objects match it together with the other selected
filters. The result count shows matching objects out of all your uploads.
Changing a dropdown updates the list; **Clear** restores all uploads. Filters
remain in the URL for refresh and bookmarks. Without JavaScript, use **Find**
to apply the selections. A private upload with recipients also shows **Shared**.

**Share** lists incoming objects and outgoing **Sharing History** in pages of
50. History can include a past grant. The status beside each recipient shows
the current situation. Use **Manage** to open the object's sharing controls.
The notification bell shows five recent entries with unread items first.
In **Notifications**, select the unread count to see only unread items.
**Mark all read** applies to all currently visible grants across pages.

## Access Rules

- Owners can always view and delete their own data.
- Public data (`access_type: "all"`) can be found through Search by other signed-in users.
- Private data (`access_type: "c"`) is only visible to the owner unless shared.
- Shared private data is visible to explicitly listed users.
- In an object's **Sharing** panel, the owner can choose **Make private**
  and confirm to withdraw public access and clear old recipients. This
  preserves the object and its ID. The owner can then grant private access.
  Publishing an existing private record is unavailable.
- The server checks access on each request. Revocation cannot erase copies
  people already downloaded. Account email addresses are omitted from
  recipient lists. The platform preserves any names, email addresses, file
  paths and sharing declarations included in the uploaded JSON itself.
  Review [Data and privacy](templates/pages/data_privacy.html) before sharing.

Here, public access refers to platform users, not anonymous browsing. Access
settings do not grant a copyright license to reuse a dataset; check its rights
metadata separately.

## Required JSON Fields

The upload validator checks the 24 top-level fields below, plus nested and
conditional `required` rules from the bundled MiMeDat 1.2.0 snapshot and its
constitutive and microstructure references. The `jsonschema` library executes
a required field profile, including the container structures needed to reach
those fields. This is not full validation of every numeric, enum or optional
property constraint in the original schema. Extra fields remain allowed.

Before checking these requirements, the platform recognizes schema field names
independently of case and separator punctuation: `Date`, `DATE` and `date` match,
as do `input_path`, `Input Path` and `input-path`. Matching stays within each
field's parent; it does not search unrelated subtrees or guess synonyms such as
`Material` for `phase`. `processor_specification`, `CPU_specifications` and
`CPU_specification` also satisfy `processor_specifications`.

Descriptive fields additionally accept names containing all their words, in any
order, with extra words, simple trailing-s plurals and camel case. For example,
`processor_specification_of`, `Specifications of Processor` and
`processorSpecificationOf` satisfy the same requirement. Supported descriptions
are `title`, `creator`, `creator_affiliation`, `date`, `rights`, `rights_holder`,
`software`, `software_version`, `system`, `system_version`,
`processor_specifications`, `input_path`, `results_path`, `phase_name` and
`texture_type`, only where the schema defines them. Words must occur in one
field name at the correct parent. Exact schema names take precedence; more
specific names remain distinct, so `system_version` cannot supply `system`,
and `creator_affiliation` cannot supply `creator`. A name equally matching two
different requirements does not fill either automatically.

Multiple matching descriptions are accepted even when their values differ.
At least one nonempty match satisfies the requirement; all-empty matches still
produce an error. Lookup views combine the distinct supplied descriptions for
search and summaries. Detail rows, storage and JSON exports retain every
original field and value, including empty alternatives. Matching description
rows share the schema field's display position and keep their relative order.
Units, sharing permissions, identifiers, numeric and structural fields, load
components and curve arrays keep their existing exact-name and conflict rules.
Keyword matching never chooses a permission, unit or tensor value.

Text containing a finite number is accepted at known numeric fields, including
`magnitude`, tensor components and curve arrays. For example, `" 1.5\n"` is read
as `1.5`; words, unit annotations and nonfinite magnitudes remain invalid.
Known enumerated values also tolerate case and surrounding whitespace.
At known scalar or object fields, one or more single-item list wrappers are also
recognized: `magnitude: ["1.5"]` and `magnitude: [["1.5"]]` both mean `1.5`.
The same applies to individual entries where an array expects scalars or objects.
Genuine arrays, including a curve with only one point, retain their list shape;
multiple values are never reduced to the first item, and unknown metadata keeps
its structure. Required values are checked after removing wrappers, so `[""]`
does not satisfy a required scalar field. Wrapped supplied identifiers retain
their exact text and participate in all duplicate checks. When a blank identifier
is filled automatically, its existing single-item wrappers are retained.
Sharing accepts `"all"`, `["all"]`, `"c"`, `["c"]`, the usual permission objects,
and a single explicit flag such as `{"all": true}`, including single-item wrappers
around entries and their values. A username object without
`access_type` remains private. Permission tokens must match completely:
`"not all"`, comments mentioning `all`, and usernames containing `all` do not
make data public. Username lookup and existing sharing restrictions still apply.

This recognition is also used for search summaries, filters, detail plots and
curve exports. Original field spellings, values and array order remain in stored
JSON and JSON downloads. Metadata labels retain those spellings. A valid JSON
document is still required; this compatibility does not imply that its original
representation passes an external validator's full schema.
The implementation is in [metadata compatibility](apps/dyn_api/metadata_compat.py).

Required values cannot be null, blank strings (including whitespace), or empty
lists or objects. Zero and false are not empty. Conditional requirements activate
only when their controlling fields are supplied and the condition matches.
Optional empty fields are preserved and do not block uploads. This includes an
empty optional parent: its children are checked once it has content. A nonempty
list of objects does activate the required rules for every list entry.
For example, mechanical `applied_load` is optional, but each supplied load entry
requires a nonempty `magnitude`. A loaded thermal condition requires both
`loading_mode` and `applied_load`. A tensor magnitude requires its six declared
components. `total_strain: {}` is rejected, without inventing a requirement for
any particular strain curve that the schema's `required` list does not specify.

See [the required field validator](apps/dyn_api/required_schema.py) and
[pinned source URLs and checksums](apps/dyn_api/schemas/sources.json).
Validation runs offline against these trusted files, never against an uploaded
`$schema` URL or an external validation website. Updates require a reviewed
snapshot change. Uploads also undergo the existing resource, identifier, and
sharing checks; this change does not add group sharing or change access rules.

Required fields include:

```text
title, creator, creator_affiliation, date, shared_with, rights,
rights_holder, software, software_version, system, system_version,
processor_specifications, input_path, results_path, RVE_size, RVE_continuity,
discretization_type, discretization_unit_size, discretization_count,
mechanical_BC, phase, stress, total_strain, units
```

Use `phase`, not `material`. See the
[validation implementation](apps/dyn_api/helpers.py) for the current required
fields.

Use `phase_name` for each phase's name, following the current MiMeDat schema.
Charts, My Data, and assistant answers prefer it when legacy name fields are
also present, and Common Phase search recognizes it alongside existing search
values. Older `phase_identifier` values remain readable for compatibility;
uploaded field names, stored JSON, and downloads are not renamed.

### Data object identifiers

Each saved object has its own top-level `identifier`, alongside `title` and
`creator`. A missing, null, or blank identifier is generated automatically.
A supplied identifier is preserved and must be a JSON string without leading
or trailing whitespace; malformed values produce an error instead of being
silently replaced. Identifiers are compared exactly, including letter case.

Generation uses the exact calculation in
[Ronak Shoghi's MiMeDat template](https://github.com/Ronakshoghi/MiMeDat/blob/main/metadata_template.py),
checked on September 28, 2026. On a separate copy, apply the template's
`remove_empty_entries`, then visit the 24 `mandatory_fields` in their declared
order. For each non-null value, append `json.dumps(value, sort_keys=True)` using
Python's default serialization settings. Encode the combined text as UTF-8,
compute MD5, and take the first **8 lowercase hexadecimal characters (0–9, a–f)**.
There is no base36 conversion, collision extension, or choice based on database contents.

This calculation uses original field names and values, independently of the
upload validator's compatibility view. Numeric strings and singleton lists are
not normalized for hashing. Exact mandatory names are used; for example, the
current template lists `processor_specifications`, so `CPU_specifications` is
accepted by upload validation but does not enter the reference hash under that
alias. A file using alternative names for every mandatory field produces the
template's hash of empty input. JSON object key order and optional top-level fields
such as `description` and `keywords` do not affect the identifier.

The template's cleanup removes empty containers and null values. Its list filter
also removes falsy entries such as `0`, `false`, and empty strings. This behavior
is reproduced only for the hash input: stored curves, optional blanks and all
other uploaded metadata remain intact in storage and JSON exports.

Historical identifiers and their stored `identifier_fingerprint` values are
left untouched. New uploads do not create or consult these old SHA-256 content
fingerprints. Re-uploading old content without its assigned identifier therefore
uses the new calculation; retain the identifier when importing an existing record.
The separate `identifier_lookup` digest still supports duplicate checks for
alternative identifier field spellings without changing their text. Migration
`0014_jsondata_identifier_lookup` provides this internal index, with a JSON
lookup fallback for older canonical records.

All identifiers, supplied or generated, are checked against every stored record
(including private records), other objects in the same file, and all files in
the submission. Final duplicate and quota checks share a transaction lock across
uploads. Any repeated identifier, including an MD5 prefix collision between
different objects, is reported as a duplicate without changing the identifier.
Duplicates are not overwritten; errors identify the filename, object number,
and identifier, with instructions to remove the duplicate or supply another
identifier for a distinct object. Any duplicate rejects its entire file,
including duplicates found during the final transactional recheck. Previously
successful files stay saved, and later files continue to be checked.

Generated identifiers are part of the stored JSON, its quota size, and exported
JSON. Internal lookup values are not added to exported JSON. The original file
on the user's computer and previously stored records are not modified.

### Sharing metadata

The examples below show only the `shared_with` metadata. All other required
fields must be present. Choose one access mode per object. Mixing `c` with
`all`, supplying conflicting declarations or repeating JSON keys rejects the
whole file. When reusing an exported object, review its original `shared_with`
first. Changes made to current platform permissions do not rewrite that field.

For access by the owner only:

```json
{
  "shared_with": [
    {
      "access_type": "c"
    }
  ]
}
```

To share privately, use an existing platform username other than your own:

```json
{
  "shared_with": [
    {
      "access_type": "c",
      "username": "viewer"
    }
  ]
}
```

For public data, omit `username`:

```json
{
  "shared_with": [
    {
      "access_type": "all"
    }
  ]
}
```

## Local Setup

Python 3.12 is recommended to match the Render deployment. The application uses
Django 5.2; exact dependency versions are pinned in
[`requirements.txt`](requirements.txt).

Clone this repository and open its directory. Create a virtual environment and
install the dependencies:

### Linux or macOS

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Development Configuration

If `.env` does not already exist, create it from [`env.sample`](env.sample). Do not
overwrite an existing configuration. Set a random secret key for your local
installation in place of the placeholder:

```text
DEBUG=True
SECRET_KEY=<STRONG_KEY_HERE>
```

With `DEBUG=True`, the application uses the local `db.sqlite3` database. Cloud
database settings are not needed for ordinary local development. Do not use
`DEBUG=True` for a public deployment or commit `.env` to GitHub.

Prepare the assistant model, initialize the local database and start the server.
The model setup needs network access to Hugging Face but no account or API key;
repeating it reuses verified files:

```bash
.venv/bin/python manage.py prepare_assistant_model
.venv/bin/python manage.py migrate
.venv/bin/python manage.py backfill_collection_summaries --all
.venv/bin/python manage.py backfill_graph_facets --all
.venv/bin/python manage.py backfill_chart_summaries --all
.venv/bin/python manage.py runserver 127.0.0.1:8001
```

On Windows, use:

```powershell
.\.venv\Scripts\python.exe manage.py prepare_assistant_model
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py backfill_collection_summaries --all
.\.venv\Scripts\python.exe manage.py backfill_graph_facets --all
.\.venv\Scripts\python.exe manage.py backfill_chart_summaries --all
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8001
```

Open [http://127.0.0.1:8001/](http://127.0.0.1:8001/) and create an ordinary account
through the registration page. An administrator account is optional; create one
locally with:

```bash
.venv/bin/python manage.py createsuperuser
```

On Windows, replace `.venv/bin/python` with `.\.venv\Scripts\python.exe`.

ORCID is optional for local development. It requires a client ID, client secret,
and a registered redirect URI for the instance you are running. Do not reuse the
hosted callback URL for a local server.

With `DEBUG=True`, Django's default console backend prints local registration
codes and recovery links to your private terminal. Do not publish these values.
Tests use isolated memory or file inboxes. Production needs the sender and
email service settings in the
[operator runbook](docs/deployment/public-pilot.md#password-recovery-email).
Without usable production configuration, new registrations and recovery mail
are unavailable. Existing accounts can continue to sign in.

## Object storage

Use [the restore checks](docs/deployment/public-pilot.md#readiness-and-restore-checks)
to compare stored objects and permissions across a database backup. In an
operator shell, `python manage.py check_object_storage --limit 25` reads a small
sample without modifying the database. Review public visibility separately with
`python manage.py check_public_sharing`.

Uploads and downloads use JSON. The service builds an independent HDF5 image
for every new object in [object_hdf5.py](apps/pages/object_hdf5.py). Each image
contains a compressed manifest with the original keys, metadata and array paths.
Long homogeneous numeric lists use compressed, checksummed datasets with
64 bit floating point or signed integer samples. Mixed lists, larger integers,
numeric strings, booleans and other values remain in the manifest. JSON export
restores the original structure, units, sample order and precision of the parsed
object, including any identifier generated at upload.

The image resides in `JSONData.hdf5_payload` in the same database row as the
object's owner, access settings and quota size. SQLite uses a BLOB and PostgreSQL
uses bytea. Deleting or rolling back a record also removes its image. A database
backup includes all the images. No separate storage service or permanent upload
directory is required.

Use `JSONData.data` or `values_list("data", flat=True)` to read complete objects.
For encoded rows the SQL column `data` contains only recognized identifier and
title values. SQL key lookups are limited to those fields. Preserve the existing
metadata compatibility view for all other fields. Use the model or its queryset
with complete dictionaries for writes. Direct SQL writes can invalidate the
image, source digest, read limits and derived summaries.

A bounded listing section in the collection summary keeps common metadata
filters and short keyword searches from loading full scientific arrays.
Long text, complex fields and stale summaries fall back to the original data.
This projection contains no access decisions. Every request checks current
ownership, visibility and sharing separately.

Migration `0023_object_hdf5` keeps existing JSON readable. To convert old rows
after upgrading the web service and upload workers, follow the
[conversion and rollback procedure](docs/deployment/public-pilot.md#hdf5-storage).

## Hosted Deployment

The pilot runs on Render with an external Supabase PostgreSQL database. See
[`render.yaml`](render.yaml), [`build.sh`](build.sh), and the
[public pilot operator runbook](docs/deployment/public-pilot.md) for environment
variables, ORCID configuration, administrator setup, and deployment checks.

Production requires `DEBUG=False`, a non-default secret key, and all required
PostgreSQL connection settings. Keep database passwords and ORCID secrets in the
deployment environment, not in repository files.

The hosted service is configured to deploy commits pushed to `main`. Saving or
committing locally does not update the website. After a push, wait for Render to
finish deployment before checking the changes. The build installs dependencies,
clears the generated static output before collecting current files, and applies
database migrations; it does not import local
accounts or local data.
After migrations, the build prepares existing collection summaries and the
graph index. The first build may take longer. Subsequent builds skip prepared
records. Normal uploads populate both projections. If a direct update invalidates
a record during the build, rerun both preparation commands in Local Setup.
Clearing `staticfiles/` prevents cached output with a newer modification time
from making Django skip changed JavaScript or CSS. The source `static/` directory
and stored data are separate from this generated output.

The existing Gunicorn command automatically reads [`gunicorn.conf.py`](gunicorn.conf.py),
which runs an independent upload processor and uses four web threads so pages
and status requests remain available during transfers. No extra paid service is
created. Each service boot has its own upload queue identity; a new deployment
cannot claim the previous instance's temporary files. See the operator runbook
for local worker startup and temporary storage capacity settings.

Deployment does not require a public GitHub repository. Before making this
repository public, review files and commit history for secrets and personal data,
and read the license and third party notices below.

## Verification

Run the test suite against Django's separate test database:

```bash
.venv/bin/python manage.py test
```

Browser tests require Chromium and Node with global `WebSocket`. Set
`CHROMIUM_BIN` to the browser executable if needed. Chart.js, Three.js and
Open Sans are served locally. Optional `PLOT_SCREENSHOT_DIR` saves desktop
screenshots and downloaded curve PNGs. Set `PUBLICATION_ARTIFACT_DIR` to an
absolute local directory to keep the figure previews and actual downloaded
SVG, PNG and CSV files for both column widths. `RELATIONSHIP_ARTIFACT_DIR`
retains Graph downloads. Use an ignored path under `local-research/`.
See the [figure and workflow checks](docs/qa/2026-12-18-figures.md) for
the browser cases, sample values and local request timings.
Run the JavaScript suite as well.

```bash
node --test tests/js/*.test.cjs
```

Check migrations and Django configuration:

```bash
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py check
```

Use the Windows interpreter path shown above when running these commands in
PowerShell. Run these checks with local development settings, not production
database credentials. The [operator runbook](docs/deployment/public-pilot.md#smoke-test-sequence)
also describes manual registration, ORCID, upload, sharing, export, and persistence
checks for the deployed website. See the [release review](docs/qa/2026-12-17-release-readiness.md)
for test coverage, sample measurements and outstanding infrastructure checks.

## Development Priorities

1. Keep upload, validation, search, detail, access control, sharing, and export stable.
2. Add only light microstructure visualization first, using a shared example object.
3. Keep MimDat Studio as a workflow/local tool unless a small maintainable viewer is extracted.
4. Build on the object graph mapping and explicit collection predicates as the
   team agrees on additional ontology terms. Broader ontology integration, LLM
   assistant enhancements and agent features remain future work.

## Licenses

The original software code and original modifications developed for FAIR
Materials Data Platform are licensed under the **GNU Affero General Public
License, version 3 only (AGPL-3.0-only)**. See [`LICENSE`](LICENSE) for the complete
license text.

The AGPL covers software used over a network as well as distributed copies.
If you run a modified version of the covered software as a web service,
section 13 requires an offer of its corresponding source code to users
interacting with it. See [GNU's explanation](https://www.gnu.org/licenses/why-affero-gpl.html).

The platform builds on Django Datta Able by App Generator (formerly AppSeed),
with interface components by CodedThemes. Code and assets from other projects
retain their own licenses and copyright notices; the AGPL declaration above
does not relicense them or remove their conditions. In particular, the inherited
AppSeed notice contains conditions beyond the standard MIT text. See
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md) for the retained notices and
their scope before redistributing bundled components.

Uploaded datasets are separate from the platform's software: their `rights` and
`rights_holder` metadata describe the supplied rights information. Making a record
public in the application does not put it in the public domain or change its
license. The software's AGPL license does not license uploaded data. Upload only
data you have permission to store and share.

## About

FAIR Materials Data Platform supports the practical work of organizing materials
simulation results: keeping data with its metadata, finding accessible records,
and sharing selected results with other researchers. The current focus is a clear
and usable research workflow, not a claim of FAIR certification or scientific
validation.

The application uses Django, a Bootstrap interface and compressed HDF5 objects
with JSON import and export. Development is maintained in
[`JXRepo/database-manager-ui`](https://github.com/JXRepo/database-manager-ui).

## Disclaimer

This is experimental research software provided for testing and evaluation.
Availability, data preservation, scientific correctness, and fitness for a
particular purpose are not guaranteed. Keep independent copies of your files and
validate results before relying on them in research or other decisions.

Do not use the free pilot as the only copy of important data. Report problems to
the maintainer without including passwords, API keys, personal information, or
unpublished datasets in public reports or screenshots.
