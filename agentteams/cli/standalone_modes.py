"""The standalone modes: do one thing, report, and exit.

Carved out of ``cli/generate.py`` on 2026-08-03 under CH-07. That module's own docstring already
named these as a separate group — "the interleaved standalone modes (adopt-orphans,
restore-backup, scan-security, check-budget, refresh/query-index, ``--check``)" — sitting
*interleaved* with the render/emit pipeline they have nothing to do with.

The carve was overdue rather than chosen. `generate.py` sat at 979 lines and blocked two
consecutive features the same day, each needing nothing more than a five-line dispatch stub; in
both cases the feature's logic was moved into its own module and it *still* did not fit. Three
workarounds — moving logic out, trimming a comment, folding a call into another dispatch — is
where working around a ceiling becomes the defect it was meant to prevent.

What belongs here: a mode that answers a question or performs one action against an existing
output directory and returns an exit code, without rendering templates. That now includes
``--adopt-only`` (:mod:`agentteams.cli.adopt_only`), which adopts a named subset of orphan agents
by rewriting only the orchestrator's adopted routing rows (and, gated, its ``agents:`` list). What
does not: ``--adopt-orphans``, which mutates the manifest *before* rendering and so is part of the
pipeline, not an alternative to it.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from typing import Any

from agentteams import emit, template_pins
from agentteams.cli import security_gate
from agentteams.cli.adopt_only import run_adopt_only
from agentteams.cli.artifacts import _run_retrieval_utility_modes


def python3_in_workspace_note(root: Path) -> str | None:
    """A note when ``python3`` on PATH resolves inside *root*, else ``None``.

    Goose recipes launch the read-only file server as ``python3 -I -S ...``, taking ``python3`` from PATH. A
    project virtualenv puts that interpreter inside the workspace, which agents can write, so the program the
    recipe runs could be swapped. ``--check-wiring`` fails on this under the switch and warns otherwise.

    Args:
        root: The project root.

    Returns:
        The note, or ``None`` when ``python3`` is absent or outside *root*.

    Raises:
        Nothing.
    """
    py = shutil.which("python3")
    if not py:
        return None
    roots = {Path(root).absolute(), Path(root).resolve()}
    # Judge the path as found, NOT resolved: a virtualenv's python3 is a symlink to a system Python, but the
    # link and the venv's pyvenv.cfg (which sets where the stdlib is loaded from) are in the workspace, so an
    # agent can retarget either. A pyvenv.cfg in any parent directory inside the project counts too.
    found = Path(os.path.abspath(py))
    inside = any(found.is_relative_to(r) for r in roots) or any(
        (parent / "pyvenv.cfg").is_file() and any(parent.is_relative_to(r) for r in roots)
        for parent in found.parents)
    if not inside:
        return None
    return (f"python3 on PATH is inside the project ({py}); Goose launches the read-only file server with it, so "
            "an agent-writable interpreter or virtualenv could replace it. Deactivate the project virtualenv (or "
            "put a system python3 first on PATH) before running Goose")


def stale_readfs_copy_note(root: Path) -> str | None:
    """Under the switch: a note when the old, session-writable ``scripts/`` copy of the read server remains.

    Args:
        root: The project root.

    Returns:
        The note, or ``None`` when no stale copy exists.

    Raises:
        Nothing.
    """
    from agentteams.frameworks.goose_tool_scoping import READFS_PROTECTED_PATH, READFS_SCRIPT

    if not (Path(root) / READFS_SCRIPT).exists():
        return None
    return (f"{READFS_SCRIPT} is left from before the orchestrator-only switch; recipes now launch "
            f"{READFS_PROTECTED_PATH}. The old copy is session-writable: delete it")

def xcrun_launcher_lines(root: Path, description: dict[str, Any], resolver: Any = None,
                         platform: str | None = None) -> list[str]:
    """``--check-wiring`` lines for xcrun launchers in the runner's exec allowlists (macOS only; advisory).

    Reads the operator ``confined_programs`` file (else the brief's) and the gates' ``exec`` (declared, from the
    file's ``gate_exec``, or else an absolute ``argv[0]``), then reports through
    :func:`agentteams.confinement.launcher_report`, the profile build's own expansion.

    Args:
        root: The project root.
        description: The project brief.
        resolver: The launcher resolver; a real :func:`~agentteams.confinement.xcrun_resolver` when None.
        platform: ``sys.platform`` by default.

    Returns:
        Report lines, possibly empty; WARNING lines name launchers whose confined calls will fail (exit 71).
    """
    from agentteams import confinement as C
    from agentteams.proposal_policy import GATE_ARGV_KEY, GATE_EXEC_KEY

    if (platform or sys.platform) != "darwin":
        return []
    try:
        found = C.read_confined_file(root)
    except C.ConfinementError as exc:
        return [f"WARNING: the operator confined_programs file could not be read ({exc})"]
    raw = found[0] if found else description.get("confined_programs") or {}
    raw = raw if isinstance(raw, dict) else {}
    lists: dict[str, list[str]] = {}
    for agent, spec in raw.items():
        if agent not in (GATE_EXEC_KEY, GATE_ARGV_KEY) and isinstance(spec, dict) and isinstance(spec.get("exec"), list):
            lists[f"confined_programs.{agent}"] = [p for p in spec["exec"] if isinstance(p, str)]
    gate_exec = raw.get(GATE_EXEC_KEY) if isinstance(raw.get(GATE_EXEC_KEY), dict) else {}
    gates = description.get("proposal_gates") if isinstance(description.get("proposal_gates"), dict) else {}
    for name, gate in gates.items():
        gate = gate if isinstance(gate, dict) else {}
        argv = gate.get("argv") if isinstance(gate.get("argv"), list) else []
        paths = gate.get("exec") or gate_exec.get(name) or ([argv[0]] if argv and str(argv[0]).startswith("/") else [])
        if isinstance(paths, list) and paths:
            lists[f"proposal_gates.{name}"] = [p for p in paths if isinstance(p, str)]
    return C.launcher_report(lists, resolver or C.xcrun_resolver(), platform=platform)


def run_standalone_modes(
    args: Any,
    manifest: dict[str, Any],
    description: dict[str, Any],
    output_dir: Path,
    templates_dir: Path,
) -> int | None:
    """Dispatch the standalone modes.

    Returns:
        An exit code when one of them ran, or None so the caller continues into the
        render/emit pipeline. Order is preserved exactly from the original inline sequence:
        restore-backup, scan-security, check-budget, template pinning, retrieval utilities;
        ``--adopt-only`` runs first.
    """
    if getattr(args, "adopt_only", None):
        return run_adopt_only(args, manifest, description, output_dir)
    if args.restore_backup is not None:
        backups = emit.list_backups(output_dir)
        if not backups:
            print(f"No backups found for {output_dir}", file=sys.stderr)
            return 1
        label = args.restore_backup
        if label == "latest":
            _, backup_path, _ = backups[0]
        else:
            matched = [(ts, p, c) for ts, p, c in backups if ts == label]
            if not matched:
                print(f"Backup not found: {label!r}", file=sys.stderr)
                print(f"Available: {', '.join(ts for ts, _, _ in backups)}")
                return 1
            _, backup_path, _ = matched[0]

        try:
            security_gate._assert_destructive_action_allowed(output_dir, action="restore-backup")
        except RuntimeError as exc:
            print(f"[SEC-GATE/DESTRUCTIVE:restore-backup] blocked: {exc}", file=sys.stderr)
            return 1

        count = emit.restore_backup(backup_path, output_dir, remove_extra=True)
        print(f"  ✓  Restored {count} file(s) from {backup_path}")
        return 0

    # -----------------------------------------------------------------------
    # Step 4b: Handle --scan-security (no rendering needed)
    # -----------------------------------------------------------------------
    if args.scan_security:
        from agentteams import scan
        # T3a.2 v4: pass the current manifest's expected agent-file set so the
        # scanner can skip orphans that the build_team orphan advisory already
        # surfaces separately.
        expected = {
            Path(f["path"]).name
            for f in manifest.get("output_files", [])
            if isinstance(f, dict) and str(f.get("path", "")).endswith(".agent.md")
        }
        report = scan.scan_directory(output_dir, expected_agent_names=expected or None)
        scan.print_scan_report(report)
        # Only HIGH findings block CI — medium/low are informational warnings.
        # Medium "high-entropy token" findings commonly appear in generated
        # markdown prose (script paths, workflow names) and are false positives.
        return 1 if report.high_count > 0 else 0

    # -----------------------------------------------------------------------
    # Step 4b.2: Handle --check-budget (3.1 + 3.4 efficiency lints)
    # -----------------------------------------------------------------------
    if args.check_budget:
        from agentteams import budget
        breport = budget.scan_directory(output_dir)
        budget.print_report(breport)
        return 1 if breport.has_failures else 0

    # -----------------------------------------------------------------------
    # Step 4b.3: Handle --check-rank (AP-2 rank-conformance; warn-only)
    # -----------------------------------------------------------------------
    if getattr(args, "check_rank", False) or getattr(args, "check_rank_strict", False):
        from agentteams import rank_conformance
        from agentteams.audit_types import _agent_file_ext

        strict = getattr(args, "check_rank_strict", False)
        agent_ext = _agent_file_ext(manifest)
        framework = str(manifest.get("framework") or "") or None
        file_map: dict[str, str] = {}
        if output_dir.is_dir():
            for agent_file in sorted(output_dir.glob(f"*{agent_ext}")):
                try:
                    file_map[agent_file.name] = agent_file.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
        findings = rank_conformance.check_rank_conformance(file_map, agent_ext, framework)
        mode = "strict" if strict else "warn-only"
        print(f"Rank-conformance scan ({mode}): {len(file_map)} agent file(s)")
        # C-3: if this framework has no tool-scope parser (codex/goose/agents-md), say so —
        # exit-neutral, so a strict run reports "not checkable" instead of a misleading clean pass.
        not_checkable = rank_conformance.rank_check_not_checkable_notice(framework, agent_ext)
        if not_checkable:
            print(f"  note: {not_checkable}")
        if not findings:
            print("  ✓ No findings.")
        else:
            label = "block" if strict else "warn"
            print(f"  {len(findings)} {label}")
            for f in findings:
                sigil = "✖" if strict else "⚠"
                print(f"  {sigil} {f.file} [{f.category}] {f.description}")
        # W19: also surface agents that declare NO capability key (an implicit maximal
        # grant the rank check skips). Advisory only — it does not affect the exit code
        # (choosing each agent's real tools: is an operator/@security decision).
        keyless = rank_conformance.agents_missing_capability_key(file_map, agent_ext, framework)
        if keyless:
            print(
                f"  note (W19): {len(keyless)} agent(s) declare no capability key, so they "
                f"inherit every tool: {', '.join(keyless)}"
            )
        # Disposition is opt-in: --check-rank is warn-only (always exit 0) while
        # the override policy beds in; --check-rank-strict is the blocking CI gate
        # (exit 1 on any finding). Finding severity is unchanged either way; real
        # over-grants route to @security (a C-3 widening).
        return rank_conformance.disposition_exit_code(findings, strict)

    # -----------------------------------------------------------------------
    # Step 4b.4: Handle --check-wiring (P1-3 — is the emitted sandbox merged live?)
    # -----------------------------------------------------------------------
    if getattr(args, "check_wiring", False):
        framework = str(manifest.get("framework") or "claude")
        # P00: the drift checks compare live config with the effective OS state, so --os-sandbox counts here too.
        from agentteams.sandbox_state import OS_SANDBOX_CLI_KEY, effective_sandbox_state

        if getattr(args, "os_sandbox", None) is not None:
            manifest[OS_SANDBOX_CLI_KEY] = args.os_sandbox
        from agentteams.wasm_config import WASM_SANDBOX_CLI_KEY

        if getattr(args, "wasm_sandbox", None) is not None:  # P01: WASM on means the control plane is checked too
            manifest[WASM_SANDBOX_CLI_KEY] = args.wasm_sandbox
        from agentteams.wasm_config import WASM_SUBSTRATE_CLI_KEY

        if getattr(args, "wasm_substrate", None) is not None:  # P20: the projected model-substrate switch
            manifest[WASM_SUBSTRATE_CLI_KEY] = args.wasm_substrate
        # The verifiers read <project>/.claude/... and <project>/.goose/...; --output names the
        # team's agents dir, so map a default agents dir back to its project root (a non-default
        # layout is passed through unchanged). Before this, the default layout always reported
        # "nothing to verify" (remediation row check-wiring-passes-agents-dir).
        from agentteams.frameworks._sandbox_emit import TEAM_KEY_BY_FRAMEWORK, team_agents_dir

        team_key = TEAM_KEY_BY_FRAMEWORK.get(framework)
        sub = team_agents_dir(team_key) if team_key else ""
        wiring_root = output_dir
        if sub and output_dir.resolve().as_posix().endswith("/" + sub):
            wiring_root = output_dir.resolve().parents[sub.count("/")]
        from agentteams.frameworks._write_roots import PROJECT_ROOT_KEY

        # P01: the WASM half builds host mounts under the CLI's project root (never a brief-supplied one).
        if not isinstance(manifest.get(PROJECT_ROOT_KEY), Path):
            manifest[PROJECT_ROOT_KEY] = Path(wiring_root).resolve()
        if framework == "goose":
            # P1-1: goose has its own Seatbelt/GOOSE_SANDBOX wiring verifier (macOS-enforced;
            # honest exit-neutral "not enforceable here" notice on Linux/Windows).
            from agentteams.frameworks._goose_sandbox_emit import verify_goose_sandbox_wiring

            ok, messages = verify_goose_sandbox_wiring(wiring_root, manifest)
            from agentteams import write_policy as _wp

            note = python3_in_workspace_note(wiring_root)
            if note:
                messages = [*messages, ("ERROR: " if _wp.enabled(manifest) else "warning: ") + note]
                ok = ok and not _wp.enabled(manifest)
            stale = stale_readfs_copy_note(wiring_root) if _wp.enabled(manifest) else None
            if stale:
                messages = [*messages, "warning: " + stale]
        elif framework == "claude":
            from agentteams.frameworks.claude import verify_sandbox_wiring

            ok, messages = verify_sandbox_wiring(wiring_root, manifest)
            from agentteams.cli.generate_helpers import live_excluded_commands_warning

            excluded = live_excluded_commands_warning(wiring_root)
            if excluded:
                ok, messages = False, [excluded, *messages]
            # #6: advisory version tripwire (never changes ok / the exit status).
            from agentteams.cli.itest_tripwire import tripwire_notes

            messages = list(messages) + tripwire_notes()
            from agentteams.frameworks._claude_egress_check import egress_wiring_notes

            messages += egress_wiring_notes(Path(wiring_root))  # advisory: booleans only, never the exit status
            from agentteams.frameworks._claude_wiring_check import runtime_drift

            messages += runtime_drift(Path(wiring_root), manifest)  # advisory: model/effort drift, exit-neutral
        elif framework == "grok":
            from agentteams.frameworks._grok_sandbox_emit import verify_grok_sandbox_wiring

            ok, messages = verify_grok_sandbox_wiring(wiring_root, manifest)
        else:
            # codex/copilot have no OS sandbox agentteams configures — report honestly
            # (exit-neutral) rather than running the Claude checker against a foreign tree.
            _state = effective_sandbox_state(manifest)
            if not _state.os and _state.os_reason in ("brief", "cli"):
                ok, messages = True, [
                    f"OS sandbox is off for this team by {_state.os_reason}; nothing to verify."]
            else:
                ok, messages = True, [
                    f"no OS-enforced sandbox wiring is emitted for the {framework!r} framework — "
                    "nothing to verify. Confine such targets from OUTSIDE the process (container "
                    "+ seccomp-bpf + Landlock on Linux, plus egress filtering)."
                ]
        from agentteams.frameworks.claude import verify_gate_interpreter  # 1.0 must-fix: the gate can import agentteams

        gate_ok, gate_messages = verify_gate_interpreter(wiring_root, framework)
        ok, messages = ok and gate_ok, [*messages, *gate_messages]
        from agentteams import gate_policy as _gate_policy  # #456: the active project gate verdict policy
        from agentteams.frameworks.claude import GATE_HOOKS_DIR_BY_FRAMEWORK

        if GATE_HOOKS_DIR_BY_FRAMEWORK.get(framework):
            # The pin is enforced only where an OS write deny covers the gate and the policy file (Claude, sandbox on).
            advisory = framework != "claude" or not effective_sandbox_state(manifest).os
            pol_ok, pol_lines = _gate_policy.wiring_lines(
                Path(wiring_root), Path(wiring_root) / GATE_HOOKS_DIR_BY_FRAMEWORK[framework] / "constitutional-gate.py",
                advisory=advisory)
            ok, messages = ok and pol_ok, [*messages, *pol_lines]
        from agentteams import runner_mcp  # R7: MCP-mediated agent writes need the server and agent files protected

        runner_problems = runner_mcp.wiring_problems(wiring_root, framework, manifest)
        if runner_problems:
            ok, messages = False, [*messages, *(f"ERROR: {p}" for p in runner_problems)]
        from agentteams.sandbox_projection import wiring_lines  # P20 D8: the projected file exists/parses/matches

        proj_ok, proj_lines = wiring_lines(manifest, Path(wiring_root), output_dir)
        ok, messages = ok and proj_ok, [*messages, *proj_lines]

        from agentteams.frameworks import _wasm_wiring  # P11: the agentteams_wasm wiring line and live checks

        wasm_line = _wasm_wiring.report_line(manifest, framework)
        wasm_problems = _wasm_wiring.check_wiring_problems(wiring_root, framework, manifest)
        messages = [*messages, *([wasm_line] if wasm_line else []), *(f"ERROR: {p}" for p in wasm_problems)]
        from agentteams import wasm_enforcement  # P13: the verdict re-computed against the live config

        messages += wasm_enforcement.notices(framework, wasm_enforcement.enforcement_report(
            manifest, framework, project_root=Path(wiring_root),
            acts=wasm_enforcement.planned_actions(manifest, framework)))
        ok = ok and not wasm_problems
        # mathAgents M6-F4: an unresolved xcrun launcher fails every confined call (exit 71); advisory, exit-neutral.
        messages = [*messages, *xcrun_launcher_lines(wiring_root, description)]
        print(f"Sandbox wiring check ({framework}): {output_dir}")
        for msg in messages:
            print(f"  {msg}")
        return 0 if ok else 1

    # -----------------------------------------------------------------------
    # Step 4c: Handle retrieval utility modes — memory-index + code-index
    # (no template rendering; gitignored/local artifacts)
    # -----------------------------------------------------------------------
    # Template pinning (§4.6) rides the standalone-mode dispatch: --pin-templates writes and
    # exits, every other run only verifies. Policy in agentteams.template_pins.
    _pin_rc = template_pins.run_pinning(args, manifest, description, output_dir, templates_dir)
    if _pin_rc is not None:
        return _pin_rc

    _retrieval_rc = _run_retrieval_utility_modes(args, manifest, output_dir)
    if _retrieval_rc is not None:
        return _retrieval_rc
