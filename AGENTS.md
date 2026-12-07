# Repository instructions

This Django application uses Django templates and Bootstrap to upload, validate, search, share and export FAIR materials simulation data. Prioritize the core workflow, detail pages and access control. Broader ontology integration, LLM assistant and agent enhancements are future work.

## Start here

- Check `git status --short` and recent commits before editing. Read the relevant [README](README.md) sections and implementation. Do not assume prior chats, environments or credentials carry over.
- Follow the [local setup](README.md#local-setup). When the PyCharm environment tool is available, resolve this project's interpreter before running Python. Use `DEBUG=True` and local SQLite for development and tests.
- Store downloaded research references, figures and source notes under `local-research/`. Keep `/local-research/` in the local exclude file reported by `git rev-parse --git-path info/exclude`. Keep these materials, `.env`, credentials, local databases, private uploads and virtual environments out of commits and pushes.

## Shared rules

- Each uploaded file can contain multiple objects. Store each object as a separate `JSONData` record with `owner`, `data` (a JSONField), `access_type`, `shared_users`, `size_bytes` and `uploaded_at`. Preserve supplied JSON keys, values and array order in storage and JSON exports. Use the shared metadata compatibility view for validation, search, summaries and plots.
- Use the bundled MiMeDat schema profile and trusted local references. Validate the 24 required top-level fields plus applicable nested and conditional requirements. Allow extra fields. Preserve valid supplied identifiers and apply the MiMeDat template to missing, null or blank identifiers.
- Precheck the whole upload batch before saving. Each file commits atomically, including notifications. Recheck identifiers and quota under the transaction lock. Report real progress and continue checking other files after a file fails.
- Enforce access in Django views for every read, search, mutation and export. Owners can view and delete their objects. Other signed-in users may view public objects or objects explicitly shared with them. Only owners can delete. Live Data Objects shows public objects only. Collection membership never grants access.
- Preserve recorded units, sample order and precision. Distinguish supplied values from supported calculations. Do not infer scientific relationships, material properties or equivalence from labels.
- Keep the existing desktop UI compact and readable. Preserve the visual style unless a change is requested. Only address mobile layout or undertake a large redesign when explicitly requested.

## Feature requirements

Read the linked sections for each feature touched by the change, including its callers and exports.

| Area | Requirements |
| --- | --- |
| Upload | [Schema and record boundaries](docs/data-object-rules.md#schema-validation-and-record-boundaries) · [Identifiers](docs/data-object-rules.md#identifiers) · [Transactions, limits and feedback](docs/data-object-rules.md#upload-transactions-limits-and-feedback) |
| Search, My Data, sharing and downloads | [Search, filters and feed](docs/data-object-rules.md#search-my-data-and-the-activity-feed) · [Access and exports](docs/data-object-rules.md#access-and-exports) |
| Object details | [Metadata order](docs/data-object-rules.md#detail-metadata) · [Stress and strain curves](docs/data-object-rules.md#stress-and-strain-curves) · [Boundary loads and tensors](docs/data-object-rules.md#boundary-loads-and-tensor-visualization) |
| Graph | [Collections and selections](docs/workspace-rules.md#collections-and-temporary-selections) · [Manual relationships](docs/workspace-rules.md#manual-relationships) · [Single-object graphs](docs/workspace-rules.md#single-object-graphs) |
| Charts | [Scopes, aggregation, filters and verification](docs/workspace-rules.md#charts) |
| Study | [Comparison and candidates](docs/workspace-rules.md#study-workspace) · [Curves](docs/workspace-rules.md#study-curves) · [Parameter maps and detailed inspection](docs/workspace-rules.md#parameter-maps-and-detailed-inspection) · [Saved analyses and verification](docs/workspace-rules.md#saved-analyses-and-study-verification) |

## Editing, verification and delivery

- Make the smallest correct change. Preserve unrelated files and working behavior. Rename fields, models, routes, templates or CSS classes, or introduce dependencies, only when necessary.
- Write UI text, comments and docstrings in English. Keep user-facing messages clear. Omit the final period on a docstring's first line.
- Implement clear requests and necessary review fixes directly. Ask about material ambiguity or destructive actions. Report in concise Chinese with exact paths and concrete implementation details.
- Follow [verification](README.md#verification). Run the relevant Django tests for backend changes and `node --test tests/js/*.test.cjs` for search or login JavaScript changes. Browser tests need Chromium (`CHROMIUM_BIN` if needed) and Node with global `WebSocket`. A skipped browser test leaves that behavior unverified. Check desktop layout changes with long content and empty lists.
- After verification, inspect the diff, run `git add .`, check the staged files for secrets or unrelated changes, make a meaningful commit and `git push`. Never force-push or discard another computer's uncommitted work. Report Render deployment separately from a successful push.
