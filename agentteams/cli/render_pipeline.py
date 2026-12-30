"""
render_pipeline.py — template rendering + content-merge helpers.

Extracted verbatim from build_team.py (CH-07 modular structure). build_team
re-exports these names so main and tests resolve them unchanged. TEMPLATES_DIR
is recomputed from the package location (identical to build_team's
_SCRIPT_DIR/agentteams/templates) to avoid importing build_team back (no cycle).
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from agentteams import emit, render, vscode_tasks
from agentteams._archetype_placeholders import ARCHETYPE_PLACEHOLDERS, named_archetype_keys
from agentteams.placeholder_scan import MANUAL_TOKEN_RE, complete_setup_required
from agentteams.frameworks._agents_md_slim import slim_rendered_agents_md
from agentteams.frameworks.agents_md import AgentsMdAdapter
from agentteams.frameworks.base import FrameworkAdapter
from agentteams.frameworks.claude import ClaudeAdapter
from agentteams.frameworks.copilot_cli import CopilotCLIAdapter
from agentteams.frameworks.copilot_vscode import CopilotVSCodeAdapter
from agentteams.frameworks.goose import LEGACY_TOOL_RECIPES_KEY, GooseAdapter

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

def _apply_placeholder_policy(
    manifest: dict,
    *,
    strict_manual_placeholders: bool,
    description: dict | None = None,
) -> None:
    """Apply dual-mode policy for optional governance placeholders.

    In strict mode, unresolved {MANUAL:*} tokens are preserved as-is.
    In usability mode, selected optional placeholders are replaced with
    explicit defaults and removed from SETUP-REQUIRED tracking, except when the brief names the archetype
    that needs the value in ``selected_archetypes``: then the token stays, stays in SETUP-REQUIRED, and a
    warning names it in every mode (#392 item 1). A keyword-selected archetype keeps the default and gets a
    one-line warning.
    """
    desc = description if description is not None else (manifest.get("description", {}) or {})
    auto = manifest.get("auto_resolved_placeholders", {})
    unresolved = {key for key in ARCHETYPE_PLACEHOLDERS if str(auto.get(key, "")).strip() == f"{{MANUAL:{key}}}"}
    kept = named_archetype_keys(desc) & unresolved
    selected = set(manifest.get("selected_archetypes", []) or [])
    for key in sorted(unresolved):
        slug, field = ARCHETYPE_PLACEHOLDERS[key]
        if key in kept:
            print(f"warning: {slug} is named in selected_archetypes but the brief sets no {field}; "
                  f"{{MANUAL:{key}}} stays in its files and SETUP-REQUIRED.md", file=sys.stderr)
        elif slug in selected:
            advice = ("" if strict_manual_placeholders
                      else f", or name {slug} in selected_archetypes to keep the placeholder")
            print(f"warning: {slug} selected without a {field} (set {field}{advice})", file=sys.stderr)
    if strict_manual_placeholders:
        return

    defaults = {"REFERENCE_DB_PATH": "N/A - no citation database configured for this project",
                "STYLE_REFERENCE_PATH": "N/A - no formal style guide defined for this project"}
    for key in unresolved - kept:
        auto[key] = defaults[key]

    manual_items = manifest.get("manual_required_placeholders", [])
    if manual_items:
        dropped = set(ARCHETYPE_PLACEHOLDERS) - kept
        manifest["manual_required_placeholders"] = [
            item for item in manual_items if item.get("placeholder") not in dropped
        ]


def _resolve_strict_manual_mode(*, strict_arg: bool | None, self_update: bool) -> bool:
    """Resolve strict/manual policy from CLI args.

    Explicit CLI flags win. Otherwise strict mode defaults to True in
    self-maintenance mode and False for normal generation.
    """
    if strict_arg is not None:
        return bool(strict_arg)
    return bool(self_update)
#: Sentinel root used only to read an adapter's agents-dir shape out of its own contract.
_SHAPE_PROBE_ROOT = Path("/__agentteams_shape_probe__")


def _agents_dir_depth(adapter: FrameworkAdapter) -> tuple[str, ...]:
    """Return an adapter's agents dir as path segments below the project root.

    Read from the adapter's own :meth:`get_agents_dir`, so the depth that
    ``vscode_tasks_rel_path`` encodes as ``../../`` is *derived* rather than assumed
    a second time at the call site.

    Args:
        adapter: The framework adapter being rendered for.

    Returns:
        The segments between project root and agents dir, e.g. ``('.github', 'agents')``.
    """
    return adapter.get_agents_dir(_SHAPE_PROBE_ROOT).relative_to(_SHAPE_PROBE_ROOT).parts


def _emit_vscode_tasks(
    manifest: dict[str, Any],
    adapter: FrameworkAdapter,
    output_dir: Path | None,
) -> tuple[str, str] | None:
    """Return (rel_path, content) for .vscode/tasks.json, or None if disabled.

    Sentinel-merges with any existing file so user-authored tasks are preserved.
    Raises ValueError (surfaced to stderr) if the existing JSON is malformed.

    ``vscode_tasks_rel_path`` returns a fixed ``../../.vscode/tasks.json`` because every
    adapter that overrides it puts its agents dir exactly two segments below the project
    root. That holds for a real project and fails whenever ``--output`` points somewhere
    else: pointed at ``examples/<name>/expected``, which is one segment below its own
    conceptual root, ``../../`` climbs a level too far and writes ``examples/.vscode/tasks.json``
    — outside the intended tree, as a sibling of every example project. Observed during a
    golden-snapshot regeneration; it went unnoticed because the snapshot comparison only
    reads ``*.md``/``*.svg`` inside ``expected/``.

    The guard below derives the expected depth from the adapter's own ``get_agents_dir``
    contract and refuses to write when ``output_dir`` is not shaped like that adapter's
    agents dir. Refusing is the right outcome rather than guessing a corrected offset: an
    arbitrary ``--output`` has no discoverable "conceptual project root", so any inferred
    target would be a guess written outside the tree the operator named.
    """
    rel_path = adapter.vscode_tasks_rel_path()
    if rel_path is None:
        return None
    if manifest.get("no_vscode_tasks"):
        return None

    if output_dir is not None:
        expected = _agents_dir_depth(adapter)
        actual = output_dir.resolve().parts[-len(expected):] if expected else ()
        if actual != expected:
            print(
                f"  !  Skipping .vscode/tasks.json: --output is not shaped like this "
                f"framework's agents dir ({'/'.join(expected)}), so the relative path "
                f"{rel_path} would write outside the output tree.",
                file=sys.stderr,
            )
            return None
        # resolved = <project_root>/.vscode/tasks.json — parent.parent is the project root.
        resolved = (output_dir / rel_path).resolve()
        project_root = resolved.parent.parent
        existing_path: Path | None = resolved
    else:
        project_root = None
        existing_path = None

    commands = vscode_tasks.discover_project_commands(project_root) if project_root is not None else []
    content = vscode_tasks.render_tasks_json(commands)

    if existing_path is not None:
        try:
            content = vscode_tasks.sentinel_merge(existing_path, content)
        except ValueError as exc:
            print(f"  !  {exc}", file=sys.stderr)
            return None

    return (rel_path, content)


def _build_final_rendered(
    manifest: dict[str, Any],
    adapter: CopilotVSCodeAdapter | CopilotCLIAdapter | ClaudeAdapter | GooseAdapter | AgentsMdAdapter,
    project_name: str,
    *,
    output_dir: Path | None = None,
    filled_from: Path | None = None,
) -> list[tuple[str, str]]:
    """Render templates and apply framework post-processing.

    Returns a list of (relative_path, content) pairs including
    runtime-handoffs (when the adapter uses manifest delivery) and the
    pipeline graph. This is the shared rendering step used by the generate
    path, ``--update``, and ``--check``; ``--check`` uses the result for
    content comparison only and does not write to disk.

    *filled_from* is the output dir whose operator-filled ``{MANUAL:}`` values the run carries forward (``--update``,
    and ``--check``'s promotion pass that mirrors it); those tokens stay off ``SETUP-REQUIRED.md``. Generate with
    ``--merge`` or ``--overwrite`` writes the raw render, so it passes None and every token is listed.
    """
    from agentteams import graph as _graph
    from agentteams import mcp_need as _mcp_need
    from agentteams import wasm_enforcement as _wasm_enforcement
    from agentteams import wasm_policy as _wasm_policy
    from agentteams import write_policy as _write_policy

    _wasm_enforcement.begin(manifest)  # WASM plan P13: this render's native-exec action record starts empty
    _wasm_policy.begin(manifest)  # WASM plan P14: this render's run_wasm text record starts empty
    _wasm_policy.populate_placeholders(manifest)  # the two WASM rows; "" while WASM is off (byte-identical)
    from agentteams import branch_model as _branch_model

    _branch_model.populate_placeholders(manifest)  # integration-model rows; "" for a trunk team (byte-identical)
    rendered = render.render_all(manifest, templates_dir=TEMPLATES_DIR)
    final: list[tuple[str, str]] = []
    runtime_handoff_agents: list[dict[str, object]] = []
    for rel_path, content in rendered:
        file_type = _guess_file_type(rel_path)
        if file_type == "agent":
            slug = Path(rel_path).stem.replace(".agent", "")
            # write_policy "orchestrator-only": narrow tools and add the proposal sections before any adapter
            # reads `tools:` (identity without the switch, so default teams stay byte-identical).
            content = _write_policy.apply(content, slug, manifest)
            pre_wasm = content  # the tools before P13's narrowing (P14 reads both sides)
            # WASM plan P13: remove native exec where run_wasm replaces it (identity while WASM is off).
            content = _wasm_enforcement.apply_canonical(content, slug, manifest, adapter.framework_id)
            # WASM plan P14: the run_wasm / native-exec section, read from the tools before and after the narrowing.
            content = _wasm_policy.apply(content, slug, manifest, adapter.framework_id, before=pre_wasm)
            if adapter.handoff_delivery_mode() == "manifest":
                from agentteams.frameworks.copilot_vscode import _filter_handoffs_to_team

                handoffs = _filter_handoffs_to_team(adapter.extract_handoffs(content), manifest)
                if handoffs:
                    runtime_handoff_agents.append({"agent": slug, "handoffs": handoffs})
            content = adapter.render_agent_file(content, slug, manifest)
        elif file_type == "instructions":
            # Under the switch the top-level session is the orchestrator: give it the dispatch contract (F1).
            content = _wasm_policy.apply_instructions(_write_policy.apply_instructions(content, manifest), manifest,
                                                      adapter.framework_id)
            content = adapter.render_instructions_file(content, manifest)
        elif file_type == "skill":
            # Directory-per-skill (`<slug>/SKILL.md`): the slug is the DIRECTORY
            # name — that is also the invocable command name. Taking the file stem
            # here would yield the literal "SKILL" and emit `name: SKILL` into every
            # skill's front matter. Legacy flat `<slug>.md` still resolves by stem.
            skill_path = Path(rel_path)
            slug = skill_path.parent.name if skill_path.stem == "SKILL" else skill_path.stem
            content = adapter.render_skill_file(content, slug, manifest)
        elif file_type == "builder":
            # Default hook is identity (copilot/claude keep the markdown builder);
            # adapters with non-markdown agents (Goose) wrap it as a runnable recipe.
            builder_slug = Path(rel_path).stem.replace(".agent", "")
            content = _wasm_policy.apply(_write_policy.apply(content, builder_slug, manifest), builder_slug, manifest,
                                         adapter.framework_id, builder=True)
            content = adapter.render_builder_file(content, manifest)
        if rel_path.endswith(_mcp_need.SKILL_REFERENCE_PATH) and _write_policy.enabled(manifest):
            content = _mcp_need.apply_skill_override(content)  # only the orchestrator opens gap plans
        final_path = adapter.finalize_output_path(rel_path, file_type)
        final.append((final_path, content))

    if _write_policy.enabled(manifest):
        final.append(("references/write-policy.reference.md", _write_policy.reference_doc()))
        final.append((_mcp_need.REFERENCE_PATH, _mcp_need.reference_doc()))
    elif _write_policy.is_secure_auto(manifest):
        final.append(("references/write-policy.reference.md", _write_policy.reference_doc("secure-auto")))
    if _wasm_policy.enabled(manifest, adapter.framework_id):
        _wasm_policy.verify_claims(manifest, adapter.framework_id)  # text never states an unwired run_wasm
        final.append((_wasm_policy.REFERENCE_PATH, _wasm_policy.reference_doc(manifest, adapter.framework_id)))

    # Framework-specific sidecar files not derived from a template
    # (e.g. Goose's .goosehints integrator). Default is none.
    for extra_path, extra_content in adapter.extra_output_files(manifest):
        final.append((extra_path, extra_content))

    from agentteams.onboard import onboard_skill_rel_path, render_onboard_skill
    onboard_rel = onboard_skill_rel_path(adapter.framework_id, output_dir=output_dir)
    if onboard_rel and not any(p == onboard_rel for p, _ in final):
        final.append((onboard_rel, render_onboard_skill()))

    # Centralized .vscode/tasks.json generation for frameworks that opt in.
    tasks_result = _emit_vscode_tasks(manifest, adapter, output_dir)
    if tasks_result is not None:
        final.append(tasks_result)

    if runtime_handoff_agents:
        final.append((
            "references/runtime-handoffs.json",
            json.dumps({
                "schema_version": "1.0",
                "framework": adapter.framework_id,
                "project_name": project_name,
                "agents": runtime_handoff_agents,
            }, indent=2) + "\n",
        ))

    # Build the topology graph from the UNION of the agent files already on disk and
    # the freshly rendered team. Hand-authored specialists that the (often thin) build
    # description does not enumerate live on disk but are absent from ``final``; without
    # this union the graph under-draws the real team (e.g. 18 of 37 agents). This is the
    # same disk roster the commit-triggered refresh (agentteams.git_hooks) builds from —
    # the two are documented to produce an identical graph. Freshly rendered content
    # overlays the disk copy (by basename) so updated agents contribute their new
    # handoffs; disk-only agents are preserved. On a fresh build ``output_dir`` is empty
    # or absent, so the union degenerates to the rendered team (unchanged behaviour).
    from pathlib import Path as _Path
    graph_file_map: dict[str, str] = {}
    if output_dir is not None:
        graph_file_map.update(_graph.load_from_disk(output_dir))
    for _p, _c in final:
        if _p.endswith(".agent.md"):
            graph_file_map[_Path(_p).name] = _c
    final.append((
        "references/pipeline-graph.md",
        _graph.generate_graph_document(graph_file_map, project_name=project_name),
    ))
    final.append((
        "references/pipeline-graph.svg",
        _graph.generate_graph_svg(graph_file_map, project_name=project_name),
    ))
    final.append((
        "references/pipeline-handoffs.svg",
        _graph.generate_graph_handoff_svg(graph_file_map, project_name=project_name),
    ))
    root_dir = output_dir or filled_from
    if root_dir is not None:  # here, not at the write, so --check and --update compare the text that is written
        final = slim_rendered_agents_md(final, root_dir)
    # IM item 13b (G-17-3): the checklist lists every {MANUAL:} token the run leaves open, not only the brief's.
    return complete_setup_required(manifest, final, effective=_with_filled_values(filled_from))


def _with_filled_values(output_dir: Path | None) -> Callable[[str, str], str] | None:
    """Return the ``effective`` hook for :func:`complete_setup_required`: the operator's filled values carried forward.

    ``--update`` writes :func:`_preserve_manual_values` of the on-disk file and the render, so a token the operator
    filled is not open and stays off the checklist.

    Args:
        output_dir: The dir whose filled values ``--update`` carries forward; None uses the render as is.

    Returns:
        A ``(path, rendered) -> content`` function, or None.

    Raises:
        Nothing.
    """
    if output_dir is None:
        return None

    def _effective(path: str, rendered: str) -> str:
        disk_path = emit._resolve_path(output_dir, path)
        if not disk_path.is_file():
            return rendered
        return _preserve_manual_values(disk_path.read_text(encoding="utf-8", errors="replace"), rendered)
    return _effective


def twin_sources(manifest: dict[str, Any], adapter: Any, output_dir: Path | None = None) -> dict[str, Any]:
    """Map each rendered output path to the template and placeholder values it was rendered from.

    Mirrors :func:`render.render_all` (fallback template included) and the adapter's output-path
    finalisation, so ``emit_all`` can let a merge prove that an unfenced pre-fencing twin is template
    text (``agentteams.fence_twins``). A path missing here only ever keeps its twins. Each source also
    carries the operator's acknowledgements for that path from ``<output_dir>/references/fence-twin-acks.csv``
    (``agentteams.fence_twin_acks``), which can only turn a kept twin's REVIEW into a notice.

    Args:
        manifest: The team manifest.
        adapter: The framework adapter (``finalize_output_path``).
        output_dir: The run's output dir, where the acknowledgement ledger lives; None reads none.

    Returns:
        ``{final rel path: fence_twins.TwinSource}``.

    Raises:
        Nothing.
    """
    from agentteams import fence_twin_acks
    from agentteams.fence_twins import TwinSource

    acks = fence_twin_acks.load(output_dir)
    sources: dict[str, Any] = {}
    for spec in manifest.get("output_files", []):
        if spec.get("type") == "project-root-artifact":
            continue
        template = spec.get("template", "")
        if not template:
            continue
        if not (TEMPLATES_DIR / template).exists():
            template = spec.get("fallback_template", "")
        if not template or not (TEMPLATES_DIR / template).exists():
            continue
        placeholders = render._build_placeholder_map_for_file(
            manifest, component_slug=spec.get("component_slug"), file_spec=spec)
        final_path = adapter.finalize_output_path(spec["path"], _guess_file_type(spec["path"]))
        sources[final_path] = TwinSource(template=template, placeholders=placeholders, rel_path=final_path,
                                         acks=acks.get(final_path, ()))
    for unused in sorted(set(acks) - set(sources)):
        print(f"  WARNING: {fence_twin_acks.LEDGER_REL}: no rendered file {unused!r}; its acknowledgement(s) "
              "apply to nothing (renamed or no longer rendered?)", file=sys.stderr)
    return sources


def _make_content_matches(
    output_dir: Path,
    rendered_by_path: dict[str, str],
    security_refresh_paths: set[str],
    *,
    adapter: Any = None,
) -> Callable[[str], bool]:
    """Return a predicate: does a file's disk content match its rendered content?

    The structural diff names files by their planned path (``orchestrator.agent.md``); the render
    and the disk use the adapter's (``orchestrator.md`` for Claude, ``orchestrator.yaml`` for
    Goose). With *adapter* the planned path is mapped first; without that, no agent file of such a
    framework was ever found, so none was ever demoted.

    Files in ``security_refresh_paths`` always return False (they are
    force-written on every ``--update``). Missing files return False.
    The comparison mirrors what ``emit`` writes: manual-value preservation
    followed by merge-fence normalization. The disk file's user regions
    (``## Project-Specific Notes`` / ``Rules``) are carried into the render first,
    as ``--update`` keeps them: an operator's notes, or a projected rules block
    (:mod:`agentteams.rules_projection`), are not drift. A region that can't be
    carried still counts as a mismatch.
    """
    from agentteams.user_regions import carry_regions

    def _matches(path: str) -> bool:
        if path in security_refresh_paths:
            return False
        if adapter is not None and path not in rendered_by_path:
            path = adapter.finalize_output_path(path, _guess_file_type(path))
        rendered = rendered_by_path.get(path)
        if rendered is None:
            return False
        disk_path = emit._resolve_path(output_dir, path)
        if not disk_path.exists():
            return False
        disk_text = disk_path.read_text(encoding="utf-8")
        preserved = _preserve_manual_values(disk_text, rendered)
        effective = emit._normalize_generated_content(path, preserved)
        effective = emit._ensure_project_notes_section(path, effective)
        effective, _carried, problems = carry_regions(disk_text, effective, toml=path.endswith(".toml"))
        return not problems and effective == disk_text
    return _matches
def _stale_tool_agent_paths(
    manifest: dict[str, Any],
    output_dir: Path,
    framework_id: str,
    *,
    agent_ext: str,
) -> list[Path]:
    """Return existing legacy tool-AGENT files for tools now emitted as docs.

    Targets only the exact ``tool-<slug><agent_ext>`` agent file for each tool the
    current team carries (copilot: ``tool-<slug>.agent.md``; claude: ``tool-<slug>.md``;
    goose: ``tool-<slug>.yaml``) — never touches unrelated agents. Only regular files
    count (a symlink is never a candidate), and only when the resolved path
    stays inside the resolved *output_dir*.

    ``agent_ext`` is keyword-only and required: the suffix is the adapter's own
    (``adapter.get_file_extension("agent")``). A hardcoded map without a goose entry
    is how ``tool-<slug>.yaml`` evaded this sweep (follow-up #15).

    Args:
        manifest: Team manifest, read for ``tool_agents``.
        output_dir: The framework's agents directory.
        framework_id: The target framework id (kept for the caller's signature).
        agent_ext: The framework's agent-file extension.

    Returns:
        Candidate paths, in ``tool_agents`` order.
    """
    del framework_id  # the suffix now comes from the adapter, not a per-framework map
    root = output_dir.resolve()
    paths: list[Path] = []
    for ta in manifest.get("tool_agents", []):
        slug = ta.get("slug", "")
        if not slug or "/" in slug or "\\" in slug or slug in {".", ".."}:
            continue
        candidate = output_dir / f"{slug}{agent_ext}"
        # lstat semantics: a symlink is never a candidate, whatever it points at.
        if candidate.is_symlink() or not candidate.is_file():
            continue
        if not candidate.resolve().is_relative_to(root):
            continue
        paths.append(candidate)
    return paths


def mark_legacy_tool_recipes(
    manifest: dict[str, Any],
    output_dir: Path,
    framework_id: str,
    *,
    agent_ext: str,
    overwrite: bool,
) -> list[str]:
    """Record the Goose legacy tool recipes the orchestrator keeps delegating to.

    Sets the transient ``LEGACY_TOOL_RECIPES_KEY`` to the ``tool_agents`` slugs whose legacy
    ``tool-<name>.yaml`` is still on disk (:func:`_stale_tool_agent_paths`). Goose only, and never
    under --overwrite (which removes those files and their entries). The manifest fingerprint
    skips underscore keys, so setting it never registers as drift.

    Args:
        manifest: Team manifest, updated in place.
        output_dir: The framework's agents directory.
        framework_id: The target framework id.
        agent_ext: The framework's agent-file extension.
        overwrite: Whether this run overwrites (then nothing is kept).

    Returns:
        The kept slugs (empty when the key is left unset).

    Raises:
        Nothing.
    """
    manifest.pop(LEGACY_TOOL_RECIPES_KEY, None)
    if framework_id != "goose" or overwrite:
        return []
    slugs = [p.name[: -len(agent_ext)]
             for p in _stale_tool_agent_paths(manifest, output_dir, framework_id, agent_ext=agent_ext)]
    if slugs:
        manifest[LEGACY_TOOL_RECIPES_KEY] = slugs
    return slugs


def _backup_verified(backup_path: Path | None, output_dir: Path, p: Path) -> bool:
    """True when *p*'s bytes are present, identical, in the backup taken for its removal."""
    if backup_path is None:
        return False
    from agentteams.backup import inert_backup_name

    try:
        rel = p.resolve().relative_to(output_dir.resolve())
        data = p.read_bytes()
    except (OSError, ValueError):
        return False
    # Agent files are backed up inert (*.agentteams-bak); older backups used the plain name.
    return any(_copy_matches(backup_path / candidate, data)
               for candidate in (rel.with_name(inert_backup_name(rel.name)), rel))


def _copy_matches(copy: Path, data: bytes) -> bool:
    """Whether the backup *copy* exists and holds exactly *data*."""
    try:
        return copy.is_file() and copy.read_bytes() == data
    except OSError:
        return False


def _remove_stale_tool_agents(
    manifest: dict[str, Any],
    output_dir: Path,
    framework_id: str,
    *,
    overwrite: bool,
    dry_run: bool,
    agent_ext: str,
) -> tuple[list[str], list[str]]:
    """Migrate legacy tool-agent files (tools are now docs/skills).

    Overwrite mode backs the files up, verifies each backup copy byte-for-byte, then
    deletes only the verified ones; otherwise a notice is returned and the file is left
    in place. A file whose backup cannot be verified is never deleted.

    Args:
        manifest: Team manifest, read for ``tool_agents``.
        output_dir: The framework's agents directory.
        framework_id: The target framework id (recorded on the backup).
        overwrite: Delete (after a verified backup) rather than only report.
        dry_run: Print the planned removals and change nothing.
        agent_ext: The framework's agent-file extension (``adapter.get_file_extension("agent")``).

    Returns:
        ``(removed_paths, notices)``.
    """
    stale = _stale_tool_agent_paths(manifest, output_dir, framework_id, agent_ext=agent_ext)
    if not stale:
        return [], []
    if dry_run:
        for p in stale:
            print(f"[DRY RUN] REMOVE (legacy tool agent → now a doc) {p}")
        return [str(p) for p in stale], []
    if not overwrite:
        return [], [
            f"legacy tool agent {p.name} remains on disk — {p.name[: -len(agent_ext)]} is now "
            f"a tool document; re-run with --overwrite to remove it."
            for p in stale
        ]
    # Overwrite: back up before deleting so any hand edits are recoverable.
    rels = [str(p.resolve().relative_to(output_dir.resolve())) for p in stale]
    backup_path: Path | None = None
    try:
        backup_path = emit.backup_output_dir(
            output_dir,
            files_to_backup=rels,
            reason="stale-tool-agent-removal",
            framework=framework_id,
        ).backup_path
    except OSError as exc:
        print(f"  !  stale tool-agent backup failed: {exc}", file=sys.stderr)
    removed: list[str] = []
    notices: list[str] = []
    for p in stale:
        if not _backup_verified(backup_path, output_dir, p):
            notices.append(
                f"legacy tool agent {p} NOT removed: its backup could not be verified "
                "(remove it by hand once a backup exists)."
            )
            continue
        try:
            p.unlink()
            removed.append(str(p))
        except OSError as exc:
            notices.append(f"could not remove legacy tool agent {p}: {exc}")
    return removed, notices


def _guess_file_type(rel_path: str) -> str:
    lower = rel_path.lower()
    if "copilot-instructions" in lower or rel_path.endswith("/CLAUDE.md") or rel_path == "../CLAUDE.md":
        return "instructions"
    if "SETUP-REQUIRED" in rel_path:
        return "setup-required"
    if "team-builder" in rel_path:
        return "builder"
    if rel_path.startswith("../skills/") or "/skills/" in rel_path:
        return "skill"
    if rel_path.startswith("references/") or "/references/" in rel_path:
        return "reference"
    return "agent"
def _preserve_manual_values(existing_content: str, new_content: str) -> str:
    """Carry forward manually-filled {MANUAL:*} values from existing files.

    Scans the existing file for any {MANUAL:NAME} tokens that have been
    replaced with actual values, and applies those same replacements to
    the newly rendered content.

    Args:
        existing_content: Content of the currently-deployed agent file.
        new_content:      Freshly rendered content (may have {MANUAL:*} tokens).

    Returns:
        New content with manual values preserved from the existing file.
    """
    # Find all {MANUAL:*} tokens in the new content
    manual_tokens = set(MANUAL_TOKEN_RE.findall(new_content))
    if not manual_tokens:
        return new_content

    # For each token, check if the existing file has a non-placeholder value
    # at the same location. We match by looking for the line context.
    result = new_content
    for token_name in manual_tokens:
        placeholder = f"{{MANUAL:{token_name}}}"
        # If the existing file still has the placeholder, nothing to preserve
        if placeholder in existing_content:
            continue
        # The existing file had this token resolved — find what it was replaced with.
        # Strategy: find lines in existing that would have contained this token,
        # by looking for the surrounding text pattern in the template.
        resolved_value = _extract_resolved_value(existing_content, new_content, placeholder)
        if resolved_value is not None:
            result = result.replace(placeholder, resolved_value)

    return result
def _extract_resolved_value(existing: str, new: str, placeholder: str) -> str | None:
    """Extract the value that replaced a placeholder in an existing file.

    Finds the line in new content containing the placeholder, builds a regex
    from the surrounding text, and matches it against the existing content.

    Args:
        existing:    Content of the existing file.
        new:         New template content with placeholder.
        placeholder: The {MANUAL:*} token to look up.

    Returns:
        The resolved value string, or None if it cannot be determined.
    """
    for new_line in new.splitlines():
        if placeholder not in new_line:
            continue
        # Build a pattern: escape everything except the placeholder
        parts = new_line.split(placeholder)
        if len(parts) != 2:
            continue  # Multiple occurrences on same line — skip for safety
        prefix = re.escape(parts[0].strip())
        suffix = re.escape(parts[1].strip())
        if not prefix and not suffix:
            continue
        pattern = prefix + r"(.+?)" + suffix if suffix else prefix + r"(.+)"
        try:
            match = re.search(pattern, existing)
        except re.error:
            continue
        if match:
            return match.group(1).strip()
    return None
