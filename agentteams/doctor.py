"""doctor.py — ``--doctor``: one report on whether a project's providers agree (baseAgent P3–P11).

``--check`` asks whether one team matches its templates. ``--doctor`` asks the cross-surface question: do all of
the project's providers see the same rules, the same memory, and the same agents? It reads only, and reports:

* **Rules projection** (FAIL): a copy of the Project-Specific Rules or a notes pointer that is out of date, or was
  refused (hand-edited, a duplicate region) — :mod:`agentteams.rules_projection`.
* **Memory index** (WARN): surfaces whose copies were built from different sources (``source_fingerprint``) or that
  are stale — :mod:`agentteams.memory_index_surfaces`.
* **Copilot body limit** (FAIL): operator notes past 30,000 characters — :mod:`agentteams.copilot_body_limit`.
* **Agent stubs** (FAIL): a bridge stub pointing to itself, a missing file, a path outside the project root, or
  another stub, or any stub stored in the canonical hub — :mod:`agentteams._agent_stub_check`.
* **Agents** (INFO): agents missing on some surface, notes that differ by surface, skills on some surfaces only —
  :mod:`agentteams.surface_matrix`.
* **Shared AGENTS.md** (WARN): an ``AGENTS.md`` whose constitutional core is older than the other entry files' (it
  was frozen with Codex while the others moved on, P11).
* **Hygiene rule ids** (WARN): a ``### CH-…`` heading repeated in a ``code-hygiene-rules.reference.md`` (file and
  both lines), or a project rule using a framework-range id — :mod:`agentteams.hygiene_rules` (IM item 26).
* **Backup stubs** (WARN, warn-first): a backed-up agent file under any runtime dir's ``.agentteams-backups/`` that
  a runtime would still load as a live agent (IM item 01) — :func:`agentteams.backup.runtime_loadable_backups`.
* **Signing governance** (WARN): a team dir whose ``signing-governed.marker`` is absent on disk and in HEAD and was
  deleted in a commit, naming that commit and whether the team still governs. Governance ends once the deletion has
  reached the upstream and default branch (IM item 17) —
  :func:`agentteams.signing_switch.marker_deletion_commits`.
* **Agentteams source** (WARN, never FAIL): a surface's build log records a ``checkout`` render whose commit no
  local remote-tracking ref contains, so a CI pinning it may not fetch it (IM item 29). Re-checked live when the
  running checkout knows the commit — :func:`agentteams.source_provenance.unpushed_line`.

* **Constitutional gate** (WARN, never FAIL): whether the project's Claude settings wire the gate hook — ``wired in
  project settings`` (INFO, naming what is not checked: user-level and managed settings, the hook script's content,
  the interpreter), or ``NOT WIRED`` / ``UNKNOWN`` with the reason; it starts no process —
  :func:`agentteams.frameworks._claude_wiring_check.gate_status`.

* **Agent runtime** (INFO/WARN; an invalid brief block is a FAIL): the configured model and effort per framework
  and role, every value a framework does not write, a review-critical agent run below the default effort, and the
  Claude agent files on disk with no ``effort:`` (agentteams #508) — :mod:`agentteams.agent_runtime`.

* **Control-plane protection** (WARN/INFO; a non-boolean field is a FAIL): ``write_policy`` scoped away from a
  framework rendered here without ``control_plane_protect``; the field set with no OS sandbox requested; the field
  denying in-session agent-file edits where no orchestrator-only runner applies —
  :func:`agentteams.control_plane_field.doctor_lines`.

* **WASM runtime** (WARN): the newest wasmtime installed by ``--wasm-install`` is older than the pinned version —
  :mod:`agentteams._doctor_wasm`.

Exit code 1 when any FAIL is reported.

Stdlib only.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

_CORE_RE = re.compile(r"<!-- AGENTTEAMS:BEGIN constitutional_core v=(\d+) -->")
_ENTRY_FILES = (".github/copilot-instructions.md", "CLAUDE.md", ".claude/CLAUDE.md", "AGENTS.override.md")


def _brief(root: Path) -> dict:
    from agentteams.memory_index_surfaces import resolve_brief

    found = resolve_brief(root)
    if found is None:
        return {}
    try:
        data = json.loads(found.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _rules(root: Path, brief: dict) -> tuple[list[str], int]:
    from agentteams import rules_projection

    configured = brief.get("project_rules_source") or None
    frozen = brief.get("frozen_surfaces") or None
    report = rules_projection.project(root, configured=configured, frozen=frozen, write=False)
    if report.source is None:
        return ["  ℹ  No instruction file holds Project-Specific Rules; nothing to project."], 0
    pointers = rules_projection.sync_pointers(root, configured=configured, frozen=frozen, write=False)
    lines = [f"  source: {report.source}"]
    fails = 0
    for o in report.outcomes + pointers:
        if o.status in ("updated", "added", "refused"):
            fails += 1
            state = {"updated": "out of date", "added": "missing"}.get(o.status, "refused")
            lines.append(f"  ✗  FAIL {o.path}: {state}" + (f" ({o.detail})" if o.detail else ""))
        elif o.status == "skipped":
            lines.append(f"  ℹ  {o.path}: skipped ({o.detail})")
        else:
            lines.append(f"  ✓  {o.path}: current")
    if fails:
        lines.append("     Run `agentteams --sync-project-rules` (a refused copy needs its hand edit moved to the source).")
    return lines, fails


def _indexes(root: Path, brief: dict) -> list[str]:
    from agentteams.memory_index_surfaces import index_surfaces

    surfaces = index_surfaces(root, brief.get("frozen_surfaces") or None)  # frozen copies are never rebuilt
    if not surfaces:
        return ["  ℹ  No memory index on any surface."]
    seen: dict[str, list[str]] = {}
    lines: list[str] = []
    for agents_dir in surfaces:
        rel = agents_dir.relative_to(root).as_posix()
        try:
            head = json.loads((agents_dir / "references" / "memory-index.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            lines.append(f"  !  WARN {rel}: index unreadable ({exc})")
            continue
        fingerprint = str(head.get("source_fingerprint", "?"))
        seen.setdefault(fingerprint, []).append(rel)
        lines.append(f"  ·  {rel}: built {head.get('built_at', '?')} from {head.get('source_count', '?')} source(s)")
    if len(seen) > 1:
        lines.append(f"  !  WARN the {len(surfaces)} copies were built from {len(seen)} different source sets; run "
                     "`agentteams --refresh-index` to rebuild them together.")
    return lines


def _body_limit(root: Path) -> tuple[list[str], int]:
    from agentteams.copilot_body_limit import body_limit_findings

    folder = root / ".github" / "agents"
    if not folder.is_dir():
        return [], 0
    failures, advisories = body_limit_findings(folder)
    return ([f"  ✗  FAIL {f}" for f in failures] + [f"  ℹ  {a}" for a in advisories]), len(failures)


def _agent_stubs(root: Path) -> tuple[list[str], int]:
    """FAIL on self-pointing, broken, chained, or canonical-hub agent stubs."""
    from agentteams._agent_stub_check import doctor_agent_stub_lines

    return doctor_agent_stub_lines(root)


def _agents(root: Path) -> list[str]:
    from agentteams.surface_matrix import MATRIX_REL, build_matrix

    matrix = build_matrix(root)
    if not matrix.surfaces:
        return ["  ℹ  No agent files found."]
    gaps = matrix.gaps()
    lines = [f"  ·  {len(matrix.agents)} agents on {len(matrix.surfaces)} surfaces ({', '.join(matrix.surfaces)}); "
             f"{len(gaps)} missing on at least one surface (see {MATRIX_REL})."]
    lines += [f"  ℹ  {slug}: missing on {', '.join(missing)}" for slug, missing in gaps.items()]
    differ = matrix.notes_differ()
    if differ:
        lines.append(f"  ℹ  Notes differ by surface for: {', '.join(differ)}")
    return lines


def _shared_agents_md(root: Path) -> list[str]:
    agents_md = root / "AGENTS.md"
    if not agents_md.is_file():
        return []
    m = _CORE_RE.search(agents_md.read_text(encoding="utf-8", errors="replace"))
    others = [int(x.group(1)) for rel in _ENTRY_FILES if (root / rel).is_file()
              for x in [_CORE_RE.search((root / rel).read_text(encoding="utf-8", errors="replace"))] if x]
    if m and others and int(m.group(1)) < max(others):
        return [f"  !  WARN AGENTS.md carries constitutional_core v={m.group(1)}, the other entry files v={max(others)}. "
                "It was likely frozen (a Codex freeze holds the shared AGENTS.md) while they moved on; Goose and "
                "other AGENTS.md readers see the older core until it is updated."]
    return []


def _orphan_fences(root: Path) -> list[str]:
    """WARN on a co-owner fence in AGENTS.md whose framework is no longer rendered (never a FAIL)."""
    from agentteams.orphan_fences import doctor_lines

    return doctor_lines(root)


def _backup_stubs(root: Path) -> tuple[list[str], int]:
    """WARN per backed-up agent file a runtime would still load (IM item 01): it shadows a live agent.

    Warn-first (the item's rollback note): a WARN, not a FAIL, for this release, so teams that passed before do
    not start failing; the next --update/--bridge-merge with a backup renames the file.
    """
    from agentteams.backup import runtime_loadable_backups

    stubs = runtime_loadable_backups(root)
    lines = [f"  !  WARN {p.relative_to(root)} loads as a live agent; run --update --merge or --bridge-merge (it is "
             "renamed inert, never deleted) or rename it to *.agentteams-bak" for p in stubs]
    return lines, 0


def _hygiene_rule_ids(root: Path) -> tuple[list[str], int]:
    """WARN on a repeated ``### CH-…`` heading, or a framework-range id among the project's own rules (IM item 26)."""
    from agentteams.hygiene_rules import HYGIENE_REF_NAME, duplicate_rule_ids, framework_ids_outside_fence
    from agentteams.prompt_roots import TEAM_AGENT_GLOBS

    lines: list[str] = []
    for team in TEAM_AGENT_GLOBS:
        ref = root / team / "references" / HYGIENE_REF_NAME
        if not ref.is_file() or not ref.resolve().is_relative_to(root.resolve()):
            continue  # @security: a symlinked team dir is not followed out of the project
        text = ref.read_text(encoding="utf-8", errors="replace")
        rel = ref.relative_to(root)
        lines += [f"  !  WARN {rel}: {rid} appears twice (lines {a} and {b}); rule ids must be unique"
                  for rid, a, b in duplicate_rule_ids(text)]
        lines += [f"  !  WARN {rel}:{n}: project rule uses the framework id {rid}; renumber it CH-P01, CH-P02, … "
                  "(framework ids CH-01 onward can collide with a later release)" for rid, n in framework_ids_outside_fence(text)]
    return lines, 0


def _signing_governance(root: Path) -> tuple[list[str], int]:
    """WARN per team dir whose signing-governed.marker was deleted in a commit (IM item 17 addition).

    Governance ends once a deletion has reached the governing refs (``signing_switch.is_governed``). The operator may
    mean that, so this is a WARN that names the commit, not a FAIL, and it repeats until the marker is restored. Its
    wording follows the real state: still governed (the deletion is only on this branch), governed through a sibling
    team dir, or not governed. A team dir that no longer exists gets one INFO line instead.
    """
    from agentteams.signing_switch import GOVERNED_MARKER, TEAM_DIRS, is_governed, marker_deletion_commits

    lines: list[str] = []
    for team, commit in marker_deletion_commits(root).items():
        here = root / team
        if not here.is_dir():
            lines.append(f"  ℹ  {team} was removed; its {GOVERNED_MARKER} was deleted in {commit}")
            continue
        others = [t for t in TEAM_DIRS if t != team and (root / t).is_dir() and is_governed(root / t)]
        if is_governed(here):  # deleted on this branch only: the upstream or origin/HEAD still carries it
            effect = "it still governs until that deletion reaches the upstream and default branch"
        elif others:
            effect = f"this team dir is no longer signing-governed ({', '.join(others)} still is)"
        else:
            effect = "no team dir in this project is signing-governed any more"
        lines.append(f"  !  WARN {team}/{GOVERNED_MARKER} is absent and was deleted in {commit}; {effect}. Restore "
                     "it (git checkout <commit>^ -- <path>) unless that was intended")
    return lines, 0


def _agentteams_source(root: Path) -> tuple[list[str], int]:
    """WARN per surface whose build log records an agentteams commit no remote has (IM item 29, G-19-3).

    A render from the shared editable checkout on a local branch records a commit no CI can fetch, so a drift CI or
    lock that pins it never passes. Whenever the running checkout knows the commit it is re-checked live, so a commit
    pushed since the render stops warning (@adversarial); otherwise the log's recorded ``on_remote`` is used, and the
    line says so. A log that can't be read gets its own WARN line: this section never FAILs and never skips the other
    surfaces.
    """
    from agentteams.memory_index_surfaces import surface_dirs
    from agentteams.source_provenance import commit_on_remote, unpushed_line

    lines: list[str] = []
    for agents_dir in surface_dirs(root):
        log_path = agents_dir / "references" / "build-log.json"
        if log_path.is_symlink() or not log_path.is_file():
            continue
        rel = log_path.relative_to(root).as_posix()
        try:
            log = json.loads(log_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            lines.append(f"  !  WARN {rel}: could not be read ({type(exc).__name__}); its agentteams source is unchecked")
            continue
        source = log.get("agentteams_source") if isinstance(log, dict) else None  # a list or string: nothing to read
        if not isinstance(source, dict) or source.get("kind") != "checkout":
            continue
        live = commit_on_remote(str(source.get("commit") or ""))
        if live is not None:
            source = {**source, "on_remote": live}
        if line := unpushed_line(source):
            note = "" if live is not None else " (as recorded at render; this agentteams can't re-check it)"
            lines.append(f"  !  WARN {rel}: {line}{note}")
    return lines, 0


def _constitutional_gate(root: Path) -> tuple[list[str], int]:
    """One line on whether the project's Claude settings wire the gate; nothing when no Claude gate was emitted."""
    from agentteams.frameworks._claude_wiring_check import GATE_NOT_CHECKED, GATE_WIRED, gate_status

    found = gate_status(root)
    if found is None:
        return [], 0
    status, reasons = found
    if status == GATE_WIRED:
        return [f"  ℹ  constitutional gate: {status} ({GATE_NOT_CHECKED})"], 0
    return [f"  !  WARN constitutional gate: {status} ({'; '.join(reasons)}) — run --check-wiring for details"], 0


def _runtime_frameworks(root: Path) -> list[tuple[str, Path]]:
    """The frameworks generated here, each with its agents dir: the build log names it where a dir is shared."""
    from agentteams.cli.all_surfaces_switch import _discover_surfaces

    return _discover_surfaces(
        root.resolve(),
        require_populated=False,
        skip_symlinks=False,
        keep_ambiguous=True,
    )


def _runtime_table(runtime: object, frameworks: list[str]) -> list[str]:
    """The configured model and effort per framework and role (``agent_runtime``; presentation only)."""
    from agentteams import agent_runtime as ar
    from agentteams.frameworks._claude_model import default_claude_model

    lines = []
    for fw in frameworks:
        for role, probe in (("orchestrator", "orchestrator"), ("subagents", "navigator")):
            model = ar.model_for(runtime, probe, fw) if fw in ar.MODEL_WRITTEN else None
            inherited = "(the session's)" if fw in ar.SESSION_INHERITED else "-"
            if model is None and fw == "claude":
                model = default_claude_model(probe)
            elif model is None:
                model = "(the agent file's own)" if fw in ar.MODEL_WRITTEN - ar.SESSION_INHERITED else inherited
            try:
                effort = ar.effort_for(runtime, probe, fw) or inherited
            except ar.AgentRuntimeError as exc:
                effort = f"refused ({exc})"
            lines.append(f"  ℹ  configured {fw:<15} {role:<12} model {model:<26} effort {effort}")
    return lines


def _agent_runtime(root: Path, brief: dict) -> tuple[list[str], int]:
    """Model and effort per role and provider (agentteams #508): configured values, what is not written, what is on disk."""
    from agentteams import agent_runtime as ar
    from agentteams.yaml_frontmatter import parse_yaml_front_matter

    try:
        runtime = ar.parse(brief)
    except ar.AgentRuntimeError as exc:
        return [f"  ✗  FAIL the brief's agent_runtime is invalid: {exc}"], 1
    surfaces = _runtime_frameworks(root)
    if not surfaces:
        return [], 0
    lines = _runtime_table(runtime, [fw for fw, _ in surfaces])
    for fw, d in surfaces:
        slugs = sorted(f.name.split(".")[0] for f in d.iterdir() if f.is_file() and not f.name.startswith("_"))
        lines += [f"  {'!' if 'WARNING' in line else 'ℹ'}  {line}" for line in ar.report_lines(runtime, fw, slugs)]
        if fw != "claude":
            continue
        missing = []
        for f in sorted(d.glob("*.md")):
            if f.is_symlink() or not f.resolve().is_relative_to(root):
                continue  # never follow a link out of the project
            yaml_body, _ = parse_yaml_front_matter(f.read_text(encoding="utf-8", errors="ignore"))
            if yaml_body is not None and not ar.EFFORT_LINE_RE.search(yaml_body):
                missing.append(f.name)
        if missing:
            lines.append(f"  !  WARN {len(missing)} Claude agent file(s) on disk set no effort: and run at the session "
                         f"level (e.g. {', '.join(missing[:3])}); --update --merge adds it where the build log has a "
                         "baseline, else reports it")
    lines += [f"  ℹ  not checkable from files: {c}" for c in ar.RUNTIME_CAVEATS]
    return lines, 0


def _control_plane_field(root: Path, brief: dict) -> list[str]:
    """The ``control_plane_protect`` notices for the frameworks rendered here (``control_plane_field``)."""
    from agentteams.control_plane_field import doctor_lines

    return doctor_lines(brief, list(dict.fromkeys(fw for fw, _ in _runtime_frameworks(root))))


def _instruction_budgets(root: Path) -> tuple[list[str], int]:
    """Check AGENTS.md and .agents/rules/*.md against multi-surface byte caps (R2)."""
    from agentteams.budget import scan_instruction_budgets

    report = scan_instruction_budgets(root)
    if not report.scanned_files:
        return [], 0
    if not report.findings:
        return [f"  ✓  OK   {report.scanned_files} instruction file(s) within byte caps"], 0
    lines: list[str] = []
    fails = 0
    for f in report.findings:
        if f.severity == "fail":
            lines.append(f"  ✗  FAIL {f.file}: {f.message}")
            fails += 1
        else:
            lines.append(f"  ⚠  WARN {f.file}: {f.message}")
    return lines, fails


def _agents_dir_hygiene(root: Path) -> tuple[list[str], int]:
    """Read-only, symlink-safe .agents/ hygiene diagnostics (R6)."""
    agents_root = root / ".agents"
    if not agents_root.exists() or agents_root.is_symlink() or not agents_root.is_dir():
        return [], 0

    lines: list[str] = []
    # 1. Stale nested .agents/.agents/
    nested = agents_root / ".agents"
    if nested.exists() or nested.is_symlink():
        lines.append("  ⚠  WARN stale nested .agents/.agents/ directory detected; remove after verifying contents")

    # 2. Dual agents-md + antigravity agent trees under .agents/
    flat_agents = [p for p in agents_root.glob("*.md") if not p.is_symlink() and p.is_file()]
    agy_agents_dir = agents_root / "agents"
    nested_agents = (
        [p for p in agy_agents_dir.glob("*.md") if not p.is_symlink() and p.is_file()]
        if (agy_agents_dir.is_dir() and not agy_agents_dir.is_symlink())
        else []
    )
    if flat_agents and nested_agents:
        lines.append(
            f"  ⚠  WARN dual agent trees under .agents/: {len(flat_agents)} flat .agents/*.md "
            f"and {len(nested_agents)} .agents/agents/*.md"
        )

    # 3. Shared .agents/skills/ integrity
    skills_dir = agents_root / "skills"
    if skills_dir.is_symlink():
        lines.append("  ⚠  WARN .agents/skills is a symlink; expected a regular directory")
    elif skills_dir.is_dir():
        for entry in sorted(skills_dir.iterdir()):
            if entry.is_symlink():
                if not entry.exists():
                    lines.append(f"  ⚠  WARN broken symlink in .agents/skills/{entry.name}")
                continue
            if entry.is_dir() and not (entry / "SKILL.md").is_file():
                lines.append(f"  ⚠  WARN .agents/skills/{entry.name} is missing SKILL.md")

    if not lines:
        lines.append("  ✓  OK   .agents/ layout and skills integrity clean")
    return lines, 0


_ANDROID_GRADLE_FILES = (
    "build.gradle",
    "build.gradle.kts",
    "settings.gradle",
    "settings.gradle.kts",
)
_AIEXCLUDE_REQUIRED = (
    "*.jks",
    "*.keystore",
    "local.properties",
    "gradle.properties",
    "google-services.json",
)
_SH_CONFINEMENT_LAUNCHERS = (
    "sandbox/confine-run.sh",
    ".codex/confined-run.example.sh",
    ".grok/confined-run.example.sh",
)


def _android_studio(root: Path, *, platform_name: str | None = None) -> tuple[list[str], int]:
    """Read-only Android Studio / JetBrains workspace advisories (B2)."""
    gradle_present = [name for name in _ANDROID_GRADLE_FILES if (root / name).is_file()]
    has_idea = (root / ".idea").is_dir() and not (root / ".idea").is_symlink()
    has_as_dir = (root / ".android-studio").is_dir() and not (root / ".android-studio").is_symlink()
    if not (gradle_present or has_idea or has_as_dir):
        return [], 0

    lines: list[str] = []

    # 1. .vscode/mcp*.json vs IDE-global mcp.json
    vscode_dir = root / ".vscode"
    if vscode_dir.is_dir() and not vscode_dir.is_symlink():
        vscode_mcps = sorted(p.name for p in vscode_dir.glob("mcp*.json") if p.is_file() and not p.is_symlink())
        if vscode_mcps:
            lines.append(
                f"  !  WARN .vscode/{', '.join(vscode_mcps)} detected: Android Studio reads "
                "<PathManager.getConfigDir()>/mcp.json (IDE-global across all opened projects), not .vscode/mcp.json. "
                "Set trust=false, explicit includeTools, and a pinned team (AGENTTEAMS_COORD_TEAM) to limit cross-project exposure."
            )

    # 2. .aiexclude presence and Android secret patterns
    aiexclude = root / ".aiexclude"
    if not aiexclude.is_file() or aiexclude.is_symlink():
        lines.append(
            "  !  WARN .aiexclude is missing; add one covering "
            f"{', '.join(_AIEXCLUDE_REQUIRED)} (note: .aiexclude governs the Gemini plugin only, "
            "not ACP/MCP subprocesses or Gradle sync)."
        )
    else:
        entries = {
            line.strip()
            for line in aiexclude.read_text(encoding="utf-8", errors="replace").splitlines()
            if line.strip() and not line.strip().startswith("#")
        }
        missing = [pat for pat in _AIEXCLUDE_REQUIRED if pat not in entries]
        if missing:
            lines.append(
                f"  !  WARN .aiexclude omits required Android secret pattern(s): {', '.join(missing)} "
                "(note: .aiexclude governs the Gemini plugin only, not ACP/MCP subprocesses or Gradle sync)."
            )

    # 3. Gradle auto-sync code execution risk
    if gradle_present:
        lines.append(
            f"  !  WARN Gradle build file(s) detected ({', '.join(gradle_present)}): Gradle auto-sync "
            "executes build scripts on IDE sync; treat these files as code-execution targets."
        )

    # 4. Windows host with .sh confinement launchers
    plat = platform_name if platform_name is not None else sys.platform
    if plat.startswith("win"):
        sh_launchers = [rel for rel in _SH_CONFINEMENT_LAUNCHERS if (root / rel).is_file()]
        if sh_launchers:
            lines.append(
                f"  !  WARN Windows host detected with POSIX confinement launcher(s) ({', '.join(sh_launchers)}): "
                "run agentteams confinement workflows inside a WSL terminal."
            )

    if not lines:
        lines.append("  ✓  OK   Android Studio workspace checks clean")
    return lines, 0


def _goose_recipe_grant_lines(root: Path, brief: dict, *, grant_expected: bool) -> list[str]:
    """Flag Goose recipes on disk whose grants exceed ``# agentteams-declared-tools:`` or are fail-open."""
    recipes_dir = root / ".goose" / "recipes"
    if not (recipes_dir.is_dir() and not recipes_dir.is_symlink()):
        return []

    from agentteams.audit import _goose_operator_extensions
    from agentteams.audit_agent_contract import _GOOSE_UNSCOPED_RECIPES
    from agentteams.frameworks.goose_recipe_merge import goose_declared_exceeded
    from agentteams.frameworks.goose_recipe_read import UNPARSED, recipe_extension_grants
    from agentteams.frameworks.goose_tool_scoping import READFS_NAME, declared_from_marker

    lines: list[str] = []
    operator_extensions = _goose_operator_extensions(brief)
    for path in sorted(recipes_dir.glob("*.yaml")):
        if not path.is_file() or path.is_symlink():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^version:\s", text, re.MULTILINE):
            continue
        declared = declared_from_marker(text)
        ext_list = recipe_extension_grants(text)
        problems: list[str] = []
        if declared is not None:
            if ext_list is None:
                problems.append("extensions is missing, empty, or null (fail-open)")
            else:
                problems.extend(
                    goose_declared_exceeded(ext_list, declared, operator_extensions.get(path.stem, frozenset()))
                )
        elif grant_expected:
            if path.name == "team-builder.yaml":
                if ext_list is None:
                    problems.append("extensions is missing, empty, or null (fail-open)")
                else:
                    grants = {
                        item["name"]: item.get("available_tools")
                        for item in ext_list
                        if isinstance(item, dict) and item.get("name")
                    }
                    if ("developer" in grants and grants["developer"] is None) or UNPARSED in grants:
                        problems.append("developer is unscoped (missing available_tools)")
                    if READFS_NAME not in grants:
                        problems.append("agentteams_readfs extension is missing")
            elif path.name not in _GOOSE_UNSCOPED_RECIPES:
                if ext_list is None:
                    problems.append("extensions is missing, empty, or null (fail-open)")
                elif any(
                    isinstance(item, dict)
                    and item.get("name") in ("developer", UNPARSED)
                    and item.get("available_tools") is None
                    for item in ext_list
                ):
                    problems.append("developer is unscoped (missing available_tools)")
        if problems:
            lines.append(
                f"  !  WARN .goose/recipes/{path.name} has widened tool grants ({'; '.join(problems)})"
            )
    return lines


def _hardening_regressions(root: Path, brief: dict) -> tuple[list[str], int]:
    """Flag lost control-plane denies or widened Goose recipe tool grants on disk."""
    lines: list[str] = []
    cpp_expected = (
        brief.get("write_policy") == "orchestrator-only"
        or brief.get("control_plane_protect") is True
    )
    if cpp_expected:
        sb = root / ".goose" / "sandbox.sb"
        if sb.is_file() and not sb.is_symlink():
            sb_text = sb.read_text(encoding="utf-8", errors="replace")
            missing_sb = [p for p in ("/.agentteams", "/.goose/recipes") if p not in sb_text]
            if missing_sb:
                lines.append(
                    f"  !  WARN .goose/sandbox.sb is missing control-plane write-deny subpath(s): "
                    f"{', '.join(missing_sb)}"
                )
        claude_ex = root / ".claude" / "settings.hooks.example.json"
        if claude_ex.is_file() and not claude_ex.is_symlink():
            try:
                data = json.loads(claude_ex.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                lines.append(
                    f"  !  WARN .claude/settings.hooks.example.json could not be parsed ({exc})"
                )
                data = None
            else:
                if not isinstance(data, dict):
                    lines.append(
                        "  !  WARN .claude/settings.hooks.example.json is not a JSON object"
                    )
                    data = None
            if isinstance(data, dict):
                perms = data.get("permissions")
                sb_cfg = data.get("sandbox")
                fs = sb_cfg.get("filesystem") if isinstance(sb_cfg, dict) else None
                deny = perms.get("deny") if isinstance(perms, dict) else None
                dw = fs.get("denyWrite") if isinstance(fs, dict) else None
                bad_shape: list[str] = []
                if perms is not None and not isinstance(perms, dict):
                    bad_shape.append("permissions (expected object)")
                elif deny is not None and not isinstance(deny, list):
                    bad_shape.append("permissions.deny (expected list)")
                if sb_cfg is not None and not isinstance(sb_cfg, dict):
                    bad_shape.append("sandbox (expected object)")
                elif fs is not None and not isinstance(fs, dict):
                    bad_shape.append("sandbox.filesystem (expected object)")
                elif dw is not None and not isinstance(dw, list):
                    bad_shape.append("sandbox.filesystem.denyWrite (expected list)")
                if bad_shape:
                    lines.append(
                        f"  !  WARN .claude/settings.hooks.example.json has invalid hardening structure: "
                        f"{', '.join(bad_shape)}"
                    )
                else:
                    deny_list = deny or []
                    dw_list = dw or []
                    missing_cl: list[str] = []
                    for req in ("Edit(/.agentteams/**)", "Edit(/.claude/agents/**)"):
                        if req not in deny_list:
                            missing_cl.append(f"permissions.deny:{req}")
                    if ".agentteams" not in dw_list:
                        missing_cl.append("sandbox.filesystem.denyWrite:.agentteams")
                    if missing_cl:
                        lines.append(
                            f"  !  WARN .claude/settings.hooks.example.json is missing control-plane hardening: "
                            f"{', '.join(missing_cl)}"
                        )

    grant_expected = (
        brief.get("goose_tool_scoping") == "grant"
        or brief.get("write_policy") == "orchestrator-only"
    )
    lines.extend(_goose_recipe_grant_lines(root, brief, grant_expected=grant_expected))
    return lines, 0


def _ide_overlays(root: Path) -> tuple[list[str], int]:
    """Read-only multi-IDE overlay advisories (Positron, Codex, Claude)."""
    lines: list[str] = []

    # 1. Positron: warn if .positron/ exists without repo-root AGENTS.md
    positron_dir = root / ".positron"
    if positron_dir.is_dir() and not positron_dir.is_symlink():
        agents_md = root / "AGENTS.md"
        if not agents_md.is_file() or agents_md.is_symlink():
            lines.append(
                "  !  WARN .positron/ detected without repo-root AGENTS.md; add AGENTS.md so Positron "
                "workspace sessions receive project instructions."
            )

    # 2. Codex: warn if .codex/config.toml sets approval_policy = "never" or omits enabled_tools on [mcp_servers.*]
    codex_cfg = root / ".codex" / "config.toml"
    if codex_cfg.is_file() and not codex_cfg.is_symlink():
        text = codex_cfg.read_text(encoding="utf-8", errors="replace")
        if re.search(r'^\s*approval_policy\s*=\s*"never"', text, re.MULTILINE):
            lines.append(
                '  !  WARN .codex/config.toml sets approval_policy = "never"; use "on-request" to keep '
                "operator confirmation on Codex IDE/CLI actions."
            )
        if re.search(r"^\s*\[mcp_servers\.[^\]]+\]", text, re.MULTILINE) and "enabled_tools" not in text:
            lines.append(
                "  !  WARN .codex/config.toml defines [mcp_servers.*] without enabled_tools; add an explicit "
                "enabled_tools allowlist (least privilege)."
            )

    # 3. Claude IDE/Desktop: warn if .claude/ overlay exists without PreToolUse hook wiring
    claude_overlay = root / ".claude" / "mcp.agentteams.example.json"
    if claude_overlay.is_file() and not claude_overlay.is_symlink():
        hooks_dir = root / ".claude" / "hooks"
        gate_hook = hooks_dir / "constitutional-gate.py"
        if not (hooks_dir.is_dir() and gate_hook.is_file() and not gate_hook.is_symlink()):
            lines.append(
                "  !  WARN .claude/ IDE overlay present but .claude/hooks/constitutional-gate.py is missing; "
                "wire PreToolUse hooks in .claude/settings.json for Claude Code IDE confinement."
            )

    # 4. Claude coord confinement (R4): verify .claude/settings.json denies ~/.config/agentteams/keys/** & ~/.agentteams/bus/**
    claude_settings = root / ".claude" / "settings.json"
    if claude_settings.is_file() and not claude_settings.is_symlink():
        try:
            sdata = json.loads(claude_settings.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            sdata = None
        if isinstance(sdata, dict):
            hooks_blob = json.dumps(sdata.get("hooks") or {})
            if "agentteams.coord" in hooks_blob or "agentteams coord" in hooks_blob:
                from agentteams.cli.enable_coord import CLAUDE_COORD_DENY_RULES

                deny = (sdata.get("permissions") or {}).get("deny") if isinstance(sdata.get("permissions"), dict) else []
                deny_set = set(deny) if isinstance(deny, list) else set()
                missing = [r for r in CLAUDE_COORD_DENY_RULES if r not in deny_set]
                if missing:
                    lines.append(
                        f"  !  WARN .claude/settings.json enables agentteams.coord hooks but is missing {len(missing)} "
                        "keyring/bus permissions.deny rule(s); re-run `agentteams --enable-coord --project .`."
                    )

    return lines, 0


def _surface_version_drift(root: Path) -> tuple[list[str], int]:
    """Report agentteams_version drift across installed agent surfaces."""
    from agentteams.cli.all_surfaces_switch import surface_version_drift_lines

    return surface_version_drift_lines(root)


def _coord_and_toolchain(root: Path) -> tuple[list[str], int]:
    """Report .venv/toolchain.lock/build-log drift, coord MCP env vars, and hook portability."""
    from agentteams._doctor_coord import coord_and_toolchain_lines

    return coord_and_toolchain_lines(root)


def _wasm_runtime(root: Path) -> tuple[list[str], int]:
    """WARN when the installed wasmtime is older than the pinned version."""
    from agentteams._doctor_wasm import wasm_runtime_lines

    return wasm_runtime_lines(root)


def _sot_control_plane(root: Path) -> tuple[list[str], int]:
    """WARN on dual-descriptor divergence, CSV remediation-log drift, or plan-path contradictions."""
    from agentteams._doctor_sot import sot_control_plane_lines

    return sot_control_plane_lines(root)


def _shell_rc_advisories() -> tuple[list[str], int]:
    from agentteams.env_hygiene import audit_shell_rc_files

    findings = audit_shell_rc_files()
    if not findings:
        return ["  ✓  no plaintext API key exports found in ~/.zshrc or ~/.bashrc"], 0
    lines = [f"  ⚠  ADVISORY {f.file}:{f.line}: {f.message}" for f in findings]
    return lines, 0


def run_doctor(project: str | None, *, check_shell_rc: bool = False) -> int:
    """``--doctor``: print the cross-surface report for the project at *project* (else the working directory).

    Args:
        project: The ``--project`` value.
        check_shell_rc: Opt-in advisory scan of ``~/.zshrc`` and ``~/.bashrc`` for plaintext API keys.

    Returns:
        1 when any FAIL is reported, else 0.

    Raises:
        Nothing. A section that can't be read prints the error and counts as a FAIL.
    """
    root = Path(project or ".").resolve()
    brief = _brief(root)
    fails = 0
    print(f"agentteams doctor — {root}")
    sections = [("Rules projection", lambda: _rules(root, brief)), ("Memory index", lambda: (_indexes(root, brief), 0)),
                ("Copilot body limit", lambda: _body_limit(root)), ("Agent stubs", lambda: _agent_stubs(root)),
                ("Agents", lambda: (_agents(root), 0)),
                ("Shared AGENTS.md", lambda: (_shared_agents_md(root) + _orphan_fences(root), 0)),
                ("Instruction budgets", lambda: _instruction_budgets(root)),
                (".agents/ hygiene", lambda: _agents_dir_hygiene(root)),
                ("Backup stubs", lambda: _backup_stubs(root)),
                ("Hygiene rule ids", lambda: _hygiene_rule_ids(root)),
                ("Signing governance", lambda: _signing_governance(root)),
                ("Agentteams source", lambda: _agentteams_source(root)),
                ("Surface version drift", lambda: _surface_version_drift(root)),
                ("Coord & toolchain health", lambda: _coord_and_toolchain(root)),
                ("Control-plane SoT drift", lambda: _sot_control_plane(root)),
                ("WASM runtime", lambda: _wasm_runtime(root)),
                ("Constitutional gate", lambda: _constitutional_gate(root)),
                ("Agent runtime (model / effort)", lambda: _agent_runtime(root, brief)),
                ("Control-plane protection", lambda: (_control_plane_field(root, brief), 0)),
                ("Hardening regressions", lambda: _hardening_regressions(root, brief)),
                ("Android Studio", lambda: _android_studio(root)),
                ("IDE overlays", lambda: _ide_overlays(root))]
    if check_shell_rc:
        sections.append(("Shell RC plaintext API keys (advisory)", _shell_rc_advisories))
    for title, section in sections:
        try:
            lines, failed = section()
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            lines, failed = [f"  ✗  FAIL could not check: {exc}"], 1
        if lines:
            print(f"\n{title}")
            print("\n".join(lines))
        fails += failed
    print(f"\n{'✗' if fails else '✓'}  {fails} failure(s).")
    return 1 if fails else 0


__all__ = ["run_doctor"]
