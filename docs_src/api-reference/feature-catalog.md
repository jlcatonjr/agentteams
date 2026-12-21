# `agentteams.feature_catalog`

> *Source: `agentteams/feature_catalog.py`*

Machine-readable catalog of AgentTeams brief features, groups, defaults, recommendations, and `operator_only` trust-root boundaries powering `--list-features` and `--onboard`.

## Command line

```bash
agentteams --list-features
agentteams --list-features --json
agentteams --list-features-group coordination --json
```

## Public API

### `FeatureEntry`

Frozen dataclass describing one brief schema feature (`key`, `group`, `title`, `summary`, `type`, `choices`, `default`, `recommended`, `impact`, `operator_only`, `quick_setup_default`).

### `FEATURE_GROUPS`

Ordered tuple of `(group_id, title, summary)` defining the 6 guided onboarding feature groups.

### `FEATURE_CATALOG`

Tuple of `FeatureEntry` records covering every top-level and coordination-receiver property in `project-description.schema.json`.

### `entries_by_key()`

Return a `dict[str, FeatureEntry]` mapping each catalog key to its `FeatureEntry`.

### `operator_only_keys()`

Return a `frozenset[str]` of feature keys marked `operator_only=True` (never written by agents inside automated sessions).

### `list_features_payload(*, group=None)`

Return a JSON-serializable dictionary of feature groups and entries, optionally filtered to a single `group`.

### `format_features_table(*, group=None)`

Format the catalog (or one `group`) as a readable terminal table.

### `run_list_features_cli(args)`

CLI entrypoint handling `--list-features` and `--list-features-group`.
