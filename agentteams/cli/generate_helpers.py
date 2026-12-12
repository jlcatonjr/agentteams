"""Standalone helpers for the generate/update/check pipeline (CH-07 carve out of ``generate.py``).

Extracted to keep ``cli/generate.py`` under the CH-07 module-size ceiling. These are the
self-contained helpers ``_run_generate_inner`` calls (capability-key sweep, agent-privilege
config emit, enforcement-integrity verification, and bridge-target detection) plus the
``--check`` handler (:func:`_handle_check`). ``generate.py`` re-imports every name so its call
sites — and tests/redteam references that resolve them via ``cli.generate`` — keep working.

No import cycle: this module imports only lower-level modules (``emit``, ``cli.artifacts``,
``cli.render_pipeline``, ``integrity``), none of which import ``generate``.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from agentteams import emit
from agentteams.cli.artifacts import (
    _write_agent_privilege_config,
    _write_management_authority_config,
)
from agentteams.cli.frozen_render import exempt_frozen
from agentteams.cli.render_pipeline import _build_final_rendered, _make_content_matches

_SCRIPT_DIR = Path(__file__).resolve().parents[2]
TEMPLATES_DIR = _SCRIPT_DIR / "agentteams" / "templates"


def _framework_conformance_enabled(manifest: dict) -> bool:
    """Decide whether to emit the framework-watch ≤24h standard-conformance-check section.

    An explicit brief field ``framework_conformance_check`` (carried into the manifest as a bool)
    overrides in either direction. When absent, default **on** for teams that maintain framework
    adapters — a component with slug ``framework-adapters`` (the ``@framework-adapters-expert`` role)
    — and off otherwise, since only adapter-bearing teams have anything to keep conformant.
    """
    explicit = manifest.get("framework_conformance_check")
    if isinstance(explicit, bool):
        return explicit
    return any(c.get("slug") == "framework-adapters" for c in manifest.get("components", []))


def _sweep_capability_key(
    output_dir: Path, result: emit.EmitResult, *, dry_run: bool
) -> None:
    """Migrate a superseded capability key across the WHOLE agents directory.

    ``_merge_front_matter`` migrates the key for files the render produced. That misses every
    agent file written by another path — the ``--bridge-refresh`` subagent stubs above all.

    Measured 2026-08-06 by rehearsing a fleet update against an isolated copy of a real
    downstream repository: 27 of 31 agents migrated and 4 did not. All four were bridge-written,
    and ``team-builder`` — holding Bash, Write and Edit — was among them. **A partial migration
    is worse than a visible failure**, because the run reports success and the operator believes
    the grant is now enforced.

    Called from BOTH emit call sites. The first implementation was wired to the fresh-generation
    path only, so ``--update --merge`` — the command an actual fleet sweep uses — did not run it.
    That is the same one-of-two-paths shape as the defect it fixes.

    Args:
        output_dir: The generated team's agents directory.
        result: The emit result; the sweep runs only on success.
        dry_run: Report without writing.
    """
    if not result.success:
        return
    from agentteams.front_matter_reconcile import migrate_capability_key

    migrated = migrate_capability_key(output_dir, dry_run=dry_run)
    if not migrated:
        return
    verb = "would migrate" if dry_run else "migrated"
    print(f"\n  Capability key: {verb} {len(migrated)} file(s) from a key this framework's "
          f"runtime ignores:")
    for m in migrated[:10]:
        print(f"     {m.rel_path}: {m.old_key} -> {m.new_key}")
    if len(migrated) > 10:
        print(f"     ... and {len(migrated) - 10} more")


def _warn_sandbox_deny_path_mismatch(manifest: dict, output_dir: Path) -> None:
    """Warn when an emitted sandbox write-denies a switch path this team does not use.

    The sandbox ``denyWrite`` / Seatbelt control plane names the switch at the framework's
    DEFAULT agents dir (``_sandbox_emit.protected_write_paths``), because the adapter emitting it
    never sees ``--output``. A team written anywhere else keeps its switch elsewhere: it is then
    unprotected, and on Linux the dangling deny path stops bwrap initializing the sandbox
    (@security condition, 2026-09-30). Only reported, never adjusted: the operator either uses
    the default dir or edits the deny path when merging the example into their settings.

    Args:
        manifest: The team manifest (``framework``, ``host_features``).
        output_dir: The team's agents dir.
    """
    from agentteams.frameworks._linux_sandbox_emit import _sandbox_confinement_requested
    from agentteams.frameworks._sandbox_emit import (
        _AGENT_PRIVILEGE_SWITCH,
        governed_roster_paths,
        protected_write_paths,
    )

    framework = manifest.get("framework") or ""
    # Gate on a REAL sandbox request: the stub predicate is now true for every team that carries
    # the switch, and a cooperative team must not be told a sandbox protects these paths.
    if framework not in _AGENT_PRIVILEGE_SWITCH or not _sandbox_confinement_requested(manifest):
        return
    sub = tuple(Path(_AGENT_PRIVILEGE_SWITCH[framework]).parts[:2])  # e.g. (".claude", "agents")
    if tuple(output_dir.parts[-2:]) == sub:
        return
    prefix = "/".join(sub) + "/"
    moved = [p for p in (*protected_write_paths(framework), *governed_roster_paths(framework))
             if p.startswith(prefix)]
    bullets = "".join(f"\n       - {p}  ->  {output_dir / p[len(prefix):]}" for p in moved)
    print(
        f"  !  {framework}:sandbox protects these control-plane paths at the DEFAULT agents dir "
        f"{prefix} (relative to the project root), but this team writes them under {output_dir}:"
        f"{bullets}\n"
        f"     (the enforce_decision_signing switch, the verify-key store and the approver/manager "
        f"rosters). They are not protected there, and on Linux a missing deny path stops the "
        f"sandbox starting. The ancestor-rename (F-4) deny of the whole {sub[0]}/ dir and the "
        f"launcher assume the same layout. Use the default agents dir, or fix the deny paths "
        f"when merging the sandbox block.",
        file=sys.stderr,
    )


def _warn_claude_team_unsandboxed(manifest: dict, output_dir: Path) -> bool:
    """rc8: advise when a confined/exclusive Claude team has no enabled sandbox merged live.

    The emitted block lives in ``settings.hooks.example.json`` and never takes effect until the
    operator merges it into ``.claude/settings.json``. Read-only; never echoes settings content.

    Args:
        manifest: The team manifest.
        output_dir: The team's agents dir (the live settings sit at ``<output_dir>/../settings.json``).

    Returns:
        True iff the advisory was printed.
    """
    from agentteams.frameworks.claude import _sandbox_feature_enabled

    if manifest.get("framework") != "claude" or not _sandbox_feature_enabled(manifest):
        return False
    try:
        data = json.loads((output_dir.parent / "settings.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    sandbox = data.get("sandbox") if isinstance(data, dict) else None
    if isinstance(sandbox, dict) and sandbox.get("enabled") is True:
        return False
    print("  NOTE: this Claude team requests confinement, but no enabled sandbox block is merged into "
          ".claude/settings.json, so it runs UNCONFINED. Merge the sandbox block from "
          ".claude/settings.hooks.example.json (operator step; agentteams never edits settings.json).",
          file=sys.stderr)
    return True


def _warn_live_sandbox_fails_open(manifest: dict, output_dir: Path) -> bool:
    """Warn when the merged Claude ``settings.json`` sandbox lacks ``failIfUnavailable``.

    A ``sandbox`` block with ``enabled: true`` but no ``failIfUnavailable: true`` fails OPEN:
    when Claude Code cannot start its sandbox (measured on Linux with ``socat`` missing) it runs
    every command unsandboxed. agentteams never edits the operator's ``settings.json``, and blocks
    merged before 2026-09-30 lack the key, so ``--update`` names the one-line fix instead. Read-only
    and informational; silent on native Windows, where the emitted block is advisory and the key
    would stop Claude Code starting.

    Args:
        manifest: The team manifest (``framework``).
        output_dir: The team's agents dir; the merged settings sit beside the emitted example,
            at ``<output_dir>/../settings.json`` (``.claude/settings.json`` by default).

    Returns:
        True iff the notice was printed.
    """
    from agentteams.frameworks._sandbox_emit import _sandbox_fails_closed_on

    if manifest.get("framework") != "claude" or not _sandbox_fails_closed_on():
        return False
    live = output_dir.parent / "settings.json"
    try:
        data = json.loads(live.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    sandbox = data.get("sandbox") if isinstance(data, dict) else None
    if not (isinstance(sandbox, dict) and sandbox.get("enabled") is True):
        return False
    if sandbox.get("failIfUnavailable") is True:
        return False
    print(
        f"  !  {output_dir.parent.name}/{live.name}: the merged sandbox block has no "
        "\"failIfUnavailable\": true, so it FAILS "
        "OPEN — if Claude Code cannot start its sandbox (e.g. bwrap or socat missing on Linux) "
        "it runs every command UNSANDBOXED. Fix: add \"failIfUnavailable\": true to the "
        "\"sandbox\" object (or re-merge the sandbox block from settings.hooks.example.json).",
        file=sys.stderr,
    )
    return True


def _warn_legacy_signing_keys(manifest: dict) -> bool:
    """Advise when a sandbox is emitted and legacy private keys sit on THIS host (F-1).

    Host-local and informational only: the build host may not be the host that runs the team.
    The emitted sandboxes deny the legacy files by exact path transitionally, but only the ones
    present at generation; the durable fix is moving them into the read-denied key directory.

    Args:
        manifest: The team manifest (sandbox request gates the notice).

    Returns:
        True iff the notice was printed.
    """
    from agentteams.frameworks._goose_sandbox_emit import _goose_sandbox_feature_enabled
    from agentteams.frameworks._sandbox_emit import (
        SIGNING_KEY_DIR,
        _sandbox_feature_enabled,
        legacy_signing_key_files,
    )

    if not (_sandbox_feature_enabled(manifest) or _goose_sandbox_feature_enabled(manifest)):
        return False
    legacy = legacy_signing_key_files()
    if not legacy:
        return False
    print(
        f"  !  {len(legacy)} private key file(s) in the pre-F-1 location on this host "
        f"({', '.join(legacy)}). The emitted sandbox denies them by exact path for now; move them "
        f"into the read-denied {SIGNING_KEY_DIR} with the operator helper "
        "references/authorized-verify-keys/provision-operator-signing-key.sh --migrate from the "
        "agentteams source repository (it is not emitted into your project).",
        file=sys.stderr,
    )
    return True


def _live_claude_sandbox(project_root: Path) -> tuple[Path, list[str]] | None:
    """Return ``(settings path, denyWrite entries)`` of the merged, enabled Claude sandbox, or None."""
    live = project_root / ".claude" / "settings.json"
    try:
        data = json.loads(live.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sandbox = data.get("sandbox") if isinstance(data, dict) else None
    if not (isinstance(sandbox, dict) and sandbox.get("enabled") is True):
        return None
    fs = sandbox.get("filesystem")
    deny = fs.get("denyWrite") if isinstance(fs, dict) else None
    return live, [d for d in deny if isinstance(d, str) and d] if isinstance(deny, list) else []


def live_excluded_commands_warning(project_root: Path) -> str | None:
    """Return a HIGH-severity warning when the live Claude settings use ``sandbox.excludedCommands``.

    Measured on Claude Code 2.1.251 (SECURITY.md, "Claude Code sandbox.excludedCommands is not a
    safe boundary"): an excluded command still runs UNSANDBOXED when an environment assignment is
    prefixed (``LD_PRELOAD=… <excluded command>``, ``PYTHONPATH=… <excluded command>``), so every
    entry is an escape from the sandbox for anything that can choose the prefix. agentteams never
    emits the key. Output-only: the entries themselves are not echoed (the live file may hold
    secrets); only their count.

    Args:
        project_root: The project root holding ``.claude/settings.json``.

    Returns:
        The warning text, or None when the key is absent or empty.
    """
    live = project_root / ".claude" / "settings.json"
    try:
        data = json.loads(live.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    sandbox = data.get("sandbox") if isinstance(data, dict) else None
    excluded = sandbox.get("excludedCommands") if isinstance(sandbox, dict) else None
    if not excluded:
        return None
    count = len(excluded) if isinstance(excluded, list) else 1
    return (
        f"WARNING (HIGH): {live} sets sandbox.excludedCommands ({count} entr"
        f"{'y' if count == 1 else 'ies'}). Measured on Claude Code 2.1.251: an excluded command "
        "prefixed with an environment assignment (e.g. LD_PRELOAD=... or PYTHONPATH=... before "
        "it) still runs OUTSIDE the sandbox with that variable set, so each entry is a sandbox "
        "escape. Remove sandbox.excludedCommands (see SECURITY.md)."
    )


def _warn_live_sandbox_excluded_commands(project_root: Path) -> bool:
    """Print :func:`live_excluded_commands_warning` to stderr when it applies.

    Args:
        project_root: The project root holding ``.claude/settings.json``.

    Returns:
        True iff the warning was printed.
    """
    warning = live_excluded_commands_warning(project_root)
    if warning is None:
        return False
    print(f"  !  {warning}", file=sys.stderr)
    return True


def _deny_entry_path(project_root: Path, entry: str) -> Path:
    """Resolve a ``denyWrite`` entry the way the emitted block writes them (``~``, absolute, relative)."""
    path = Path(entry).expanduser()
    return path if path.is_absolute() else project_root / entry


def _warn_live_sandbox_deny_paths_missing(project_root: Path) -> list[str]:
    """Name each ``denyWrite`` entry of the merged ``.claude/settings.json`` that no longer exists.

    On Linux Claude Code's bwrap cannot start with a missing deny path, so EVERY sandboxed command
    fails (M1) — e.g. after a sibling team named in ``denyWrite`` was deleted. Read-only and
    informational; runs on every generate/``--update``/``--check`` of any framework.

    Args:
        project_root: The project root holding ``.claude/settings.json``.

    Returns:
        The missing entries (empty when there is no enabled merged sandbox).
    """
    live = _live_claude_sandbox(project_root)
    if live is None:
        return []
    settings, entries = live
    missing = [e for e in entries if not _deny_entry_path(project_root, e).exists()]
    for entry in missing:
        print(
            f"  !  {settings}: sandbox.filesystem.denyWrite names {entry!r}, which does not exist. "
            "On Linux Claude Code's bwrap then fails EVERY sandboxed command (\"Can't mkdir ... Not "
            f"a directory\"). Fix: remove {entry!r} from denyWrite in {settings} (remove an entry "
            "BEFORE deleting the team it protects).",
            file=sys.stderr,
        )
    return missing


def _warn_sibling_teams_under_claude_sandbox(
    manifest: dict, project_root: Path, output_dir: Path, present: tuple[str, ...]
) -> list[str]:
    """Name each sibling team dir the merged Claude ``denyWrite`` lacks (generalises the goose warning).

    The emitted block names only the sibling teams present at ITS generation, so a codex, copilot or
    goose team created after the block was merged stays Bash-writable (and renameable) from a
    Claude-sandboxed process until the operator re-merges. Counts the team this run generates
    into its default dir as present. Read-only and informational.

    Args:
        manifest: The team manifest (``framework``).
        project_root: The project root holding ``.claude/settings.json``.
        output_dir: This run's agents dir.
        present: :func:`present_sibling_deny_dirs` of ``project_root``.

    Returns:
        The lacking deny dirs (empty when there is no enabled merged sandbox).
    """
    from agentteams.frameworks._sandbox_emit import (
        SIBLING_DENY_DIRS,
        TEAM_KEY_BY_FRAMEWORK,
        team_agents_dir,
    )

    live = _live_claude_sandbox(project_root)
    if live is None:
        return []
    settings, entries = live
    expected = set(present)
    team = TEAM_KEY_BY_FRAMEWORK.get(manifest.get("framework") or "")
    if team in SIBLING_DENY_DIRS and output_dir.resolve() == (project_root / team_agents_dir(team)).resolve():
        expected.add(SIBLING_DENY_DIRS[team])
    have = {_deny_entry_path(project_root, e).resolve() for e in entries}
    lacking = sorted(d for d in expected if (project_root / d).resolve() not in have)
    if lacking:
        print(
            f"  !  {settings}: this project holds agentteams team dir(s) {', '.join(lacking)} that the "
            "merged sandbox denyWrite does not name, so their switch, verify-key store and rosters "
            "stay writable (and renameable) from Claude-sandboxed Bash. Fix: add "
            f"{json.dumps(lacking)} to sandbox.filesystem.denyWrite once the dir exists (or re-merge "
            "the block from a regenerated claude team's settings.hooks.example.json).",
            file=sys.stderr,
        )
    return lacking


def _advise_protect_prompt_roots(manifest: dict, project_root: Path, present: tuple[str, ...]) -> bool:
    """Print a one-line advisory recommending ``protect_prompt_roots`` (follow-up #8 phase 2).

    Fires when a Claude sandbox is on (this claude run emits one, or a merged one is live), the
    brief has not opted in, and a non-Claude agentteams team exists in the project.

    Args:
        manifest: The team manifest.
        project_root: The project root.
        present: :func:`present_sibling_deny_dirs` of ``project_root`` (the non-Claude teams).

    Returns:
        Whether the advisory was printed.
    """
    from agentteams.frameworks._prompt_root_protect import prompt_roots_enabled
    from agentteams.frameworks._sandbox_emit import _sandbox_feature_enabled

    framework = manifest.get("framework") or ""
    non_claude = bool(present) or framework not in ("", "claude")
    sandbox_on = (framework == "claude" and _sandbox_feature_enabled(manifest)) or (
        _live_claude_sandbox(project_root) is not None)
    if prompt_roots_enabled(manifest) or not (sandbox_on and non_claude):
        return False
    print("  ·  Advisory: a Claude sandbox is on and this project holds a non-Claude agent team; set "
          "\"protect_prompt_roots\": true in the brief to write-protect the prompt roots those "
          "harnesses read (opt-in; it also blocks in-sandbox authoring of them).", file=sys.stderr)
    return True


def _advise_codex_projection_outside_session(
    manifest: dict, project_root: Path, present: tuple[str, ...]
) -> bool:
    """Cond 14: once an interop ``.codex`` team is present, the Claude block denies ``.codex`` whole.

    Args:
        manifest: The team manifest.
        project_root: The project root.
        present: :func:`present_sibling_deny_dirs` of ``project_root``.

    Returns:
        Whether the advisory was printed (a Claude sandbox is on and ``.codex/agents`` carries an
        ``origin: "interop"`` marker).
    """
    from agentteams.frameworks._sandbox_emit import _sandbox_feature_enabled
    from agentteams.projection_marker import (
        INTEROP_ORIGIN,
        codex_session_advisory,
        existing_marker_origin,
    )

    if ".codex" not in present:
        return False
    sandbox_on = (manifest.get("framework") == "claude" and _sandbox_feature_enabled(manifest)) or (
        _live_claude_sandbox(project_root) is not None)
    if not sandbox_on or existing_marker_origin(project_root / ".codex" / "agents") != INTEROP_ORIGIN:
        return False
    print(f"  ·  Advisory: {codex_session_advisory(project_root)}", file=sys.stderr)
    return True


def _apply_sibling_team_denies(manifest: dict, project_root: Path, output_dir: Path) -> tuple[str, ...]:
    """Compute the present sibling team dirs onto the manifest (transient) and print the advisories.

    Where generation sets the transient ``SIBLING_DENY_DIRS_KEY`` (pinned-sync projection sets it in
    ``multi_sync._projected_privilege_manifest``): any input-supplied value is discarded first, and the computed tuple
    is what the Claude block's ``denyWrite`` and the goose Seatbelt ``.github`` ancestor literals read. Runs on every
    generate/update/heal/``--check``.

    Args:
        manifest: The team manifest (mutated: the transient key).
        project_root: The project root.
        output_dir: This run's agents dir.

    Returns:
        The present sibling deny dirs.
    """
    from agentteams.frameworks._sandbox_emit import (
        SIBLING_DENY_DIRS_KEY,
        TEAM_KEY_BY_FRAMEWORK,
        present_sibling_deny_dirs,
        team_agents_dir,
    )

    manifest.pop(SIBLING_DENY_DIRS_KEY, None)
    # `project_root` is the pre-normalisation --output: when it names the agents dir itself
    # (`--output <p>/.claude/agents`), strip the framework's default sub-path. Any other layout
    # keeps the given path, where no sibling is found: nothing is denied (safe under M1).
    team = TEAM_KEY_BY_FRAMEWORK.get(manifest.get("framework") or "")
    sub = team_agents_dir(team) if team else ""
    if sub and project_root.resolve() == output_dir.resolve() and output_dir.as_posix().endswith("/" + sub):
        project_root = output_dir.parents[sub.count("/")]
        from agentteams.frameworks._write_roots import PROJECT_ROOT_KEY

        # #8 phase 2: prompt-root presence and the RENDER-TIME write-root ban re-check use the real
        # project root. write_root_policy.enforce() already ran (generate.py) against the agents dir;
        # every case was checked by @security to be no weaker (stricter for absolute <p>/... roots).
        if isinstance(manifest.get(PROJECT_ROOT_KEY), Path):
            manifest[PROJECT_ROOT_KEY] = project_root.resolve()
    present = present_sibling_deny_dirs(project_root)
    manifest[SIBLING_DENY_DIRS_KEY] = present
    _warn_live_sandbox_deny_paths_missing(project_root)
    _warn_live_sandbox_excluded_commands(project_root)
    # rc8: on every generate/--update/--dry-run/--check (was real writes only): read-only notices.
    _warn_live_sandbox_fails_open(manifest, output_dir)
    _warn_claude_team_unsandboxed(manifest, output_dir)
    _warn_sibling_teams_under_claude_sandbox(manifest, project_root, output_dir, present)
    _advise_protect_prompt_roots(manifest, project_root, present)
    _advise_codex_projection_outside_session(manifest, project_root, present)
    from agentteams.frameworks._claude_wiring_check import print_gate_inactive_note
    from agentteams.prompt_roots import print_prompt_root_warnings
    from agentteams.team_dir_advisories import print_team_dir_advisories
    print_team_dir_advisories(project_root)  # #11: planted markers, Codex config keys (detection)
    print_prompt_root_warnings(project_root)  # #8: prompt-root changes since last build (detection)
    print_gate_inactive_note(manifest, project_root)  # the gate runs only once merged into settings.json
    return present


def _emit_agent_privilege_config(manifest: dict, output_dir: Path) -> None:
    """Write ``references/agent-privilege.json`` and print the enforce-signing notice.

    Emitted on every real generate/update so the strict agent-privilege switch is explicit
    in the team. When the switch resolves ON (the default), a notice names the opt-out — the
    "default on at update, notify after, opportunity to switch off" contract. This team's interop
    projections (``signing_switch.sync_projected_switches``) are brought into line too.

    Args:
        manifest: The team manifest (carries ``enforce_decision_signing``).
        output_dir: The team root.
    """
    from agentteams.cli.artifacts import AGENT_PRIVILEGE_REL_PATH
    from agentteams.signing_switch import KEPT_PREFIX, sync_projected_switches

    try:
        path = _write_agent_privilege_config(manifest, output_dir)
    except OSError as exc:
        print(f"  !  {KEPT_PREFIX}: agent-privilege config write failed: {exc}", file=sys.stderr)
        path = None  # the sandbox warnings below still apply (3b: never skipped by a failed write)
    _warn_legacy_signing_keys(manifest)
    if path is None:
        return
    for line in sync_projected_switches(output_dir):
        print(line)  # this team's interop projections (.codex/agents, ...) track its on-disk switch
    _warn_sandbox_deny_path_mismatch(manifest, output_dir)
    if manifest.get("enforce_decision_signing"):
        print(
            "  ⚖  Strict agent-privilege enforcement (enforce_decision_signing) is ON for this team — an "
            "unsigned authorizing security-decision row will be refused (fail-closed). NOTE: this also applies "
            "to any EXISTING unsigned PASS / HALT-RETRACTED rows already in this workspace's decisions log — "
            "they will stop clearing until the log can carry signed rows (migrate it with `agentteams "
            "--migrate-decision-log --output <team dir> --yes`, then sign them with `--sign-decision`), or "
            "set AGENTTEAMS_DECISION_SIGNING_KEY. To turn enforcement off, set "
            f"\"enforce_decision_signing\": false in the brief and re-run --update. "
            f"Switch: {AGENT_PRIVILEGE_REL_PATH}"
        )
    else:
        print(
            "  ℹ  Strict agent-privilege enforcement (enforce_decision_signing) is OFF for "
            f"this team (legacy behavior). Switch: {AGENT_PRIVILEGE_REL_PATH}"
        )


def _emit_management_authority_config(manifest: dict, output_dir: Path) -> None:
    """Write ``references/management-authority.json`` (+ roster + ledger stub) and print a notice.

    Mirrors :func:`_emit_agent_privilege_config`: a best-effort, manifest-gated emit that is
    byte-identical-when-off. :func:`_write_management_authority_config` writes NOTHING unless the
    manifest declares management authority (``authorized_managers`` non-empty OR
    ``is_management_repo`` true), so a team that predates the feature is untouched and no notice
    is printed. When it does emit, a notice names the roster and (when written) the ledger stub.

    Args:
        manifest: The team manifest (carries ``is_management_repo`` / ``authorized_managers``).
        output_dir: The team root.
    """
    from agentteams.cli import management_directives as _md
    from agentteams.cli.artifacts import MANAGEMENT_AUTHORITY_REL_PATH

    try:
        path = _write_management_authority_config(output_dir, manifest)
    except OSError as exc:
        print(f"  !  management-authority config write failed: {exc}", file=sys.stderr)
        return
    if path is None:
        return
    authorized = manifest.get("authorized_managers") or []
    if authorized:
        print(
            "  ⚖  Management-repository endowment is ON for this team: "
            f"{len(authorized)} authorized manager team(s). Roster: {_md.AUTHORIZED_MANAGERS_REL}; "
            f"signed-directive ledger: {_md.MGMT_DIRECTIVES_LOG_REL}. Switch: "
            f"{MANAGEMENT_AUTHORITY_REL_PATH}"
        )
    else:
        print(
            "  ℹ  This team is marked a management repository (is_management_repo) with no "
            f"authorized managers yet. Switch: {MANAGEMENT_AUTHORITY_REL_PATH}"
        )


def _emit_privilege_artifacts(manifest: dict, output_dir: Path) -> None:
    """The ONE privilege-artifact emit used by every generate/update path (heal, update, generate).

    Writes the switch and the management-authority config, then the comment-only control-plane
    stubs (write-if-absent, never overwrite; PR-D) that make every launcher/Seatbelt entry exist.
    One wrapper, so a new artifact cannot be wired into one path and missed in another.

    Args:
        manifest: The team manifest.
        output_dir: The team root.
    """
    from agentteams.control_plane_io import write_control_plane_stubs

    _emit_agent_privilege_config(manifest, output_dir)
    _emit_management_authority_config(manifest, output_dir)
    from agentteams.frameworks.wasm import lock_wasm_team  # P08: the WASM team's control-plane lock (else no-op)
    lock_wasm_team(manifest, output_dir)
    try:
        created = write_control_plane_stubs(output_dir, manifest.get("framework") or "", manifest)
    except OSError as exc:
        print(f"  !  control-plane roster stub write failed: {exc}", file=sys.stderr)
        return
    if created:
        print(f"  ✓  Created comment-only control-plane stubs: {', '.join(p.name for p in created)}")


def _preflight_sandboxed_write(args: argparse.Namespace, output_dir: Path) -> int | None:
    """Refuse a writing run BEFORE any write when the team dir is write-denied (3b, PR-D).

    In a sandboxed session the team dir is read-only (Claude: ``.claude`` denyWrite; launcher:
    ro-binds; Seatbelt: control-plane denies), so an ``--update`` would fail file by file and leave
    a partial tree. Probing first turns that into one clean refusal. ``--dry-run`` only reports.

    Args:
        args: The parsed CLI namespace (``check``, ``dry_run``).
        output_dir: The team's agents dir.

    Returns:
        2 to refuse, or None to continue.
    """
    from agentteams.control_plane_io import probe_team_write_denied

    if getattr(args, "check", False):
        return None
    denied = probe_team_write_denied(output_dir)
    if denied is None:
        return None
    path, exc = denied
    msg = (f"the team dir ({path}) is write-denied ({exc.strerror or exc}), probably because this "
           "is a sandboxed session (.claude is denyWrite, F-4). Run agentteams from an "
           "unsandboxed operator shell.")
    if getattr(args, "dry_run", False):
        print(f"  !  --dry-run: a real run would be refused: {msg}", file=sys.stderr)
        return None
    print(f"Error: refusing before writing anything: {msg}", file=sys.stderr)
    return 2


# Structured AGENTTEAMS-BRIDGE fence (mirrors bridge._FENCE_BEGIN_RE, defined locally to
# avoid importing bridge.py → canonical.py → jsonschema on the --update path). The full
# HTML-comment structure (with region + v=N) cannot match backtick-quoted Rule-14 prose,
# which is why a substring check must NOT be used here (D3).
_BRIDGE_FENCE_BEGIN_RE = re.compile(
    r"<!--\s*AGENTTEAMS-BRIDGE:BEGIN\s+[A-Za-z0-9_-]+\s+v=\d+\s*-->"
)


def _verify_enforcement_integrity() -> list:
    """Return integrity findings for the agentteams SOURCE tree's enforcement modules (R5/D5).

    Runs against the running tool's own source root (where ``references/enforcement-integrity.json``
    and ``agentteams/`` live), NOT the ``--check`` target — an installed/consumer checkout has no
    manifest, so :func:`integrity.verify` returns ``[]`` there (a natural no-op; this exercises
    only in the agentteams dev checkout / ``--self``). Git-independent by design: it compares files
    to the manifest, never to ``git status``. A present-but-unreadable manifest is itself a
    finding-worthy state (an enforcement control that cannot be verified), surfaced as one.
    """
    import agentteams as _at
    from agentteams import integrity

    source_root = Path(_at.__file__).resolve().parent.parent
    try:
        return integrity.verify(source_root)
    except RuntimeError:
        return [
            integrity.IntegrityFinding(
                rel_path=integrity.MANIFEST_REL_PATH, expected="", actual="", reason="unreadable"
            )
        ]


def _bridge_entry_files(project_root: Path, framework_id: str) -> list[Path]:
    """Framework ENTRY files a bridge marks — never agent bodies (D3).

    Scanning agent bodies is exactly what produces the false positive: the string
    ``AGENTTEAMS-BRIDGE:BEGIN`` appears backtick-quoted in constitutional Rule 14 prose
    inside a NATIVE orchestrator. Only these entry files are legitimate bridge-marker homes.
    """
    if framework_id == "claude":
        cdir = project_root / ".claude"
        return [
            project_root / "CLAUDE.md",
            cdir / "README.md",
            cdir / "agent-team.md",
            cdir / "quickstart-snippet.md",
        ]
    if framework_id in ("copilot-vscode", "copilot-cli"):
        return [
            project_root / ".github" / "copilot-instructions.md",
            project_root / ".github" / "agents" / "bridge-orchestrator.agent.md",
        ]
    if framework_id == "goose":
        return [
            project_root / "AGENTS.md",
            project_root / ".goosehints",
            project_root / ".goose" / "README.md",
        ]
    return []


#: The native agents directory of each framework, relative to its project root.
_NATIVE_AGENTS_SUBPATHS: dict[str, tuple[str, str]] = {
    "claude": (".claude", "agents"),
    "goose": (".goose", "recipes"),
    "copilot-vscode": (".github", "agents"),
    "copilot-cli": (".github", "agents"),
}


def _bridge_gate_roots(project_root: Path, output_dir: Path, framework_id: str) -> list[Path]:
    """Project roots the D3 bridge gate must inspect for this run.

    ``project_root`` is whatever ``--output`` named. Passing the agents directory itself
    (``--output <project>/.claude/agents``) made it that directory, so the gate looked for
    ``.claude/agents/references/bridges/`` and never fired: the same bridge target was gated or
    not depending only on how ``--output`` was spelled. Found 2026-09-30 while reproducing the
    researchteam mixed-target report. When the write target is the framework's native agents
    directory, its grandparent is the real project root and is checked too — for the per-target
    bridge MANIFEST only (see :func:`_bridge_gate_refusal`). The entry-file fence signal is not
    framework-exclusive there: a copilot-cli bridge fences `.github/copilot-instructions.md`, which
    is also a copilot-vscode entry file, so applying it at the real root would refuse a canonical
    copilot-vscode update (fleet's `--output <ws>/.github/agents`).
    """
    roots = [project_root]
    sub = _NATIVE_AGENTS_SUBPATHS.get(framework_id)
    if sub and tuple(output_dir.parts[-2:]) == sub:
        real_root = output_dir.parent.parent
        if real_root != project_root:
            roots.append(real_root)
    return roots


def _bridge_gate_before_render(args: argparse.Namespace, project_root: Path, output_dir: Path,
                               framework_id: str) -> int | None:
    """D3: refuse ``--update`` on a bridge (1) before the render, so it doesn't read as a render failure.
    ``--reconcile-front-matter`` stays exempt: it returned before the gate when the gate ran after the render."""
    if not args.update or getattr(args, "reconcile_front_matter", False):
        return None
    refusal = _bridge_gate_refusal(project_root, output_dir, framework_id)
    if refusal and not getattr(args, "materialize_native", False):
        sys.stdout.flush()  # in order with the stdout banner
        print(refusal, file=sys.stderr)
        return 1
    return None


def _update_target_is_bridge(
    project_root: Path, framework_id: str, *, manifest_only: bool = False
) -> bool:
    """True when the ``--update`` target is a BRIDGE to a canonical framework (D3).

    Detected ONLY by positive, structured, per-target signals:

    * a bridge manifest for a pair whose TARGET is this framework —
      ``references/bridges/<source>-to-<framework_id>/bridge-manifest.json`` (a
      ``<framework_id>-to-*`` manifest means this framework is the canonical SOURCE, NOT a
      bridge, so the ``-to-{framework_id}`` suffix match is load-bearing);
    * the structured ``AGENTTEAMS-BRIDGE`` HTML-comment fence (:data:`bridge._FENCE_BEGIN_RE`,
      which cannot match backtick-quoted Rule-14 prose) in one of this framework's ENTRY files.

    NEVER a substring scan of agent bodies, and NEVER absent-build-log (a first-generation
    native team also has no build-log, and must not be misclassified as a bridge).

    ``manifest_only`` restricts detection to the per-target bridge manifest (the one signal that
    names its target framework unambiguously).
    """
    bridges = project_root / "references" / "bridges"
    if bridges.is_dir():
        for pair in bridges.iterdir():
            if (
                pair.is_dir()
                and pair.name.endswith(f"-to-{framework_id}")
                and (pair / "bridge-manifest.json").exists()
            ):
                return True
    if manifest_only:
        return False
    for entry in _bridge_entry_files(project_root, framework_id):
        try:
            if entry.is_file() and _BRIDGE_FENCE_BEGIN_RE.search(
                entry.read_text(encoding="utf-8", errors="ignore")
            ):
                return True
        except OSError:
            continue
    return False


def _bridge_gate_refusal(project_root: Path, output_dir: Path, framework_id: str) -> str | None:
    """The D3 ``--update`` bridge-gate refusal text, or ``None`` when the target is not a bridge.

    An ``--update`` against a BRIDGE target would silently materialize a full native team (the
    missing build-log makes the structural diff treat every file as an addition), so the caller
    fails closed on a positively detected bridge unless the operator passes
    ``--materialize-native``.

    A MIXED target, where a native team with its own build-log already lives inside the bridge,
    gets different advice. ``--bridge-merge`` never touches those native files, so pointing at it
    sent operators down a route that cannot refresh what they asked to refresh (researchteam,
    2026-09-30). For them ``--materialize-native`` with ``--merge`` is a drift-aware merge against
    the existing build-log.

    Args:
        project_root: The root ``--output`` named (see :func:`_bridge_gate_roots`).
        output_dir: The resolved agents directory this run writes.
        framework_id: The target framework.

    Returns:
        The refusal message, or ``None`` when no bridge signal is present.
    """
    if not any(
        _update_target_is_bridge(root, framework_id, manifest_only=root != project_root)
        for root in _bridge_gate_roots(project_root, output_dir, framework_id)
    ):
        return None
    native_log = output_dir / "references" / "build-log.json"
    if native_log.is_file():
        return (
            f"Error: the --update target is a BRIDGE to a canonical framework that ALSO holds a "
            f"native {framework_id!r} team ({native_log} present). --bridge-merge refreshes only "
            f"the bridge and never touches these native files. Re-run with --materialize-native to "
            f"update the native team in place: with --merge this is a drift-aware merge against its "
            f"existing build-log, not a from-scratch materialization."
        )
    return (
        f"Error: the --update target is a BRIDGE to a canonical framework "
        f"(structured AGENTTEAMS-BRIDGE marker / references/bridges/*-to-{framework_id}/"
        f"bridge-manifest.json present). Proceeding would materialize a full NATIVE "
        f"{framework_id!r} team over the bridge (every file read as an addition). "
        f"Re-run with --bridge-merge to refresh the BRIDGE (safe, content-preserving), "
        f"or with --materialize-native to intentionally generate a native team here."
    )


def _handle_check(
    args: argparse.Namespace,
    output_dir: Path,
    manifest: dict,
    adapter,
    project_name: str,
) -> int:
    """Step 4c: --check — content drift + structural diff + enforcement-integrity, no write.

    Returns the process exit code (1 when any drift/structural/integrity change is present,
    else 0). Carved from _run_generate_inner (CH-07); also WARNs on loadable backup stubs (IM item 01).
    """
    from agentteams import backup, drift
    backup.warn_runtime_backups(output_dir)  # IM item 01: a loadable backup shadows a live agent (warn-first)
    try:  # content drift (template hash comparison)
        dreport = drift.detect_drift(output_dir, TEMPLATES_DIR)
    except FileNotFoundError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    # Structural diff (team composition comparison)
    sdreport = None
    try:
        old_log = drift.load_build_log(output_dir)
        if not drift.is_interop_marker(old_log):  # a projection marker is no native baseline
            sdreport = drift.compute_structural_diff(old_log, manifest, TEMPLATES_DIR)
    except FileNotFoundError:
        sdreport = None  # no build-log — structural diff not available
    exempt_frozen(manifest, output_dir, dreport, sdreport)  # a frozen file is never written (baseAgent D63)
    drift.print_drift_report(dreport)

    # --------------------------------------------------------------
    # P0 — Option C render-faithful reconciliation (D1, R1, R1b, R1c).
    #
    # `compute_structural_diff` promotes every unchanged file to drifted
    # whenever the build-log fingerprint is stale (mismatch or algo-version
    # bump). Without rendering, `--check` cannot tell the difference
    # between a real manifest delta and a baseline-only delta. To stay
    # consistent with what `--update` actually writes, we render the team
    # the same way `--update` does and run `refine_manifest_promotion`
    # against `_content_matches` — but only when the fast-path predicate
    # below fires. Outside the predicate, rendering would be wasted work
    # because `refine_manifest_promotion` would be a no-op.
    # --------------------------------------------------------------
    # Live-refresh artifacts whose VALUE drift is expected on every render (security intel from
    # CISA KEV / NVD / OSV rendered via fences._LIVE_DATA_FENCES; the manifest-mode
    # runtime-handoffs). Single source of truth for BOTH the manifest-promotion reconciliation
    # below and the --check drifted-verdict exemption further down (was duplicated).
    live_refresh_files = {
        "references/security-vulnerability-watch.reference.md",
        "references/security-vulnerability-watch.json",
    }
    if adapter.handoff_delivery_mode() == "manifest":
        live_refresh_files.add("references/runtime-handoffs.json")

    if sdreport is not None and sdreport.manifest_changed and any(
        e.get("_reason") in drift._MANIFEST_PROMOTION_REASONS
        for e in sdreport.drifted_files
    ):
        check_final = _build_final_rendered(manifest, adapter, project_name, filled_from=output_dir)
        drift.refine_manifest_promotion(
            sdreport,
            _make_content_matches(output_dir, dict(check_final), live_refresh_files, adapter=adapter),
        )
    elif sdreport is not None and not sdreport.manifest_changed and sdreport.unchanged_files:
        # The fingerprint used to differ on every run (clock-dependent values, the disk roster), so
        # the comparison above always ran, and it alone caught an edit inside a generated region:
        # template hashes do not read the output files. With a stable fingerprint that has to be
        # asked for, or --check would pass a tampered file.
        check_final = _build_final_rendered(manifest, adapter, project_name, filled_from=output_dir)
        _same = _make_content_matches(output_dir, dict(check_final), live_refresh_files, adapter=adapter)
        _kept: list[dict] = []
        for _entry in sdreport.unchanged_files:
            if _entry["path"] in live_refresh_files or _same(_entry["path"]):
                _kept.append(_entry)
            else:
                sdreport.drifted_files.append({**_entry, "_reason": "differs from the rendered team"})
        sdreport.unchanged_files = _kept

    # Print structural diff under the same condition `--update` uses
    # (R1c — print on has_changes, not just on added/removed).
    if sdreport is not None and sdreport.has_changes:
        print(f"\nStructural changes for {project_name!r}:")
        drift.print_structural_diff_report(sdreport)
    # The live-refresh artifacts (live_refresh_files, defined above) change VALUES every render
    # because their upstream feed moved, so a manifest-values drift in them is expected — not a
    # reason to fail --check (a consumer's daily security-maintenance re-renders current intel and
    # would otherwise fail every run purely because the feed moved). Exempt them from the drifted
    # verdict, but ONLY when the drift reason is a manifest-promotion (values/fingerprint) reason:
    # a genuine TEMPLATE-CONTENT drift on these same paths is NOT a feed refresh and still fails
    # (belt-and-suspenders on top of dreport's independent template-hash drift). Added/removed
    # files and team-membership changes are composition changes and always fail.
    structural_fail = False
    if sdreport is not None:
        non_exempt_drift = [
            e for e in sdreport.drifted_files
            if not (
                e.get("path") in live_refresh_files
                and e.get("_reason") in drift._MANIFEST_PROMOTION_REASONS
            )
        ]
        structural_fail = bool(
            sdreport.added_files
            or non_exempt_drift
            or sdreport.team_membership_changed
        )
    # An interop marker is "unverifiable", never clean (cond 13): --check fails on it.
    if dreport.unverifiable is not None:
        print(f"\n--check: unverifiable (interop) for {output_dir}: an interop-projected team has "
              "no template baseline, so --check exits non-zero.")
    has_any = dreport.has_drift or structural_fail or dreport.unverifiable is not None
    # R5 (D5): fail --check when an enforcement module drifts from — or is absent from —
    # the integrity manifest. This is the CI/pre-commit fail-closed boundary for the
    # "edited an enforcement module without regenerating the manifest" trap; an
    # unmanifested enforcement module is a SILENTLY UNVERIFIED security control
    # (integrity.py). No-op outside the agentteams source tree (no manifest → []).
    _integrity_findings = _verify_enforcement_integrity()
    if _integrity_findings:
        print(
            "\nEnforcement-integrity FAILURES (an enforcement module drifted from or is "
            "absent from references/enforcement-integrity.json — regenerate deliberately "
            "with --write-integrity-manifest after an INTENDED control change):",
            file=sys.stderr,
        )
        for _f in _integrity_findings:
            print(f"  ✗ {_f.describe()}", file=sys.stderr)
        has_any = True
    from agentteams.prompt_roots import strict_failure

    if getattr(args, "strict_prompt_roots", False) and strict_failure():  # #8: warn-only by default
        print("\n--strict-prompt-roots: failing on the PROMPT-ROOT CHANGED warning above.", file=sys.stderr)
        has_any = True
    from agentteams.copilot_body_limit import report_body_limit

    has_any = report_body_limit(output_dir, manifest.get("framework", "")) or has_any  # baseAgent P4
    from agentteams.cli.post_build import project_rules

    has_any = project_rules(manifest, output_dir, write=False) or has_any  # baseAgent P2: a copy drifted
    # Advisory only (exit code unchanged): the grant tool map is pinned to one Goose release.
    if manifest.get("framework") == "goose" and manifest.get("goose_tool_scoping") == "grant":
        from agentteams.frameworks.goose_tool_scoping import goose_version_notice

        _goose_notice = goose_version_notice()
        if _goose_notice:
            print(f"\n  !  Goose tool map: {_goose_notice}")
    return 1 if has_any else 0
