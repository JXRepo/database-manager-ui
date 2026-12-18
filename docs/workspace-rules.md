# Graph, Charts and study requirements

## Collections and temporary selections

- Graph starts with an accessible object search and links to Explore relationships for saved collections. Collections opens its own list and starts each collection at the parameter map. Search and My Data can open selections. Keep the detail Graph tab and standalone workspace on the same mapping and inspector
- Compare 2 to 4 creates a temporary selection with the first checked row in display order as its reference. Preserve the signed return path when adding to an existing selection
- ResearchCollection stores owner, title, description and member references without changing raw JSON or object permissions; an object may belong to multiple collections, and deleting a collection never deletes its objects
- Temporary selections retain at most 500 objects and eight session entries; saved collections hold at most 1,000 members; all selection mutations validate the entire request and reject invalid or unavailable objects without partial changes
- Temporary selection membership is authoritative in an owner/session-bound database bucket; serialize creation and append, retain explicit creation order across PostgreSQL JSONB, and never let later Django session saves overwrite it. Adopt legacy session entries once on an explicit mutation and retain expiry markers while the underlying session is live
- Temporary selection expiry is seven days after creation or change, capped by session expiry; reads do not renew it. Use the explicit cleanup command for expired/orphan buckets, without acquiring other bucket locks during ordinary selection creation
- Every collection read, graph, count and export starts from currently accessible members; only the owner can view or manage the collection, and collection membership never grants record access
- Offer explicit owner-only POST cleanup of unavailable member references without exposing hidden titles or counts; keep records and permissions unchanged and retain references until that action is requested
- Collection graphs distinguish declared top-level relation strings from software and phase name groups; recognize explicit DOI spelling variants, retain case-sensitive other references, and never infer shared scientific identity or dependency from matching labels
- Keep collection group and member views bounded to 25 entries with missing-metadata groups, exact accessible counts, preserved navigation and a compact supplied-metadata table; single-object graph links open the detail Graph tab
- Automatically expand collection overviews of at most eight accessible objects only within a 25-node budget; show each object once with every actual group edge, default to Members when references are absent, and preserve explicit grouping choices
- Keep Save or add selection collapsed unless the user chooses Save as collection or a form error needs attention. Select more data and Select from My Data append directly to the current collection or same temporary selection, deduplicating and rechecking access and limits without partial changes
- Carry a signed user-bound graph_context through selection filters, Clear, object Details/Graph, standalone graphs and copied links; restore group, group page, member page and current presentation, reject invalid continuation POSTs, and never expose another user's collection title
- Collection JSON export streams accessible original records; temporary selection export rejects stale selections instead of silently exporting a partial set; collection image exports explicitly cover the current page and view
- Collection graphs use internal scalar JSONData.collection_summary projections; refresh on data saves/bulk insertion, invalidate direct/bulk raw-data updates, and exclude stale projections from implicit deferred data saves. Apply current access rules before every summary read and keep original JSON/exports unchanged
- Prewarm legacy summaries during deployment in restartable batches. Web fallback checks at most 25 missing records and 16 MiB of uncompressed source JSON with a one-second boundary check, shows real preparation progress without a partial graph, stops automatic requests on failure, and requires operator preparation for unknown/oversized records
- Metadata-derived graph connections remain read only and use the shared metadata compatibility view; retain original JSON and exports and never infer scientific relationships

## Related data

- Graph search and matching default to All accessible data outside a workspace. Public only includes records visible to all users who sign in, My data includes all owned uploads and Shared with me includes only private records explicitly shared by others. Apply scopes on top of current access before matching, checking index coverage or paging. Reject invalid or repeated scopes
- Retain the source as the explicit reference when filtering matches. Warn when Public only shows matches beside a private source and provide a public source picker. Reset picks and focus on scope changes. In the object chooser, clear the open graph when its record falls outside the new scope
- Show current object access in the chooser, related data, detail graph, collection and selection graphs and their images. Keep access labels out of stored metadata, indexed evidence, object JSON and semantic exports
- Start from a recorded field on an accessible object. Resolve its current value on the server. Apply current access before matching, counting, paging, inspecting and creating a new selection. Default to the bound collection or temporary selection when present and allow an explicit switch to all accessible data
- Match only supported scalar evidence. Use the same entry for loading type and mode, the same model family for model names, a single software label for exact version matching and a single creator for a verified ORCID format. Restrict state ID matches to explicit undeformed grids and valid recorded IDs. Omit conflicting and incomplete evidence
- Show paths and values for both records, the matching rule and available summary differences. Dotted links have no direction. Never promote matches to scientific assertions, manual relationships or object graph exports
- Count each matching object once, show at most five neighbours and page the list by 25. Preserve picks across pages. Compare, View curves and Save as collection start a new temporary selection of two to four accessible objects with the source as reference
- Keep indexed fields separate from raw data. Refresh on save and bulk insertion, invalidate on direct data updates, and rebuild legacy projections with `backfill_graph_facets --all`. Never present a partial match count while an accessible record in scope awaits indexing

## Manual relationships

- Owners can choose a Dublin Core predicate or `prov:wasDerivedFrom` for a directed assertion and supply up to 1,000 characters of evidence in the Link tab or native form. Keep custom labels, existing links and legacy edits intact. Export evidence in private relationship JSON only. Typed JSON-LD uses the same object identifiers as each object graph and includes only explicit typed assertions

- Saved private collections support explicitly user-entered directed relationships between currently accessible members; keep these annotations in CollectionRelationship, distinguish them with Manual labels and dashed arrows, and never modify uploaded JSON
- Manual relationship saves and deletes require POST, CSRF, collection ownership, current access and membership for both old and new endpoints, a collection transaction lock, and matching revisions for existing links; stale writes return 409 without overwriting
- Sharing changes lock the affected object and deletion locks the affected collection or ordered data objects before collecting cascades; recheck accessible membership with a fresh query after waiting for object locks
- Trim relationship names, require 1–120 characters on one line, reject self-links and exact duplicate directed links, and cap each collection at 1,000 relationships; remove incident links atomically when removing members and cascade object/collection deletion
- Filter both endpoints before relationship reads, counts and exports; access revocation hides entire annotations without revealing hidden IDs or counts, and temporary selections must be saved before editing
- Keep manual relationship lists at 12 entries per page and graph overlays at 100 visible connections with distinct paths and explicit scope counts; selecting a relationship shows only that manual connection and both accessible endpoints across member pages, preserves focus through signed return navigation, and resolves dense pointer selection to the nearest curve
- Support drag, click/keyboard and native forms for manual links; failed or unconfirmed saves retain input without automatic retries, and exports distinguish original object JSON from the versioned manual-relationship document

## Single-object graphs

- Use the graph vocabulary to map each object's recorded workflow metadata to node types, directed predicates and attributes. Identify project terms and adopted standard terms. Keep record-local identities even when two labels match. Each supplied or calculated result series is one node with ordered samples as attributes. The page shows a bounded preview and the permission-checked **Object graph (JSON-LD)** download includes complete samples.
- Map supplied geometry-generation metadata under `origin` separately from simulation software. Represent supplied `microstructure` snapshots in array order with their own field paths. Keep full grain and voxel arrays available in the original JSON and restrict state relationships to explicitly recorded evidence.
- Map declared references as individual entries. Fold repeated branches for the overview, reveal deep links and node search hits, and keep every entry in image and semantic downloads. Selecting an edge explains the connection and links calculated equivalents to all six inputs. Link series to the matching detail plot variable. Keep previews of unmapped result fields bounded and preserve the original keys without guessing scientific meanings

- Graph selection and direct URLs enforce the same owner, public and explicit share permissions as details; reject malformed or repeated object selections without falling back to another record
- Keep the standalone object chooser at graph/?choose=1 as one searchable list with direct record links and 25 objects per page; avoid duplicate selection cards or an oversized welcome panel, search title and identifier with the shared whole word matcher, and retain the current graph while browsing choices
- Relationship model nodes belong to their supplied phase entry; keep equal phase names separate and never use phase_id as a name
- Relationship output nodes reuse the detail plot's available series, show complete sample counts and supplied units, and distinguish calculated equivalents without copying curve arrays into the graph
- Graph keeps a large canvas open with node details on the right; bound scrolling, retain full names in the inspector, and support keyboard, ordinary GET selection and native links without JavaScript
- Graph supports fit, zoom, background dragging, connection focus, node word/type search and incoming/outgoing navigation; keep stable field/entry node anchors, history navigation and copied links within the selected accessible object
- Full view retains the graph, inspector and manual editor together. Preserve draft edits and selection when returning. Previous and next search matches must reveal the corresponding node
- Graph labels incoming relationships at their card connection headers; Compact shows names and relations, Detailed adds up to three supplied field previews with explicit model units prioritized, and both views retain full inspector values without adding placeholders
- Graph view switches update immediately and preserve the current node; carry view and node state through interactive chooser navigation, history and copied URLs, keep native GET view links working, and export the chosen complete layout with portable field previews
- Graph model parameters retain explicitly supplied model units without inferring mappings; summarize large containers, preserve complete detail/JSON access, and keep separate loading conditions with their recorded type, mode, targets and counts without inventing steps or physical interpretation
- Single-object Graph SVG/PNG downloads include the complete graph regardless of the current viewport or focus; collection downloads include the current graph page and view; use portable SVG text and bound PNG to 8,192 pixels per side and 16 million pixels total

## Print figures

* Use the current authorized data in the browser. Do not fetch other records, persist edits, upload figures or include source URLs in the SVG. Keep private scope warnings and first check which titles and values the figure contains
* Keep SVG text editable. Use 85 and 180 mm presets, or wider pages for large graphs. Preserve readable text, printed sample order, explicit units and source distinctions. Use line patterns as well as color, support grayscale and retain a factual caption with the data scope
* In graph print previews use editable short names by default for objects, collections, creators, references, jobs and geometry origins. Omit their previews and all node and edge tooltips in this mode. Preserve the visible scientific nodes and check for other private metadata. Keep the direct graph downloads unchanged
* PNG files record physical size at 600 dpi where the pixel budget permits. For graphs, fall back to 450 or 300 dpi before offering only SVG. Clear the last file and label edits after closing
* Use summary CSV only where the plotted table is available. Preserve numeric text, label mappings, interval inclusion and exact map coordinates. Guard spreadsheet text fields against formulas. Original data exports remain separate
* Test the actual downloaded SVG and PNG, sizes, density metadata, labels, clipping, grayscale, caption and validation. Test actual CSV values against the plotted summary

## Charts

- Charts defaults to Public database (all access_type="all" objects); My data includes only the current user's public uploads unless Include private data is selected, which adds their own private uploads; received private shares are excluded from these two scopes
- Validate a single include_private=0/1 value, reset pagination on scope changes, and preserve valid private inclusion in the object list; valid old all/shared scope links redirect to Public database
- Use the shared metadata compatibility view, keep raw JSON out of retained statistical summaries, and never change stored data or exports while computing statistics
- Count each object once per case-insensitive category label; multiple phases, models, descriptions or loading conditions may contribute to multiple labels
- Charts groups explicit Abaqus and Abaqus CAE naming variants, ignoring case and separators, as Abaqus; deduplicate aliases within each object and apply the same grouping to saved software filters, without changing stored JSON, exports or object-list descriptions
- Loading heatmap pairs require nonempty text loading_type and loading_mode in the same mechanical_BC entry; deduplicate each pair per object, exclude incomplete or ambiguous pairs from cells and axes, and retain existing object-level loading bookmarks
- Chart marks, category labels and the coverage legend show visible immediate tooltips with JavaScript and native descriptions without JavaScript; keyboard focus shows the same information, and leaving, scrolling or Escape clears the tooltip; clicking must not navigate, add filters or reload the page
- Charts has no chart selection strip; old overview condition and preference URLs clear those values and pagination while preserving scope and private-inclusion arguments, including repeated or invalid ones
- Keep Find data objects separate from chart marks. Link counts to distinct objects in the current scope. Narrow these results may add only conditions that reduce the list, retaining all prior filters
- Apply live access rules before grouping statistical summaries. Weight each group by its object count. Keep unprepared rows visible through the same metadata rules, and read labels only for the current list page
- Existing bookmarked conditions remain supported only on the separate show=objects list and refine the same object with AND, including repeated labels and numeric intervals; returning to Charts restores the scoped overview
- Numeric chart boundaries and drillthrough must share exact Decimal comparisons, retain original extrema and never lose observations after Fahrenheit conversion
- Convert temperatures only from explicit supported units to Kelvin; exclude missing, invalid, unknown-unit and below-zero temperatures instead of using zero
- Grain counts are phase observations, with distinct-object counts for navigation; recognize grain_count and the explicit grain_number alias within orientation, unwrap scalar wrappers and exclude conflicting alternative values
- Availability includes all supported mechanical components and supplied equivalent arrays; calculated equivalents require an absent equivalent field and all six components, following detail-page behavior
- Charts is a dataset coverage and discovery page: show separate materials/microstructure and simulation setup category charts, condition distributions and output availability; View data opens the accessible objects and their detail pages
- Keep individual stress–strain plots and curve downloads on the detail page; do not duplicate a single object's response or infer scientific comparability from aggregate metadata
- Count matching stress–strain availability only when the same component is available in both groups, including supplied or eligible calculated equivalents; keep the legacy result=paired filter's both-groups meaning
- Report per component matches and their subset with different lengths. Distinguish supplied equivalent pairs from those needing a calculation. Give each unmatched object one main reason. Separate data notes can overlap
- Use a disjoint, exhaustive matching/without_matching stress–strain coverage pie chart; overlapping phase, software, model and output counts use bars or tables with percentages of selected objects available in hover details, never misleading pie proportions
- Charts omits per-card Data table sections; preserve exact counts, hover details, and expandable charts for remaining categories and loading combinations
- Show complete phase, constitutive model, texture and software names with wrapping and enough space, including expanded categories; use bounded scrolling for unusually long labels
- Charts phase categories and saved phase filters ignore only the trailing `(synthetic reference)` marker, ignoring case, and count each object once per resulting name; preserve other parenthetical qualifiers and keep original names in object lists, detail pages, stored JSON and exports
- Keep specific constitutive model names and the Elastic / Plastic color legend; omit repeated family suffixes from visible labels while retaining families in hover details
- Group constitutive model bars with Elastic first and Plastic second, ordering each family by object count; show up to three per family initially and retain the remaining names in More categories
- Exclude the explicit `No plasticity in this elastic reference` marker from model chart rows and model coverage counts, ignoring case and surrounding whitespace; retain original metadata, exports and saved filter matching, and do not hide actual models reported by the same object
- Omit repeated With data/Total card counts and explanatory footers; card-heading hover and keyboard focus retain coverage, inclusion rules and phase-observation denominators, with native titles without JavaScript
- Phase marks show counts with percentages in hover details; loading Mode belongs below the columns, and exact cell counts replace the separate gradient scale
- Use equal-width numeric histogram intervals with empty bins and an inclusive final maximum; constant temperatures use one frequency column and constant grain counts use one point; distinguish observations from distinct objects
- When the interquartile range occupies less than 5% of the axis, keep the full whiskers and add a labeled linear enlargement of that range if it has positive width. Compute the median position before converting to display coordinates
- Export each populated card from its existing scoped summary. Explicitly identify truncated and additional pages. Exclude individual identifiers, titles, arrays and record links
- Frequent settings count distinct objects, including for repeated phases. Show at most three repeated values by descending object count then ascending numeric value. Keep original numeric text precise when constructing filters
- Render aggregate charts as server-side SVG that remains visible without JavaScript; retain units, distinguishable ticks and exact numerical intervals in hover details, with each category's coverage and observation denominator available from its heading
- Do not infer physical comparability, combine mixed-unit mechanical extrema, or describe metadata and array availability as a validation pass
- Preserve active filters and permissions in the object list and pagination; invalid filters show errors and no records, never a broader selection
- Keep classification counts and distribution units visible, with denominators in hover details; preserve empty states, long labels, expandable categories, keyboard operation and ordinary GET navigation without JavaScript
- Verify desktop layout and drillthrough with `DEBUG=True ... manage.py test apps.charts`; the browser test needs Chromium and Node with global WebSocket and must not be skipped

## Study workspace

- Collections and temporary selections support Parameter map, Explore and Compare with up to four ordered accessible member IDs; the first is the explicit reference, and saved collection entry links open Parameter map
- Preserve comparison pins across member searches/pages, source-detail return links, manual relationship saves/deletes and temporary collection saves; validate signed navigation before mutations
- Reject invalid, repeated, inaccessible or nonmember comparison IDs as a whole selection; never silently drop an object or reveal inaccessible titles
- Compare recorded settings only, retaining phase/loading order, numeric precision and explicit units; do not infer physical comparability, align phases by name or infer causal relationships
- Distinguish matching, differing and incomplete rows; missing, ambiguous or truncated values must never produce a complete equality fingerprint, and Differences & gaps retains incomplete rows
- Use version 3 collection summaries with a bounded comparison projection (eight entries per field, 240 characters per displayed value and 32 KiB total) and a separate scalar parameter-map projection; keep raw arrays out of retained summaries
- Ordinary graphs may read legacy summaries; comparison preparation upgrades selected records only within existing request budgets, while deployment backfill upgrades outdated versions in bounded batches
- Show schema locators as Recognized fields, with links to complete source metadata/curves; comparison CSV is a bounded snapshot with formula protection, separate from unchanged original JSON exports
- Find comparison candidates only among currently accessible collection or temporary-selection members, using the first pin as reference; require at least one complete matching field and one distinct differing field, show supplied-value evidence, and separate incomplete results from matches and contradictions
- Candidate matching uses complete existing field fingerprints without similarity scores, unit conversions or scientific inference; keep matching results at 25 per page and incomplete previews at ten, with complete accessible counts
- Share one summary-preparation budget across graph, comparison and candidate search; prepare the complete candidate scope before returning results, never expose partial candidate counts, and preserve valid pins plus correctable criteria on form errors

## Study curves

- Load study curves only on explicit opening for two to four fully authorized members. Check uncompressed source JSON bytes before reading raw arrays, cap each request at 16 MiB and 100,000 paired samples, and reject over-budget selections without partial curves
- Study curves preserve complete paired sample order, original indices, explicit units and unequal-tail counts; supplied equivalents remain authoritative, eligible calculated equivalents are labeled, and missing or conflicting sources remain explicit
- Separate curve panels use their own labeled scales; optional overlay requires the same selected quantity/component and recognized equal units on both axes, uses shared scales, and never converts units, aligns samples, fits material properties or infers causality
- Link curve focus to the record pin and settings column, preserve native selectors/source links and signed candidate/curve state, and keep uploaded JSON, object permissions and original exports unchanged
- Use all paired samples in print, retaining record order and distinguishing calculated results and unequal tails. Identify exactly coincident curves, use distinct line styles in overlays and avoid embedding private source titles in the figure

## Parameter maps and detailed inspection

- Parameter maps use explicit global temperature and discretization count, exact Decimal coordinates and separate supplied temperature units; never parse display labels, convert units, infer physical equivalence or flatten multi-phase grain counts
- Keep maps at eight values per axis, with native cell/whole-row member filtering, exact accessible counts, explicit excluded states and empty-window guidance; retain pins across cells/pages and signed map controls across source navigation and mutations
- Map figures use only the displayed axis pages. Preserve the selected temperature unit, categorical spacing, zero cells, excluded counts, row and column labels and exact coordinate text in the summary CSV. Keep each printed coordinate together. Rotate crowded column labels or use a keyed label when necessary
- Prepare all accessible map summaries using the shared request budget before showing counts; warm maps read scalar caches only, and incomplete/error maps hide the member browser instead of presenting an empty selection
- Detailed parameter inspection requires explicit inspect=1 in Compare, complete current access/membership, collection and ordered object locks, and a 16-MiB actual JSON byte precheck; temporary inspection rechecks its entire session-bound membership
- Compare supplied model parameters and units, loading fields/steps and top-level units by recorded phase/condition/array position, preserving exact scalar types, numeric text, arbitrary field names and source paths; never align phases by names or guess parameter/unit associations
- Bound deep inspection to 300 rows, 6,000 visited nodes, depth 30, 32 entries per array and 512 display characters; expose all limits, keep missing/ambiguous/truncated content incomplete, and retain complete source links
- Detailed inspection supports native and immediate enhanced All / Differences / Incomplete filters and field-path search; keep overall counts and limits, exact stable field focus, visible group headers and fixed field/reference columns across desktop scrolling

## Saved analyses and study verification

- SavedStudyAnalysis stores a private collection's ordered two-to-four-record view state, title, notes, source digests and revision; it never stores raw JSON or grants access, and temporary selections must first be saved as a collection
- Bound each collection to 100 analyses with 12 per list page, titles to 120 characters on one line, notes to 5,000 characters and validated scalar state to 16 KiB; retain map, candidate, detailed-filter, graph-page and curve open/presentation state
- Analysis create/update/delete use POST, CSRF, signed collection scope, collection locks and current member access after ordered object locks; updates/deletes require matching revisions, with 409 retaining submitted text and valid selection
- Check the 16 MiB uncompressed JSON limit before comparing source digests. Encoded objects record the source length and digest at write time. Measure legacy JSON in the database. Opening rechecks the complete saved selection and reports accessible source changes without replacing the baseline or revealing inaccessible record IDs/titles
- Keep save controls compact and collapsed; preserve entered text after invalid or unconfirmed saves, never retry mutations automatically, protect actual unsaved name/notes on navigation, and keep deletion independent of source records
- Enhanced view state refreshes signed navigation through the owner/session-bound read endpoint; preserve current state in forms and lazily created source links, reject invalid/repeated controls, bound tokens consistently for Unicode searches, and never let stale asynchronous responses replace newer state
- Keep quick comparison labels explicit about model names and loading type/mode; deep difference previews show actual typed values and recorded source positions, without causal claims
- Verify the study workspace and existing collection/manual relationship flows in real Chromium at desktop widths, including native forms, long content, empty collections and four-record tables
