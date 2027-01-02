# `descriptor_union` — a re-render never silently loses the roster

> *Source: `agentteams/descriptor_union.py`*

One team can have two descriptors. The brief (`.agentteams/brief.json` or the root `brief.json`) carries the content:
authority sources, style rules, components and output paths. The stub (`.github/agents/_build-description.json`) often
carries the roster. When the description has no `selected_archetypes`, `analyze` re-runs keyword selection, and that
can drop agents. The fleet takes the brief whole whenever one exists, so a researchteam-derived repository lost agents
on every fleet re-render (IM item 12, G-17-1).

The fix runs where an `--update` or `--check` run loads the description. That covers the fleet and a hand-run
`--update --description brief.json`, writes no temp file, and keeps the real descriptor path in every record.

| Name | Purpose |
|---|---|
| `ROSTER_FIELDS` | The roster keys a stub or layer-1 descriptor can carry: `selected_archetypes`, `governance_agents`, `write_policy`, `retrieval_integration`, `privilege_profile`. Only `selected_archetypes` is applied. |
| `SECURITY_ROSTER_FIELDS` | The security-sensitive keys (`governance_agents`, `write_policy`, `retrieval_integration`, `privilege_profile`) that a secondary descriptor layer may never silently widen, drop, or override. |
| `FORCE_APPENDED` | Archetypes `analyze` adds from a capability (`retrieval-integrator`, `research-analyst`, `agentteams-updater`, `vuln-remediation`). Turning the capability off removes them, which is not a roster loss. |
| `stub_for(project, output, description)` | The project's stub. With `--project`, only that project's stub counts, so an example brief rendered into another project never brings its own stub's roster. Without it, the places `build_team._check_dual_descriptor` probes from `--output` (which is often the agents directory itself), then the one beside the description's project. A symlink or non-regular file never counts, and neither does the description itself. |
| `layer1_descriptor_files(project_root)` | Return sorted non-symlink `.rt-descriptor-*.json` files under `project_root` and `.agentteams/`. |
| `read_layer1_archetypes(project_root)` | Collects validated `selected_archetypes` and security-key warnings from non-symlink `.rt-descriptor-*.json` layer-1 union files under `project_root` and `.agentteams/`. |
| `layer1_matches_stub(project_root, stub_archetypes)` | True when `stub_archetypes` matches the validated `.rt-descriptor-*.json` layer-1 union under `project_root`. |
| `is_derived_projection(doc)` | True when `doc` carries valid unidirectional derived-projection provenance metadata (`_provenance` pointing at `brief.json` / `.agentteams/brief.json`). |
| `build_derived_stub_projection(brief, *, layer1_archetypes=None, source="brief.json")` | Builds a read-only derived `_build-description.json` projection stamped with `_provenance` metadata from `brief` plus optional layer-1 archetypes. |
| `apply_stub_roster(description, args)` | On `--update` and `--check` runs only (a fresh render keeps keyword selection), copies the stub's and `.rt-descriptor-*.json` layer-1 `selected_archetypes` into a description that has none, and prints where they came from. A roster with an item that is not a known archetype (a string with a `templates/domain/<slug>.template.md`) is not applied and counts as unusable. It reports the security-sensitive keys the stub or layer-1 file sets that the description lacks or differs on, never applying or overriding them. It records what it found on `args` for the guard. |
| `dropped_archetypes(manifest, stub_path)` | The stub's `selected_archetypes` that the manifest no longer selects, excluding `FORCE_APPENDED`. |
| `refuse_roster_shrink(args, manifest, project_root)` | Called by `--update` before anything is written. It refuses under `--yes` only when the roster cannot be known: the description has none and the stub exists but cannot be used (unparseable, or a roster with an unknown archetype). Without `--yes` it only warns, and `--allow-roster-shrink` accepts the run. A description that sets its own roster is authoritative, so archetypes it leaves out are reported, not refused, and a stale stub never fails a run. |

researchteam's `_update_cmd._resolve_descriptor` makes a similar union, but lets the stub's roster override a brief
roster that differs. Here the description wins on every key it sets.
