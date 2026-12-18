# Data object requirements

## Schema validation and record boundaries

- Validate the 24 required top-level fields and applicable nested and conditional required rules from the bundled MiMeDat schema profile; do not claim full JSON Schema compliance or enforce unrelated optional constraints
- Extra fields are allowed
- Recognize schema field names within their own parent ignoring case and separator punctuation; accept finite numeric strings at known numeric paths and explicit all/c sharing shorthand
- Accept CPU_specifications, CPU_specification and processor_specification as explicit aliases for processor_specifications, preserving uploaded names
- Descriptive fields may match all their words within one key at the same schema parent, ignoring word order, case, separators, simple trailing-s plurals and camel case; exact schema names and more specific known fields take precedence, and a key equally matching different requirements stays unrecognized
- Limit keyword matching and multiple-description aggregation to title, creator, creator_affiliation, date, rights, rights_holder, software, software_version, system, system_version, processor_specifications, input_path, results_path, phase_name and texture_type where defined by the schema
- Accept multiple matching descriptions with different values when at least one has content; reject all-empty matches, preserve every original key and value in detail rows and JSON export, and combine descriptions only in internal search and summary views
- Units, permissions, identifiers, numeric values, structural fields, load components and curves retain existing name and conflict checks; descriptive matching must not determine their meaning or select a value
- Unwrap singleton lists only at known scalar or object locations, including individual array entries; preserve genuine arrays and unknown metadata, never choose among multiple values, and check required emptiness after unwrapping
- Wrapped identifiers and explicit sharing tokens use the same duplicate and access checks as bare values; retain existing wrappers when filling a blank identifier automatically
- Preserve original JSON keys and values in storage and JSON export; use the shared metadata compatibility view for validation, search, summaries and plots
- Store each new object as one lossless HDF5 image in its own database row, with only the identifier and title lookup in the SQL JSON column. Read full objects through `JSONData.data`. Keep legacy JSON readable until converted. Discard the uploaded file after processing and keep quota accounting based on compact JSON
- Do not infer synonyms, move nested values to other parents, search arbitrary text for permission tokens, or silently choose between conflicting functional aliases
- Maintain the internal identifier lookup digest for alternative field spellings; preserve identifier text and the final duplicate and quota checks
- Missing required fields must produce clear user-facing error messages
- Empty required fields must produce clear user-facing error messages
- Required fields include active conditional requirements; null, blank text, empty lists and empty objects are empty, but zero and false are not; optional blanks are preserved
- Resolve schema references only through the bundled trusted snapshots; never fetch a user's uploaded $schema URL
- Recognize records in lists, identifier dictionaries and nested collections using the same field name matching; stop at record boundaries and retain incomplete members for errors instead of dropping them or changing stored field names
- Current required top-level fields include `phase`, not `material`, unless code is explicitly changed
- Use the current MiMeDat `phase_name` for phase names in labels, summaries, and search; retain legacy name fallbacks without renaming uploaded JSON or treating phase_id as a name

## Identifiers

- `identifier` is not a required upload field: missing, null, or blank values use Ronak's MiMeDat template exactly: clean a copy with remove_empty_entries, concatenate json.dumps(value, sort_keys=True) for non-null mandatory values in the template's fixed order, then take hashlib.md5(...).hexdigest()[:8]
- Hash original field names and values without the metadata compatibility view; keep the template's exact field lookup and list cleanup semantics, including filtering falsy list entries, confined to the hash input; never remove values from stored or exported JSON
- Preserve valid supplied text identifiers; reject malformed values and surrounding whitespace with actionable errors
- Check generated and supplied identifiers against all stored records and the whole upload batch; retain the transactional recheck and never overwrite duplicates
- Do not convert generated IDs to base36, extend collisions, or reuse historical content fingerprints; collisions reject the file through the ordinary duplicate checks
- Recheck all identifiers and quota under the final upload transaction lock, including the generated identifier's JSON byte size; top-level optional metadata is excluded from hashing and existing identifiers are never recalculated automatically
- Keep the historical identifier_fingerprint column and values untouched for compatibility with existing databases; new uploads leave it blank and do not consult it

## Upload transactions, limits and feedback

- Group upload feedback by JSON file, then data object in original order, then issue category; list each affected field separately and give guidance specific to that category
- Lead errors across objects with a compact summary of identical fixes and their affected count or exact positions; keep missing and empty values distinct, use short actions such as Add and Fill in, and retain all object details in original order behind expandable sections
- Open a single failed object's corrections immediately, collapse repeated technical messages behind Show reason, omit a source location that repeats the identifier, and show the final upload summary only once
- Identify an object by its title and valid supplied identifier when available, with its file position as a reference or fallback; escape all uploaded text in feedback
- Treat each uploaded JSON file as one save unit: any validation, identifier, or sharing error rejects the entire file, with no partial objects or notifications saved
- Check every file and every readable data object, collecting independent errors instead of stopping at the first issue; reject invalid files and continue processing the others
- Show real Checking n / total and provisional Saving n / total counts in both background and NDJSON uploads; retain Checked n / total on final file rows, show Uploaded only after the entire file commits, and keep ordinary form submissions working
- Stream counts from the actual validation and save operations, never replay or delay them; close processing iterators on disconnect so an interrupted file and its notifications roll back while earlier file commits remain
- Use no spinner for object checking or saving counts; keep errors immediately below the form, with expandable details for multiple failed objects
- Keep the upload picker compact and allow it to grow with selected files; show checking counts beside each file only, retain progress on other pages and operational warnings, and omit the repeated failure sentence before corrections
- Keep one multipart submission and all batch prechecks, stream real file results in order after each atomic save, and retain ordinary form submission as a fallback; never simulate progress or retry automatically after a connection failure
- Prevent duplicate submissions without disabling the file input; retain confirmed results after an interrupted response and mark unfinished files as unconfirmed
- Check request file count, total bytes, and total object count before any saves; treat file size and content errors as local to that file, and retain a separate atomic identifier and quota recheck for each file
- Allow up to 20 files and 1,000 objects per submission. Default to 100 MiB per file and 250 MiB combined on every host. Count compact JSON against 10 GiB per user. Keep depth 100 and 30 submissions per hourly window. Read configured byte limits and site budgets from [deployment settings](deployment/public-pilot.md#upload-capacity)
- Alert operators at 70% of either database or logical site capacity. At 90% pause uploads by accounts created since the current restriction began. At 95% pause uploads for all accounts. Preserve the cutoff until both budgets are below 90%. Keep registration, existing upload results and authorized reads available
- Check storage before staging and again under the upload lock. Reject a file that would consume the final 5% reserve. Recheck measured usage before committing objects and sharing notifications. Pause uploads if a configured budget cannot be measured
- Reject repeated JSON keys, invalid text, conflicting public and private sharing and invalid recipient names. Check named recipients again by account ID, current username and active state while saving. A renamed or deactivated account requires a fresh upload
- Allow an additional 1 MiB for multipart overhead when checking the declared request length before Django parses uploads. Apply file and aggregate byte limits to the actual files as well
- Release parsed JSON after each file's batch precheck and process one file at a time; application allowances do not guarantee the current hosting plan's capacity
- Before submission, show each file, total bytes and per object visibility guidance. Adding and dropping extend the selection, replacing starts a new selection, and removing one entry preserves the others. Never silently retry a submission
- Keep the required field guide aligned with the validator. The static example has two synthetic private objects with no recipients or identifiers. Give each download fresh practice identifiers and disable caching. Reusing the same downloaded file must trigger the usual duplicate check. The public figure preview loads only the static example on demand and keeps the synthetic label on the figure

## Access and exports

- The owner can always view their own data
- Public data can be viewed by other signed-in platform users; it is not anonymous access
- Shared data can be viewed only by explicitly shared users
- Only the owner can delete a data object or make a public object private. Require explicit confirmation for the latter and clear outstanding grants
- Use the live permissions for notifications, searches, detail pages and exports. Removing access hides prior sharing notifications from recipients. A collection, notification or old link cannot restore access
- Page incoming shares, outgoing events and notifications in groups of 50. Show current grant status separately from historical events. Limit the header to five entries plus the full unread count. Use label projections and omit account passwords and email addresses
- Preserve the original `shared_with` metadata in JSON exports even if permissions have changed. Remind the owner to review it before distributing or uploading a copy. Do not expose recipient account email addresses in sharing controls
- Search results and detail-page access rules must stay consistent
- Never rely only on template-level hiding for security
- Always enforce permissions in Django views
- Curve CSV exports use the plot's available series, preserve precision and full array lengths, and mark calculated equivalents; shorter columns end with blank cells
- A single selected object downloads as CSV; multiple objects download as one CSV per object in a ZIP, with the entire selection checked for access and exportable curves
- Live Data Objects is a separate public activity feed: show only `access_type="all"`, never owned or shared private data
- Do not apply the public feed restriction to ordinary search, My Data, or detail pages

## Search, My Data and the activity feed

- Search and My Data show 100 results per page by default. Keep filters during navigation, bound the page size to 1,000 and check selections on the server
- Search pages are for searching and browsing
- My Data pages are for managing the user's own uploaded data
- My Data uses Access, Software, Phase, and Creator dropdowns sourced only from the current user's uploads; Creator refers to JSON metadata, not the uploader
- My Data also uses the shared whole word matcher across title and identifier. The text restriction applies to all dropdown counts. Keep both names visible when they differ and retain a direct Details link
- My Data combines selected filters on the same object, matches complete names ignoring case and surrounding whitespace, and counts each object once per option under the other selected filters
- Keep My Data filters and Clear available for empty results, preserve selected values in GET URLs, and limit bulk selection to the displayed records
- Detail pages may include management actions for the owner
- Search result pages should not include delete actions unless explicitly requested
- Keep Live Data Objects compact, with natural row heights and a bounded scrolling list; do not stretch rows to fill the screen
- Live Data Objects omits per-row Public badges and shows the total of all public objects, even when only the latest 20 are displayed
- Search results show Public or Private without expanding the row, show the matching total, and place public objects before private ones; retain newest-first ordering within each group
- Keep search practical and understandable
- Basic search and Common filters require all entered whole words, in any order, ignoring case, using the same matcher as new text Data field filters; do not return substrings or records matching only some query words
- Keep the two advanced groups distinct: Common filters for general metadata and Data field filters for preset simulation parameters
- Common filters starts with Identifier, Access, and Owner (uploaded by), followed by Creator, Software, Phase, and Title; keep the `owner` query parameter for Owner and do not add fields without a request
- Top and advanced-panel Search buttons submit the same combined GET form; both Clear links reset all conditions while preserving the panel's expanded or collapsed state, and a keyword is optional
- Data field filters uses 12 preset simulation fields grouped by microstructure, discretization and boundaries, material models, and loading and temperature; do not populate it from arbitrary uploaded JSON keys or duplicate common metadata
- Presets recursively search dicts and arrays using the same case and separator punctuation matching as uploads; `grain_number` is an explicit count alias, not permission to guess arbitrary synonyms
- Keep loading type and mode within `mechanical_BC`, excluding `thermal_BC`; counts and text must match values of the appropriate type, not arbitrary parameter containers
- Test every offered field against the synthetic `apps/pages/fixtures/search_fields.json` and local `example_json_files` when available; allow extra nesting without changing explicit bookmarked path semantics
- RVE continuity uses the Is comparison with actual JSON booleans; do not treat zero, one, or strings as booleans
- Global temperature queries use kelvin and convert explicit K, Celsius, or Fahrenheit units from the nearest enclosing units metadata; missing or unknown units and temperatures below absolute zero do not match
- Keep retired elastic and plastic parameter selectors usable only in active saved searches, with their original exact paths and Contains words behavior
- Keep old Ronak tokens working in bookmarked URLs with their original named key semantics, but do not offer them as new presets
- Match choices follow the field type and must also be validated on the server
- New text preset conditions use all entered whole words, ignoring order and case, with Match hidden; retain active saved Contains words and Equals text comparisons and all legacy selector semantics
- Keep Grain number as the displayed label for the grain_count preset and use Greater than or equal to / Less than or equal to for inclusive numeric comparisons
- All active conditions must match the same accessible record; invalid conditions show errors and must not broaden the search
- Preserve existing bookmarked JSON paths with their exact-path semantics
- Keep search-page access and detail-page access aligned

## Detail metadata

- Detail metadata orders all supplied schema fields by properties declaration order at every level, including fields from the referenced constitutive and microstructure schemas, without prioritizing required fields
- Place supplied top-level $schema, $id, version, type, and description before identifier in that order; show uploaded values, do not add missing header fields, and show description only once
- Omit top-level mechanical_BC, stress, total_strain, and plastic_strain from the metadata list while retaining their visualizations and complete export; same-named nested fields remain visible
- Keep fields not defined at that schema path at the end of their own parent, in relative stored order, without an Additional metadata group; freeform objects retain stored order
- Collapse actual nested objects and object lists, even with one child; never merge flat fields by shared prefixes such as creator_affiliation, creator_institute, and creator_group
- Preserve field names, values, array item order, and complete JSON downloads; only display supplied fields, without adding missing-field placeholders or deriving upload requirements from the display order

## Stress and strain curves

- Use current MiMeDat equivalent_stress, equivalent_strain, and equivalent_plastic_strain fields for plots; supplied arrays take precedence and only absent fields may use the existing calculated equivalents
- Detail plot ranges cover the paired sample extrema and the true origin independently, without symmetric expansion; use a positive range for all-zero coordinates and preserve tiny signed values and original sample order, including loops and reversals
- Detail plots use exactly two Cartesian axes through zero without arrowheads and a separate 0 label for each axis; leave 16 CSS pixels of axis line beyond nonzero range endpoints whose labels are readable and clear of both zero labels, while zero and unreadable endpoints near zero get no extension; keep data bounds unchanged, show adjacent quadrant pairs as their half plane and diagonal pairs or three/four quadrants as all four; preserve tiny signed reversals, place ticks beside the actual axes, and omit rectangular frames, endpoint circles and interior grid lines
- Detail plot axes and numbers are black with 20px ticks, 21px axis titles and units, and 16px subscripts and exponents; prioritize readable range endpoints, avoid overlapping labels, and use the same italic serif font for sigma and epsilon; retain PNG-only image export, redrawn at three pixels per CSS pixel with equal margins and without hover artifacts
- Detail plot steps target seven intervals before rounding to readable values; retain both zero labels and prioritize readable endpoints over regular ticks, omitting near-zero endpoint labels that collide or need a second exponent; never move labels away from their coordinates or change data bounds to make labels fit, and use the same tick density for PNG exports
- Format visible nonzero detail-plot ticks with two decimal places and half-up rounding; use ordinary decimals when regular steps need at most two decimal places, otherwise show one shared power of ten per axis selected from that axis's range; retain scientific scaling for magnitudes of 10000 or greater, true zero as 0, and full data, hover and CSV precision; never nest scientific tick coefficients beneath a shared multiplier or show a false zero, and do not trigger scientific scaling solely from an irregular endpoint's extra decimals
- Keep shared multipliers separate from titles and use a centered dot, `·10ⁿ`; X factors stay on the tick side while Y factors sit across the axis from their tick numbers. Single quadrant ends are I: X right/Y top, II: X left/Y top, III: X left/Y bottom, IV: X right/Y bottom. Internal X axes use ticks below and a right-end factor below; internal Y axes use ticks left and a top-end factor right, regardless of relative signed magnitudes. Preserve top/right edge layouts for axes within one CSS pixel of those edges without changing tiny signed data or ranges. Align X factors with their fixed end in a band 10 CSS pixels outside X tick text; place Y factors 8 pixels beyond their fixed end and 8 pixels on the opposite side from their ticks. Move crowded factors outward only enough for 8-pixel clearance without switching ends or sides, including them in canvas padding without moving titles; use the same rules in PNG
- Put nonzero tick text 8 pixels from the axis and center titles 10 pixels outside their own axis's tick text or the plot boundary, whichever is farther out; also account for neighbouring labels from the other axis and nearby axis ends including half the stroke width, using 6 pixels of overlap clearance along the title's length, and never let multipliers or distant corner labels push titles away. Titles share their tick labels' side: X above only at the top edge and otherwise below; Y right only at the right edge and otherwise left. Internal axes therefore have fixed bottom/left titles. Keep titles outside the plot, Y vertical, sigma/epsilon glyph heights matched, measured text and axis ends included in canvas padding and PNG layout, and curves above axis text
- Detail curve hover detects proximity to the full plotted segments, highlights a real recorded sample with a larger dot, shows its zero-based index and precise X/Y values with units, and clears away from the curve or canvas; never invent interpolated sample values or sort cyclic curves for hit testing
- Detail curve canvases are centered at 720 × 480 CSS pixels on desktop; cap their width at the available panel space, keep status text outside the canvas parent, and let Chart.js resize to the displayed dimensions
- Detail plots show the complete paired curve only, without initial sample count or local zoom controls; retain original values and zero-based indices, include the true origin without inventing a point, and render curve updates without animation
- PNG exports the complete plot; CSV retains complete selected series, including longer column tails, and raw panels keep their existing behavior
- Encode equal X and Y pixel densities in the detail PNG for an 85 mm print width. Changing print metadata must not change source arrays or the rendered shape
- Do not automatically identify an elastic region, fit or display Young's modulus, infer a yield point, or construct elastic strain by subtracting total and plastic arrays without a separately justified request

## Boundary loads and tensor visualization

- Display whole cube stress or strain tensor loads with all their steps and components; never interpret a tensor as an X, Y, or Z scalar load or guess a directional arrow
- Print all nine positions of a chosen tensor record with explicit unit and step when supplied. Separate missing, invalid, zero and small signed values. Matrix exports are independent of playback and highlighted components
- Keep the XYZ export in supplied condition order, showing up to six rows per page. Draw only actual cube targets. Unsupported vertex sets retain their text and values without a guessed location in print or in the viewer
- Whole RVE tensor schematics retain direction/face-normal semantics, highlighted opposing faces and linked numeric matrices; preserve distinct xy/yx values and never infer missing components
- Use traditional lowercase mathematical tensor subscripts with sigma for stress and epsilon for strain; the first subscript is direction and the second is face normal; apply the notation to matrix cells, tooltips and native fallback, retain lowercase x/y/z directions and signed face labels such as +X/-X in explanations, and preserve original JSON keys and internal component names
- Replace tensor arrows with one highlighted surface per affected opposite face, grouping all supplied nonzero components on that face; use neutral purple for mixed actions and show every associated component, unit and signed direction on face hover
- Preserve the original translucent purple cube, glass edges and white corner spheres; animate their own vertices and positions, never replace the model with a separate example
- Use one compact tensor panel above one ordinary XYZ table; never repeat tensor records in the ordinary table, and omit that table for pure tensor data
- Ordinary XYZ point/edge/face/whole-cube rows share one header and frame, with category headings inside it and empty categories omitted
- Keep tensor quantity/unit/mode, optional condition/record selectors, Select all, Clear and component selection; move precision and selection guidance to titles, and omit repeated action words and the supplementary Load details disclosure from the interactive tensor panel
- Native tensor details remain in the upper area until the interactive panel initializes, including without JavaScript; retain magnitude content that the nine matrix cells cannot represent
- Animate small opposing gripping pads that locally tug, squeeze or slide the original surface, hold briefly and rebound exactly; hide pads at rest, on return and on Reset, and avoid uniform scaling, hands or tensor arrows
- Action motion is illustrative and follows only supplied selected nonzero signs/directions with fixed visible amplitude; omit the visible motion caption and never imply physical magnitude, material response or time
- Do not expose Calculated strain, display amplification or material estimation in this section; these were removed at the user's request
- Initially select all supplied nonzero components while retaining the original shape; support component multiselect with Select all and Clear, without Pull/Push/Shear group buttons or repeated cell action labels
- Supplied equal reciprocal entries share one upper triangle control and linked hover/focus across both face pairs; retain both internal component keys; missing, invalid or unequal counterparts remain independently visible without averaging or inference
- Play/Pause/Resume/Replay are explicit and finite (2.4 seconds); initial load and selection/record changes retain or restore the original shape without autoplay, and Reset restores shape and camera
- Keep playback separate from physical time and supplied steps; inspection, camera interaction, hidden tabs, offscreen views and reduced-motion changes pause at the current shape, while manual replay remains available
- Scalar/local markers remain on reference coordinates with an original gray outline and explanation in mixed views; preserve bottom-right xyz, camera, units, data and exports
- Keep tensor component cells in the matrix on the right, leave a lower triangle cell blank only when its supplied value equals the upper counterpart, label faded cells as unselected, link hover/focus to faces, preserve missing selections across records and omit highlights for zero/missing/invalid components
- Edge and face scalar loads use one arrow per supplied loaded direction/sign, sharing the exact edge midpoint or face center without a center marker
- Scalar load signs indicate direction only, never compression from a negative force/displacement; retain original tensor signs even when rounded to zero
- Label boundary quantities with supplied units in tables, captions and hover; repeated region markers never multiply a load
- Tensor load navigation follows the supplied entry order and exact step values; do not invent intermediate steps, combine separate tensor conditions, or simulate time histories from frequency/duration metadata
- Show one Load record selector only for multiple tensor records; preserve optional fractional or integer step labels without treating them as time, and never treat separate scalar X/Y/Z entries as a timeline
- Show boundary load numbers with two decimal places and half-up rounding, retaining full integer step values and original stored/exported numbers; label the combined column Loading Type / Mode
- Keep x/y/z boundary labels on one line in evenly spaced columns; allow independent load panels to stay open together below their own labels, growing the row without shifting sibling labels or overlapping other rows
