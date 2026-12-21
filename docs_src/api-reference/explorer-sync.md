# `agentteams.explorer_sync`

> *Source: `agentteams/explorer_sync.py`*

Fail-closed Obsidian Signal explorer and API documentation synchronization checker implementing P1–P3 of the Automated Obsidian Explorer & API Documentation Sync Protocol.

## Command line

```bash
python -m agentteams.explorer_sync --check --project .
python -m agentteams.explorer_sync --full-docs-sync --project . --json
agentteams --check-docs-sync --project .
```

## Public API

### `ExplorerSyncReport`

Dataclass holding the validation verdict (`ok`, `declared_tabs`, `html_views`, `missing_tab_views`, `missing_integrated_targets`, `unregistered_modules`, `stale_module_refs`, `exposure_hits`, `errors`).

### `ExplorerSyncReport.as_dict()`

Return a JSON-serializable dictionary representation of the report.

### `check_explorer_feature_sync(project_root, *, manifest_rel="docs_src/explorer-features.json")`

Validate `docs_src/explorer-features.json` against the HTML explorer entry page (`data-view="..."` / `id="view-..."`), discovered public modules and subpackages, and public-site exposure patterns. Fails closed on unregistered modules, missing tab views, stale module references, or exposure hits.

### `check_docs_sync(project_root)`

Run `check_explorer_feature_sync(project_root)` together with `scripts/build_landing_index.py --check` / `scripts/build_api_site.py --check` and `scripts/check_api_doc_parity.py --check` when present.

### `scan_public_exposure(paths, project_root)`

Scan explorer assets for absolute local home paths or credential-shaped tokens.

### `format_explorer_report(report)`

Format a human-readable summary of `ExplorerSyncReport`.

### `main(argv=None)`

CLI entrypoint for `python -m agentteams.explorer_sync`.
