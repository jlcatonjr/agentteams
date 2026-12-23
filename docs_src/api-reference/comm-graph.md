# `agentteams.comm_graph`

Layer 1 Standard Communications Graph Template Engine (`agent-comm-graph/v1`) providing a zero-dependency, offline-safe interactive directed communication graph viewer (`python -m agentteams.comm_graph`) for `agentteams.coord_dashboard` and downstream project teams.

## Constants

- `SCHEMA_VERSION` — `"agent-comm-graph/v1"`.
- `DEFAULT_TEMPLATE_PATH` — bundled path to `agentteams/comm_graph/comm_graph_template.html` (also aliased as `DEFAULT_TEMPLATE`).

## Functions

### `validate_dataset(ds, *, max_edge_label=18)`

Validate structural integrity and Rule S-8 OPSEC invariants of an `agent-comm-graph/v1` dataset dictionary (`schema`, `id`, `title`, `lanes`, `nodes`, lane/node/edge referential integrity, optional `interpretation.chapters[*].nodeIds` and `interpretation.groups[*].nodeIds`, and absence of raw home-directory paths). Edge labels exceeding `max_edge_label` characters are truncated in place with `"…"`.

### `render_viewer_html(datasets, *, viewer_title="Agent Communications Explorer (agent-comm-graph/v1)", app_heading="Agent Communications Explorer", dataset_label="Session:", template_path=DEFAULT_TEMPLATE_PATH)`

Validate every dataset in `datasets` and render a standalone offline HTML viewer with embedded JSON datasets, Unified Context Strip (`max-height: 280px`), Orthogonal Focus Overlay (`aria-pressed`, Active Focus Pill, smooth scroll), hover tooltip, click-to-open full-message modal, 3-step `Esc` cascade (`postMessage({type: "comm-graph:escape"})`), and fail-closed OPSEC/offline checks (`0` raw home paths across rendered HTML and `0` external `http(s)://` URLs in the HTML template shell, while preserving plain-text URLs inside inert `#embedded-datasets` message prose).

### `main(argv=None)`

CLI entry point (`python -m agentteams.comm_graph --out viewer.html dataset1.json [...]`).
