"""hook_guard.py — Thin Antigravity PreToolUse / PostToolUse constitutional guard shim (R1).

Reads Antigravity hook JSON on ``stdin``, applies a minimal fail-closed trust-root and
destructive-command classifier on ``PreToolUse``, delegates read-only clearance verification to
:func:`agentteams.cli.security_gate.check_clearance` when a governed team directory is present,
and emits Antigravity protojson ``{"decision": "deny", "reason": "..."}`` with exit code ``0``
on any block or malformed ``PreToolUse`` payload.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, TextIO

_DESTRUCTIVE_CMD_RE = re.compile(
    r"(?:"
    r"\brm\s+-[^\s]*r[^\s]*f\b|"
    r"\bgit\s+push\s+(?:--force|-f)\b|"
    r"\bgit\s+reset\s+--hard\b|"
    r"\bgit\s+clean\s+-[^\s]*f\b"
    r")",
    re.IGNORECASE,
)

_TRUST_ROOT_PATH_RE = re.compile(
    r"(?:^|[\\/\s\"'])(?:"
    r"\.agentteams/|"
    r"references/security-decisions\.log\.csv|"
    r"references/security-approvers\.txt|"
    r"references/authorized-managers\.txt|"
    r"references/enforcement-integrity\.json|"
    r"\.claude/hooks/|"
    r"\.github/hooks/|"
    r"\.agents/hooks\.json"
    r")",
    re.IGNORECASE,
)


def _deny(reason: str) -> dict[str, Any]:
    return {"decision": "deny", "reason": reason}


def _resolve_team_output_dir(workspace: Path) -> Path | None:
    for rel in (".agents/agents", ".claude/agents", ".github/agents", ".codex/agents", ".goose"):
        candidate = workspace / rel
        if candidate.is_dir():
            return candidate
    return None


def evaluate_pre_tool_use(payload: Any, *, workspace: Path | None = None) -> dict[str, Any] | None:
    """Return a deny dict if *payload* violates trust-root or destructive-command rules, else ``None``."""
    if not isinstance(payload, dict):
        return _deny("hook_guard fail-closed: malformed PreToolUse JSON payload (expected object)")

    tool_name = str(payload.get("tool_name") or payload.get("toolName") or "").strip()
    tool_input = payload.get("tool_input") if "tool_input" in payload else payload.get("toolInput")
    if tool_input is None:
        tool_input = {}
    if not isinstance(tool_input, dict):
        return _deny("hook_guard fail-closed: malformed tool_input (expected object)")

    cmd = str(tool_input.get("CommandLine") or tool_input.get("command") or "").strip()
    target_path = str(
        tool_input.get("Path") or tool_input.get("path") or tool_input.get("file_path") or ""
    ).strip()

    reason: str | None = None
    if cmd and _DESTRUCTIVE_CMD_RE.search(cmd):
        reason = f"destructive command blocked by hook_guard: {cmd[:120]}"
    elif cmd and _TRUST_ROOT_PATH_RE.search(cmd):
        reason = "command references a protected trust-root path; requires explicit security clearance"
    elif target_path and _TRUST_ROOT_PATH_RE.search(target_path):
        reason = f"write to protected trust-root path {target_path!r} blocked by hook_guard"

    if reason is None:
        return None

    # Delegate read-only clearance verification to security_gate.check_clearance when available
    if workspace is not None:
        output_dir = _resolve_team_output_dir(workspace)
        if output_dir is not None:
            try:
                from agentteams.cli.security_gate import check_clearance

                action_id = str(tool_input.get("action_id") or cmd or target_path or tool_name)
                cleared, _detail = check_clearance(output_dir, action=action_id)
                if cleared:
                    return None
            except Exception:  # noqa: BLE001 — fail closed on any clearance-check error
                pass

    return _deny(reason)


def main(argv: list[str] | None = None, *, stdin: TextIO | None = None, stdout: TextIO | None = None) -> int:
    """CLI entrypoint for ``python3 -m agentteams.hook_guard``."""
    parser = argparse.ArgumentParser(prog="python3 -m agentteams.hook_guard")
    parser.add_argument("--event", choices=("PreToolUse", "PostToolUse"), required=True)
    parser.add_argument("--workspace", type=Path, default=None)
    args = parser.parse_args(argv)

    src = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    raw = src.read()

    if args.event == "PostToolUse":
        # Non-blocking audit event
        return 0

    try:
        payload = json.loads(raw) if raw.strip() else None
    except ValueError:
        out.write(json.dumps(_deny("hook_guard fail-closed: invalid JSON on PreToolUse stdin")) + "\n")
        out.flush()
        return 0

    decision = evaluate_pre_tool_use(payload, workspace=args.workspace)
    if decision is not None:
        out.write(json.dumps(decision) + "\n")
        out.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
