"""_claude_wiring_check.py — is the emitted Claude settings example actually merged into the live settings.

``agentteams --check-wiring`` tells the operator whether a chosen boundary is in place. For Claude that boundary
is three things in ``.claude/settings.json``: the ``sandbox`` block, the ``hooks.PreToolUse`` entry that runs
``constitutional-gate.py``, and the ``permissions.deny`` rules (the built-in tools are bound by permissions, not by
the sandbox). The check used to compare only the sandbox block, so a live file holding that block alone passed
with no gate and no denies (IM item 03, G-22-1, reproduced on 70b2c4aa).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

#: The hook script whose PreToolUse entry must be merged.
GATE_SCRIPT = "constitutional-gate.py"
#: The pinned Python interpreter filename written next to ``constitutional-gate.py``.
GATE_PIN_NAME = "agentteams-python"
#: Where each framework installs the constitutional gate (project-relative), for ``--check-wiring``.
GATE_HOOKS_DIR_BY_FRAMEWORK: dict[str, str] = {
    "claude": ".claude/hooks", "grok": ".grok/hooks",
    "copilot-vscode": ".github/hooks", "copilot-cli": ".github/hooks",
}
_SCRUBBED_PY_ENV = ("PYTHONPATH", "PYTHONSTARTUP", "PYTHONHOME")
#: The floor, required whatever the (editable) emitted example says (@security C4): the gate command and the
#: tools its matcher must cover. Mirrors templates/universal/hooks/settings.hooks.example.json.
GATE_COMMAND = 'python3 "${CLAUDE_PROJECT_DIR}/.claude/hooks/constitutional-gate.py"'
GATE_TOOLS: frozenset[str] = frozenset({"Write", "Edit", "NotebookEdit", "MultiEdit", "Bash"})
_PLAIN_MATCHER = re.compile(r"^[A-Za-z0-9_|]*$")


def _read_live(live: Path) -> dict[str, Any] | None:
    """The live settings as a dict; ``{}`` when absent, ``None`` when present but unreadable or not an object."""
    if not live.is_file():
        return {}
    try:
        data = json.loads(live.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _str_rules(value: Any) -> set[str]:
    """String entries of a deny list; anything that is not a list (or a non-string entry) contributes nothing."""
    return {r for r in value if isinstance(r, str)} if isinstance(value, list) else set()


def _covers(matcher: Any, tools: set[str]) -> bool:
    """Whether a Claude ``matcher`` (a regex) matches every tool in ``tools``.

    ``""`` and ``*`` match every tool. A plain alternation (``^[A-Za-z0-9_|]*$``) is compared as a set; anything
    else is compiled as a regex and must fullmatch each tool. A non-string, or a regex that does not compile,
    covers nothing (@security C3).
    """
    if not isinstance(matcher, str):
        return False
    if matcher in ("", "*"):
        return True
    if _PLAIN_MATCHER.match(matcher):
        return tools <= set(matcher.split("|"))
    try:
        rx = re.compile(matcher)
    except re.error:
        return False
    return all(rx.fullmatch(t) for t in tools)


def _gate_entries(settings: dict[str, Any], command: str) -> list[dict[str, Any]]:
    """``PreToolUse`` entries with a ``type: command`` hook whose command is exactly ``command`` (@security C2)."""
    hooks = settings.get("hooks") if isinstance(settings.get("hooks"), dict) else {}
    out = []
    for entry in hooks.get("PreToolUse") or []:
        if not isinstance(entry, dict):
            continue
        for h in entry.get("hooks") or []:
            if isinstance(h, dict) and h.get("type") == "command" and str(h.get("command", "")).strip() == command:
                out.append(entry)
                break
    return out


def _example_gate(example: dict[str, Any]) -> tuple[str, set[str]]:
    """The gate command (always :data:`GATE_COMMAND`) and the tools to require (the floor, widened by the example)."""
    command, tools = GATE_COMMAND, set(GATE_TOOLS)
    hooks = example.get("hooks") if isinstance(example.get("hooks"), dict) else {}
    for entry in hooks.get("PreToolUse") or []:
        for h in (entry.get("hooks") or []) if isinstance(entry, dict) else []:
            if isinstance(h, dict) and GATE_SCRIPT in str(h.get("command", "")):
                # The command is always GATE_COMMAND: the example is editable, so it may widen the tools
                # required but never change (e.g. append `|| true` to) the command (@security re-check).
                matcher = entry.get("matcher")
                if isinstance(matcher, str) and _PLAIN_MATCHER.match(matcher):
                    tools |= {t for t in matcher.split("|") if t}
    return command, tools


def gate_and_deny_merged(example: dict[str, Any], live: dict[str, Any],
                         local: dict[str, Any] | None = None) -> tuple[bool, list[str]]:
    """Check the live settings carry the gate hook (never narrower than the floor) and every emitted deny.

    Args:
        example: The emitted ``settings.hooks.example.json``.
        live: The live ``.claude/settings.json`` (``{}`` when absent).
        local: The live ``.claude/settings.local.json``, also read by Claude Code (``{}``/None when absent).

    Returns:
        ``(ok, messages)``: False with a WARNING per gap; live values are never echoed, only emitted ones.

    Raises:
        None.
    """
    ok = True
    msgs: list[str] = []
    local = local or {}
    if any(s.get("disableAllHooks") is True for s in (live, local)):
        ok = False
        msgs.append("WARNING: disableAllHooks is true in the live Claude settings, so the constitutional gate never "
                    "runs. Remove it (settings.json / settings.local.json).")
    command, tools = _example_gate(example)
    entries = _gate_entries(live, command) + _gate_entries(local, command)
    if not any(_covers(e.get("matcher"), tools) for e in entries):
        ok = False
        msgs.append(
            f"WARNING: the constitutional gate is NOT wired — no hooks.PreToolUse entry runs exactly {command!r} "
            f"(type command) with a matcher covering {sorted(tools)}. Without it no content-bearing write is "
            "checked. Merge the hooks block from .claude/settings.hooks.example.json."
        )
    ex_perm = example.get("permissions") if isinstance(example.get("permissions"), dict) else {}
    lv_perm = live.get("permissions") if isinstance(live.get("permissions"), dict) else {}
    missing = sorted(_str_rules(ex_perm.get("deny")) - _str_rules(lv_perm.get("deny")))
    if missing:
        ok = False
        msgs.append(
            f"WARNING: the live permissions.deny is missing {len(missing)} emitted rule(s) {missing!r} — the built-in "
            "tools (Read/Edit/Write) are bound by these, not by the sandbox. Merge the permissions block."
        )
    return ok, msgs


def verify_emitted_sandbox_merged(project_root: Path) -> tuple[bool, list[str]]:
    """Is the emitted settings example merged into the live ``.claude/settings.json``.

    The P1-3 sandbox check, plus the gate hook and the permission denies (IM item 03, G-22-1): a live file
    holding only the sandbox block used to pass, with no ``PreToolUse`` gate and no ``permissions.deny``. When a
    sandbox boundary was requested, a missing gate hook or deny rule fails the check. On a cooperative team
    (no boundary) it is reported as a WARNING without failing, so teams that passed before do not start failing
    (warn-first).

    Args:
        project_root: The generated project root (holds ``.claude/``).

    Returns:
        ``(ok, messages)``.

    Raises:
        None.
    """
    claude_dir = project_root / ".claude"
    example = claude_dir / "settings.hooks.example.json"
    live = claude_dir / "settings.json"
    if not example.is_file():
        return True, ["no emitted settings example found — nothing to verify."]
    try:
        ex = json.loads(example.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True, [f"could not read {example} as JSON — skipping wiring check."]
    ex_sandbox = ex.get("sandbox") if isinstance(ex, dict) else None
    if not (isinstance(ex_sandbox, dict) and ex_sandbox.get("enabled")):
        note = "no sandbox confinement was requested for this team (cooperative)."
        if live.is_file() and _read_live(live) is None:
            return True, [note, "WARNING: .claude/settings.json is unreadable or invalid JSON; cannot confirm the "
                                "gate hook is wired."]
        _ok, gate_msgs = gate_and_deny_merged(ex, _read_live(live) or {}, _read_live(live.with_name("settings.local.json")))
        return True, [note, *gate_msgs]
    if not live.is_file():
        return False, [
            "WARNING: unmerged boundary — NOT enforced. A sandbox confinement was emitted "
            "but .claude/settings.json does not exist. Merge the emitted example block."
        ]
    try:
        lv = json.loads(live.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False, [
            "WARNING: .claude/settings.json is unreadable or invalid JSON; cannot confirm "
            "the boundary is live."
        ]
    lv_sandbox = lv.get("sandbox") if isinstance(lv, dict) else None
    if not (isinstance(lv_sandbox, dict) and lv_sandbox.get("enabled") is True):
        return False, [
            "WARNING: unmerged boundary — NOT enforced. .claude/settings.json has no "
            "enabled sandbox block. Merge the emitted example block."
        ]
    msgs: list[str] = []
    ok = True
    if lv_sandbox.get("allowUnsandboxedCommands") is not False:
        ok = False
        msgs.append(
            "WARNING: sandbox.allowUnsandboxedCommands is not false in the live settings — "
            "the unsandboxed-command escape hatch is open, so confinement can be bypassed."
        )
    ex_fs = ex_sandbox.get("filesystem") or {}
    lv_fs = lv_sandbox.get("filesystem") or {}
    ex_roots = ex_fs.get("allowWrite")
    lv_roots = lv_fs.get("allowWrite")
    if ex_roots != lv_roots:
        ok = False
        # Follow-up #2: a WIDENING (the emitted example adds roots) must not be waved through as
        # "re-merge": the brief is agent-writable. Only emitted values are echoed, never live ones.
        live_set = set(lv_roots) if isinstance(lv_roots, list) else set()
        added = [r for r in (ex_roots or []) if r not in live_set]
        if added:
            msgs.append(
                f"WARNING: the emitted sandbox block WIDENS allowWrite by {added!r} "
                f"(expected allowWrite={ex_roots!r}). Review where each root came from before "
                "re-merging: an agent-writable brief can add roots (generation prints the source)."
            )
        else:
            msgs.append(
                "WARNING: the live sandbox write roots differ from the emitted expectation "
                f"(expected allowWrite={ex_roots!r}) — re-merge so the boundary matches."
            )
    # denyWrite (control-plane protection) + denyRead (exclusive read-exclusion) must not be
    # dropped/shortened on merge (audit 2026-W39, security F4). A merge that keeps the block
    # but strips denyWrite re-enables the in-sandbox agent to edit its own gate/switch; a
    # shortened denyRead silently un-seals credential paths. Compare as sets (order-agnostic)
    # and require the live set to be a SUPERSET of the emitted expectation.
    for key, label in (("denyWrite", "control-plane denyWrite"), ("denyRead", "read-exclusion denyRead")):
        ex_vals = ex_fs.get(key)
        if not ex_vals:
            continue  # not emitted for this profile (e.g. denyRead only for exclusive)
        missing = set(ex_vals) - set(lv_fs.get(key) or [])
        if missing:
            ok = False
            msgs.append(
                f"WARNING: the live sandbox {label} is missing entries the emitted block "
                f"expects ({sorted(missing)!r}) — re-merge so the boundary matches; a dropped "
                f"{key} weakens the boundary while it still looks enabled."
            )
    gate_ok, gate_msgs = gate_and_deny_merged(ex, lv, _read_live(live.with_name("settings.local.json")))
    msgs += gate_msgs
    ok = ok and gate_ok
    if ok:
        msgs.append("OK: sandbox confinement, the gate hook and the permission denies are merged in "
                    ".claude/settings.json.")
    return ok, msgs


def gate_warnings(project_root: Path) -> list[str]:
    """The gate/deny WARNINGs for a team without a boundary (cooperative or switched off); never a failure.

    Args:
        project_root: The generated project root.

    Returns:
        The warning lines (empty when the gate and denies are merged, or no example was emitted).

    Raises:
        None.
    """
    claude_dir = project_root / ".claude"
    example = claude_dir / "settings.hooks.example.json"
    ex = _read_live(example)
    if not ex:
        return []
    live = claude_dir / "settings.json"
    lv = _read_live(live)
    if lv is None:
        return ["WARNING: .claude/settings.json is unreadable or invalid JSON; cannot confirm the gate hook is wired."]
    return gate_and_deny_merged(ex, lv, _read_live(claude_dir / "settings.local.json"))[1]


#: What :func:`gate_status` does not establish, named wherever its result is printed.
GATE_NOT_CHECKED = ("not checked: user-level and managed Claude settings (which can disable hooks), the hook "
                    "script's content (only its presence) and the gate's interpreter; run --check-wiring for the "
                    "interpreter")
#: The :func:`gate_status` statuses.
GATE_WIRED, GATE_NOT_WIRED, GATE_UNKNOWN = "wired in project settings", "NOT WIRED", "UNKNOWN"


def gate_status(project_root: Path) -> tuple[str, list[str]] | None:
    """Whether the project's own Claude settings wire the constitutional gate, read from files only.

    :data:`GATE_NOT_WIRED` when ``disableAllHooks`` is true in ``.claude/settings.json`` or
    ``.claude/settings.local.json``, when no ``hooks.PreToolUse`` entry in either runs exactly :data:`GATE_COMMAND`
    with a matcher covering the required tools, or when the hook script is missing; :data:`GATE_UNKNOWN` when either
    file is unreadable; else :data:`GATE_WIRED`. That is all it establishes (:data:`GATE_NOT_CHECKED`): it starts
    no process, so it runs nothing an agent could plant in the project (the interpreter check, which runs Python in
    the hooks dir, stays with ``--check-wiring``). The reasons are fixed phrases: no live settings value is echoed.

    Args:
        project_root: The project root.

    Returns:
        ``(status, reasons)``, or None when no Claude gate was emitted (neither the hook script nor the example).

    Raises:
        None.
    """
    claude_dir = project_root / ".claude"
    hook = claude_dir / "hooks" / GATE_SCRIPT
    example = _read_live(claude_dir / "settings.hooks.example.json")
    if not hook.is_file() and not example:
        return None
    live, local = _read_live(claude_dir / "settings.json"), _read_live(claude_dir / "settings.local.json")
    if live is None or local is None:
        return GATE_UNKNOWN, [".claude/settings.json or settings.local.json is unreadable or not a JSON object"]
    reasons = []
    if any(s.get("disableAllHooks") is True for s in (live, local)):
        reasons.append("disableAllHooks is true in the project settings")
    command, tools = _example_gate(example or {})
    entries = _gate_entries(live, command) + _gate_entries(local, command)
    if not any(_covers(e.get("matcher"), tools) for e in entries):
        reasons.append("no hooks.PreToolUse entry in .claude/settings.json or settings.local.json runs the gate")
    if not hook.is_file():
        reasons.append(f"the hook script .claude/hooks/{GATE_SCRIPT} is missing")
    return (GATE_NOT_WIRED, reasons) if reasons else (GATE_WIRED, [])


def print_gate_inactive_note(manifest: dict[str, Any], project_root: Path) -> bool:
    """After a Claude render or ``--update``: one stderr NOTE when the project settings do not wire the gate.

    Args:
        manifest: The team manifest (only a ``claude`` team is checked).
        project_root: The project root.

    Returns:
        True iff the note was printed.

    Raises:
        None.
    """
    found = gate_status(project_root) if manifest.get("framework") == "claude" else None
    if found is None or found[0] == GATE_WIRED:
        return False
    print(f"  NOTE: constitutional gate: {found[0]} ({'; '.join(found[1])}), so no content-bearing write is "
          "checked. Run `agentteams --check-wiring` for the fix (operator step; agentteams never edits settings.json).",
          file=sys.stderr)
    return True


def runtime_drift(project_root: Path, manifest: dict[str, Any]) -> list[str]:
    """Warning lines where the live ``.claude/settings.json`` session keys differ from the brief's ``agent_runtime``.

    Compared: ``model``, ``env.CLAUDE_CODE_SUBAGENT_MODEL`` and ``effortLevel`` against the values the settings
    example carries (:func:`agentteams.frameworks._claude_model.session_values`). A key the example omits (an
    orchestrator effort of ``max``) is not compared. Nothing is reported when the live file is absent or unreadable
    (the gate check reports that). Only a level ``effortLevel`` takes (``CLAUDE_SESSION_EFFORTS``) is echoed from
    the live file, never a model.
    Advisory: the caller never changes the exit status for these lines.

    Args:
        project_root: The project root holding ``.claude/settings.json``.
        manifest: The team manifest (its ``agent_runtime``).

    Returns:
        One ``warning: …`` line per differing key; empty when all match.

    Raises:
        agentteams.agent_runtime.AgentRuntimeError: The manifest's ``agent_runtime`` record is malformed.
    """
    from agentteams.agent_runtime import CLAUDE_SESSION_EFFORTS
    from agentteams.frameworks._claude_egress_check import _read
    from agentteams.frameworks._claude_model import CLAUDE_SUBAGENT_MODEL_ENV, session_values

    live = _read(project_root / ".claude" / "settings.json")
    if not isinstance(live, dict):
        return []
    expected = session_values(manifest)
    env = live.get("env") if isinstance(live.get("env"), dict) else {}
    checks = (("model", live.get("model"), expected["model"], "orchestrator model"),
              (f"env.{CLAUDE_SUBAGENT_MODEL_ENV}", env.get(CLAUDE_SUBAGENT_MODEL_ENV), expected["subagent_model"],
               "subagent model"),
              ("effortLevel", live.get("effortLevel"), expected["effortLevel"], "orchestrator effort"))
    lines = []
    for key, have, want, what in checks:
        if want is None or have == want:
            continue
        if have is None:
            found = f"sets no {key}"
        # Only a level is echoed, never a live model: a model-shaped string can be anything, a key included.
        elif key == "effortLevel" and isinstance(have, str) and have in CLAUDE_SESSION_EFFORTS:
            found = f"{key} is {have!r}"
        else:
            found = f"{key} is set to another value"
        lines.append(f"warning: .claude/settings.json {found}; the brief sets {what} {want!r} "
                     "(merge it from .claude/settings.hooks.example.json)")
    return lines


def _pin_refusal(value: str, project_root: Path) -> str | None:
    """Why the gate would refuse *value* as its pinned interpreter, else None (mirrors the hook's rules)."""
    if not value or not os.path.isabs(value):
        return "is not an absolute path"
    if not os.path.basename(value).lower().startswith("python"):
        return "does not name a python interpreter"
    if not os.path.isfile(value) or not os.access(value, os.X_OK):
        return "does not name an existing executable"
    roots = [project_root.resolve()]
    found, resolved = Path(os.path.abspath(value)), Path(os.path.realpath(value))

    def inside(p: Path) -> bool:
        return any(p == r or r in p.parents for r in roots)

    if inside(found) or inside(resolved) or any((p / "pyvenv.cfg").is_file() and inside(p) for p in found.parents):
        return "points inside the project tree, which agents can write"
    return None


def _imports_agentteams(argv: list[str], cwd: Path) -> bool:
    """Whether ``argv + ["-c", ...]`` imports agentteams, run as the hook would (scrubbed env, hook dir cwd)."""
    env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_PY_ENV}
    try:
        proc = subprocess.run(argv, cwd=str(cwd), env=env, capture_output=True, timeout=60, check=False)
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _verify_python_imports_agentteams(py_exec: str) -> bool:
    """Return True when *py_exec* runs Python 3.11+ and can ``import agentteams`` in a scrubbed env."""
    if not py_exec or not os.path.isabs(py_exec):
        return False
    env = {k: v for k, v in os.environ.items() if k not in _SCRUBBED_PY_ENV}
    try:
        proc = subprocess.run(
            [py_exec, "-I", "-c", "import sys, agentteams; sys.exit(sys.version_info < (3, 11))"],
            env=env, capture_output=True, text=True, timeout=30, check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def _example_gate_matcher(example: dict[str, Any], required_tools: set[str]) -> str:
    """Return the example's PreToolUse gate matcher if it covers *required_tools*, else sorted alternation."""
    hooks = example.get("hooks") if isinstance(example.get("hooks"), dict) else {}
    for entry in hooks.get("PreToolUse") or []:
        if not isinstance(entry, dict):
            continue
        for h in entry.get("hooks") or []:
            if isinstance(h, dict) and GATE_SCRIPT in str(h.get("command", "")):
                matcher = entry.get("matcher")
                if isinstance(matcher, str) and _covers(matcher, required_tools):
                    return matcher
    return "|".join(sorted(required_tools))


def enable_claude_gate(
    project_root: Path,
    *,
    dry_run: bool = False,
    python_executable: str | None = None,
) -> dict[str, Any]:
    """Operator-only: merge only the PreToolUse constitutional-gate entry into ``.claude/settings.json`` and pin Python.

    Never modifies ``sandbox``, ``permissions``, ``env``, or unrelated hooks; refuses inside an agent session, on
    symlinks, when ``disableAllHooks`` is true, or when the chosen Python cannot import ``agentteams`` (#563).
    """
    from agentteams import atomicio
    from agentteams.cli.signed_authorization import agent_session
    from agentteams.frameworks.claude import GATE_PIN_GITIGNORE, GATE_PIN_NAME, guard_gate_pin_files

    host = agent_session()
    if host:
        raise PermissionError(f"--enable-gate is operator-only and refused inside an agent session ({host})")

    root = Path(project_root).resolve()
    claude_dir = root / ".claude"
    hooks_dir = claude_dir / "hooks"
    hook_script = hooks_dir / GATE_SCRIPT
    example_path = claude_dir / "settings.hooks.example.json"
    live_path = claude_dir / "settings.json"

    for p in (claude_dir, hooks_dir, hook_script, example_path, live_path):
        if p.is_symlink():
            raise ValueError(f"refusing symlink: {p}")
    if not hook_script.is_file():
        raise FileNotFoundError(
            f"missing {hook_script}; render the Claude team first so constitutional-gate.py is installed"
        )
    if not example_path.is_file():
        raise FileNotFoundError(
            f"missing {example_path}; render the Claude team first so the gate hook example exists"
        )
    try:
        ex_data = json.loads(example_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"{example_path} is not valid JSON: {exc}") from exc
    if not isinstance(ex_data, dict):
        raise ValueError(f"{example_path} must contain a JSON object")

    if live_path.exists():
        try:
            lv_data = json.loads(live_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"{live_path} is not valid JSON: {exc}") from exc
        if not isinstance(lv_data, dict):
            raise ValueError(f"{live_path} must contain a JSON object")
    else:
        lv_data = {}

    if lv_data.get("disableAllHooks") is True:
        raise ValueError(f"{live_path} has disableAllHooks=true; remove it before wiring the constitutional gate")

    command, tools = _example_gate(ex_data)
    hooks = lv_data.setdefault("hooks", {})
    if not isinstance(hooks, dict):
        raise ValueError(f"{live_path} 'hooks' must be a JSON object")
    pre_tool_use = hooks.get("PreToolUse")
    if pre_tool_use is None:
        pre_tool_use = []
        hooks["PreToolUse"] = pre_tool_use
    if not isinstance(pre_tool_use, list):
        raise ValueError(f"{live_path} 'hooks.PreToolUse' must be a JSON array")

    already_wired = any(_covers(e.get("matcher"), tools) for e in _gate_entries(lv_data, command))
    settings_changed = False
    if not already_wired:
        matcher = _example_gate_matcher(ex_data, tools)
        pre_tool_use.append({
            "matcher": matcher,
            "hooks": [{"type": "command", "command": command}],
        })
        settings_changed = True

    py_exec = (python_executable or sys.executable or "").strip()
    if not _verify_python_imports_agentteams(py_exec):
        raise ValueError(
            f"interpreter {py_exec!r} cannot import agentteams on Python 3.11+; run --enable-gate from the "
            "agentteams Python environment"
        )

    agents_dir = claude_dir / "agents"
    raw_pin_files = [
        (f"../hooks/{GATE_PIN_NAME}", py_exec + "\n"),
        ("../hooks/.gitignore", GATE_PIN_GITIGNORE),
    ]
    kept_pin_files, pin_notices = guard_gate_pin_files(raw_pin_files, agents_dir)
    if len(kept_pin_files) < 2:
        reason = "; ".join(pin_notices) if pin_notices else "refused to write unignored interpreter pin"
        raise ValueError(reason)

    pin_path = hooks_dir / GATE_PIN_NAME
    gitignore_path = hooks_dir / ".gitignore"
    pin_content = next(c for r, c in kept_pin_files if r.endswith("/" + GATE_PIN_NAME))
    gitignore_content = next(c for r, c in kept_pin_files if r.endswith("/.gitignore"))
    pin_changed = (
        not pin_path.is_file() or pin_path.read_text(encoding="utf-8", errors="replace") != pin_content
    )
    gitignore_changed = (
        not gitignore_path.is_file()
        or gitignore_path.read_text(encoding="utf-8", errors="replace") != gitignore_content
    )

    if not dry_run:
        if settings_changed:
            atomicio._atomic_write_text(live_path, json.dumps(lv_data, indent=2) + "\n")
        if gitignore_changed:
            atomicio._atomic_write_text(gitignore_path, gitignore_content)
        if pin_changed:
            atomicio._atomic_write_text(pin_path, pin_content)

    status_after = gate_status(root)
    return {
        "ok": True,
        "dry_run": dry_run,
        "project": str(root),
        "settings_path": str(live_path),
        "settings_changed": settings_changed,
        "pin_path": str(pin_path),
        "pin_changed": pin_changed,
        "gitignore_changed": gitignore_changed,
        "gate_status": status_after[0] if status_after else None,
        "notices": pin_notices,
    }


def run_enable_gate_cli(args: Any) -> int:
    """CLI handler for ``agentteams --enable-gate`` (#563)."""
    import os

    project = Path(getattr(args, "project", None) or os.getcwd()).resolve()
    dry_run = bool(getattr(args, "dry_run", False))
    as_json = bool(getattr(args, "json", False) or getattr(args, "json_output", False))
    try:
        report = enable_claude_gate(project, dry_run=dry_run)
    except PermissionError as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 2
    except (FileNotFoundError, ValueError, OSError) as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1

    if as_json:
        print(json.dumps(report, indent=2))
    else:
        prefix = "[dry-run] " if dry_run else ""
        print(
            f"{prefix}constitutional gate wired in {report['settings_path']} "
            f"(settings_changed={report['settings_changed']}, pin_changed={report['pin_changed']}, "
            f"status={report['gate_status']})"
        )
    return 0


def verify_gate_interpreter(project_root: Path, framework: str = "claude") -> tuple[bool, list[str]]:
    """Check that some interpreter the constitutional gate will try can import agentteams (1.0 must-fix).

    The harness runs the gate as ``python3``; when that cannot import agentteams the gate re-executes
    under the pin beside it (``agentteams-python``). If neither works, every content-bearing write
    gets ``ask``/``deny`` instead of a check. This prints the pin's value and resolved target, runs
    ``<pin> -c "import agentteams"`` and the plain ``python3`` (with the gate's in-checkout
    fallback), and fails with the exact fix when neither imports agentteams.

    Args:
        project_root: The generated project root.
        framework: Selects the hooks directory (:data:`GATE_HOOKS_DIR_BY_FRAMEWORK`).

    Returns:
        ``(ok, messages)``; ``ok`` is True when no gate is installed or an interpreter works.

    Raises:
        Nothing.
    """
    hooks_rel = GATE_HOOKS_DIR_BY_FRAMEWORK.get(framework)
    hooks = project_root / hooks_rel if hooks_rel else None
    if hooks is None or not (hooks / "constitutional-gate.py").is_file():
        return True, ["gate interpreter: no constitutional gate installed — nothing to check."]
    pin_file = hooks / GATE_PIN_NAME
    messages: list[str] = []
    pin_ok = False
    try:
        lines = pin_file.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        lines = None
    if lines is None:
        messages.append(f"gate interpreter pin: {pin_file} is missing.")
    else:
        value = lines[0].strip() if lines else ""
        refusal = _pin_refusal(value, project_root)
        if refusal:
            messages.append(f"gate interpreter pin: {value or '(empty)'} — REFUSED by the gate: it {refusal}.")
        else:
            pin_ok = _imports_agentteams([value, "-c", "import agentteams"], hooks)
            messages.append(f"gate interpreter pin: {value} (resolves to {os.path.realpath(value)}) — "
                            + ("imports agentteams." if pin_ok else "CANNOT import agentteams."))
    python3 = shutil.which("python3")
    root_fallback = str(Path(hooks / "constitutional-gate.py").resolve().parents[2])
    py3_ok = bool(python3) and _imports_agentteams(
        [python3, "-c", f"import sys; sys.path.insert(0, {root_fallback!r}); import agentteams"], hooks)
    messages.append(f"hook command python3: {python3 or '(not on PATH)'} — "
                    + ("imports agentteams." if py3_ok else "cannot import agentteams.")
                    + " (The harness resolves python3 from its own PATH, which may differ from this shell's.)")
    if pin_ok or py3_ok:
        return True, messages
    messages.append(
        "ERROR: no interpreter the constitutional gate tries can import agentteams, so it cannot check "
        "writes (it asks or denies each one). Fix: with the Python that has agentteams installed, run "
        f"`<that-python> -c \"import sys; print(sys.executable)\" > {pin_file}` — or re-render this team "
        "from that environment, which rewrites the pin — then re-run `agentteams --check-wiring`.")
    return False, messages


__all__ = ["GATE_COMMAND", "GATE_HOOKS_DIR_BY_FRAMEWORK", "GATE_NOT_CHECKED", "GATE_NOT_WIRED", "GATE_PIN_NAME",
           "GATE_SCRIPT", "GATE_TOOLS", "GATE_UNKNOWN", "GATE_WIRED", "enable_claude_gate", "gate_and_deny_merged",
           "gate_status", "gate_warnings", "print_gate_inactive_note", "run_enable_gate_cli", "runtime_drift",
           "verify_emitted_sandbox_merged", "verify_gate_interpreter"]
