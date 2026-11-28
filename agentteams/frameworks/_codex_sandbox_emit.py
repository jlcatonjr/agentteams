"""
_codex_sandbox_emit.py — the operator-run Codex confinement runner (Phase 1a, 2026-10-08).

Codex's own sandbox cannot nest inside agentteams' framework-neutral launcher
``sandbox/confine-run.sh`` (Codex's sandbox setup fails inside bwrap/Seatbelt), so a confined
Codex team runs Codex with ``--sandbox danger-full-access`` INSIDE the launcher, and the launcher
is the boundary. This module emits ``.codex/confined-run.example.sh``, an INERT example that
wraps the launcher with the settings Codex needs (a writable per-project ``CODEX_HOME`` outside
the repo, host egress for its API). It is the Codex analog of goose's Linux runner
(``_goose_sandbox_emit._build_linux_goose_runner``) and, because the launcher supports both, it
is emitted on Linux AND macOS.

Honest label: Codex ignores a custom agent's ``sandbox_mode`` (spawned agents inherit the
session's sandbox) and every agent command shares the launcher's write access (the project plus
``CODEX_HOME``), so per-role limits on Codex are INSTRUCTION-LEVEL only, except under
``write_policy: "orchestrator-only"`` (Phase 1b, 2026-10-08). There the runner also turns on a
generated PreToolUse role gate (``agentteams/data/codex-role-gate.py``): Codex tags a spawned agent's
calls with ``agent_type``, and the gate limits those to the read-only ``agentteams_readfs`` tools. That
is harness-level (it holds while Codex runs the hook), like Claude's tool grants. Every launch also runs
a self-probe inside the launcher that refuses to start Codex when the boundary doesn't hold. Generation
cannot verify that Codex is actually launched through this script.

Integrity-pinned: it emits a boundary (the runner) and pins the gate's hash.
"""

from __future__ import annotations

import hashlib
import re
import sys
from typing import Any

from agentteams.frameworks._codex_role_gate_emit import (
    CODEX_HOOKS_PROJECT_PATH,
    CODEX_ROLE_GATE_PROJECT_PATH,
    CODEX_ROLE_GATE_SHA256,
    CODEX_TESTED_VERSIONS,
    codex_hooks_json,
    codex_role_gate_enabled,
    role_gate_output_files,
)

__all__ = [
    "CODEX_RUNNER_PROJECT_PATH",
    "CODEX_RUNNER_REL",
    "codex_sandbox_feature_enabled",
    "codex_sandbox_output_files",
]

#: The runner, relative to the Codex agents dir (``.codex/agents/``), so it lands at
#: ``.codex/confined-run.example.sh``.
CODEX_RUNNER_REL = "../confined-run.example.sh"

#: The project-relative location the runner lands at (listed in
#: ``_sandbox_emit.OPERATOR_EXAMPLE_PATHS`` so agents cannot edit what the operator runs next).
CODEX_RUNNER_PROJECT_PATH = ".codex/confined-run.example.sh"

def codex_sandbox_feature_enabled(manifest: dict[str, Any]) -> bool:
    """Return True iff workspace write-confinement is REQUESTED on this Codex manifest.

    Reads both sources of truth, mirroring ``_goose_sandbox_emit._goose_sandbox_feature_enabled``:
    the ``codex:sandbox`` host-feature token (from ``--target-host-features`` and from the
    ``privilege_profile`` expansion) and the ``privilege_profile`` field itself, so a confined
    manifest also emits on the ``convert``/``render`` paths that do not run the
    profile-to-host_features union. The neutral launcher this runner wraps is gated the same way.
    A one-line delegate to :func:`agentteams.sandbox_state.os_sandbox_requested` (P00), so the
    dedicated ``os_sandbox`` switch turns it off (or on) independently of the profile.

    Args:
        manifest: The team manifest.

    Returns:
        Whether confinement is requested.

    Raises:
        ValueError: An invalid ``os_sandbox`` value.
    """
    from agentteams.sandbox_state import os_sandbox_requested

    return os_sandbox_requested(manifest, token="codex:sandbox")


#: Runs INSIDE the launcher as ``bash -c "$SELF_PROBE" codex-confined <codex args>`` and then becomes Codex
#: (``exec "$AGENTTEAMS_CODEX_BIN"``: under a gate, the absolute path the runner version-checked; else ``codex``), so the
#: probe and Codex run under the same profile. It checks that the boundary the runner asked
#: for actually holds, from the inside, and refuses to start Codex otherwise (exit 3). Whether a key, a legacy
#: key file or ``.agentteams`` exists is read OUTSIDE (``AGENTTEAMS_PROBE_*``), because inside, a path the
#: profile denies can look absent and a probe would pass trivially. ``: >>`` opens for append and writes
#: nothing, so a probe that unexpectedly succeeds changes no file.
_RUNNER_SELF_PROBE = (
    "SELF_PROBE='set -u\n"
    'fail(){ echo "SELF-PROBE FAILED: $1. This launch is NOT confined as expected; refusing to start Codex." >&2; exit 3; }\n'
    'unwritable(){ if ( : >> "$1" ) 2>/dev/null; then fail "$1 is writable"; fi; }\n'
    'if [ "$AGENTTEAMS_PROBE_KEYS" = 1 ] && [ -n "$(ls -A "$HOME/.config/agentteams/keys" 2>/dev/null)" ]; then\n'
    '  fail "the signing-key dir is readable"; fi\n'
    'if [ -n "$AGENTTEAMS_PROBE_PEM" ] && head -c 1 "$AGENTTEAMS_PROBE_PEM" >/dev/null 2>&1; then\n'
    '  fail "a legacy signing-key file is readable"; fi\n'
    'if [ "$AGENTTEAMS_PROBE_AT" = 1 ]; then\n'
    '  d="$AGENTTEAMS_ROOT/.agentteams/.self-probe.$$"\n'
    '  if mkdir "$d" 2>/dev/null; then rmdir "$d"; fail "$AGENTTEAMS_ROOT/.agentteams is writable"; fi; fi\n'
    'if [ "$AGENTTEAMS_PROBE_CODEX" = 1 ]; then\n'
    '  d="$AGENTTEAMS_ROOT/.codex/.self-probe.$$"\n'
    '  if mkdir "$d" 2>/dev/null; then rmdir "$d"; fail "$AGENTTEAMS_ROOT/.codex is writable"; fi; fi\n'
    'unwritable "$CODEX_HOME/config.toml"; unwritable "$CODEX_HOME/hooks.json"\n'
    'if [ "$AGENTTEAMS_PROBE_GATE" = 1 ]; then\n'
    '  unwritable "$AGENTTEAMS_ROOT/.codex/hooks.json"; unwritable "$AGENTTEAMS_ROOT/.agentteams/bin/codex-role-gate.py"; fi\n'
    "exec \"$AGENTTEAMS_CODEX_BIN\" \"$@\"'\n"
)


def _runner_label(gate: bool, wasm_gate: bool = False) -> str:
    """Return the runner header's honest label, which depends on whether the role gate is emitted.

    Args:
        gate: Whether :func:`codex_role_gate_enabled` holds for this team.
        wasm_gate: Whether the gate runs in WASM mode (``_codex_wasm_gate.codex_wasm_gate_enabled``; P13).

    Returns:
        Comment lines.
    """
    if wasm_gate:
        return (
            "# WASM NATIVE-EXEC GATE (WASM plan P13): .codex/hooks.json runs .agentteams/bin/codex-role-gate.py\n"
            "# before every tool call in WASM mode: a spawned agent (any call Codex tags with agent_type) outside\n"
            "# AGENTTEAMS_CODEX_NATIVE_KEEP is denied the shell (the probed Bash name, plus unprobed spellings) and\n"
            "# must run code through agentteams_wasm's run_wasm. HARNESS-LEVEL: it holds only while Codex runs the\n"
            "# hook (--dangerously-bypass-hook-trust; the hook files are pinned and read-only in the launcher).\n"
            "# Residuals: an unknown shell tool name passes; Codex lets a call through when a hook TIMES OUT.\n"
            "# Other per-role limits stay INSTRUCTION-LEVEL. agentteams cannot verify that Codex is launched here.\n"
        )
    if gate:
        return (
            "# PER-ROLE LIMITS (write_policy \"orchestrator-only\"): Codex ignores a custom agent's sandbox_mode,\n"
            "# so this runner turns on the generated role gate instead: .codex/hooks.json runs\n"
            "# .agentteams/bin/codex-role-gate.py before every tool call, and a spawned agent (any call Codex\n"
            "# tags with agent_type) may use only the read-only agentteams_readfs tools. That is HARNESS-LEVEL,\n"
            "# like Claude's tool grants: it holds only while Codex runs the hook, which this script arranges\n"
            "# with --dangerously-bypass-hook-trust (the hook files are pinned and read-only in the launcher).\n"
            "# Residual: Codex lets a call through when a hook TIMES OUT; the gate is kept fast for that reason.\n"
            "# The launcher (OS level) keeps the ledger key and .agentteams out of reach for every role.\n"
            "# agentteams cannot verify that Codex is actually launched through this script.\n"
        )
    return (
        "# HONEST LABEL: per-role limits are INSTRUCTION-LEVEL on Codex. Codex ignores a custom agent's\n"
        "# sandbox_mode (spawned agents inherit the session's sandbox), and every agent command shares the\n"
        "# same write access. A checking command's generated outputs are writable for every agent.\n"
        "# agentteams cannot verify that Codex is actually launched through this script.\n"
    )


def _runner_gate_block(writable: str, readfs: bool = True) -> str:
    """Return the runner lines that enforce the role gate's preconditions before launch.

    Checks the gate, the read-only server and ``.codex/hooks.json`` against their pins (refusing a missing,
    symlinked or changed copy), then puts the read-only server's entry in ``CODEX_HOME/config.toml``:
    written when the file is empty, required verbatim when the operator has their own config.

    Also resolves ``codex`` and ``python3`` once, to absolute paths outside every path agents can write
    (:func:`_runner_outside_block`), and refuses a codex-cli the gate was not tested on (:func:`_runner_version_block`).

    Args:
        writable: The runner's write-root bash expressions, space-separated (as passed to ``--writable``).
        readfs: False for the WASM-mode gate (P13): no read-only server is pinned or configured.

    Returns:
        Bash lines.
    """
    from agentteams.frameworks.goose_tool_scoping import READFS_PROTECTED_PATH, READFS_SHA256

    hooks_sha = hashlib.sha256(codex_hooks_json().encode("utf-8")).hexdigest()
    policy = "write_policy orchestrator-only" if readfs else "the WASM native-exec gate"
    return (
        _runner_outside_block(writable) + _runner_version_block() +
        f"# {policy}: the role gate's files must be exactly what agentteams shipped.\n"
        'sha(){ { sha256sum "$1" 2>/dev/null || shasum -a 256 "$1"; } | cut -d" " -f1; }\n'
        'pin(){ if [ ! -f "$1" ] || [ -L "$1" ] || [ "$(sha "$1")" != "$2" ]; then\n'
        '  echo "REFUSING: $1 is missing, a symlink, or not the pinned copy; regenerate the team with agentteams." >&2; exit 2; fi; }\n'
        f'pin "$ROOT/{CODEX_ROLE_GATE_PROJECT_PATH}" {CODEX_ROLE_GATE_SHA256}\n'
        + (f'pin "$ROOT/{READFS_PROTECTED_PATH}" {READFS_SHA256}\n' if readfs else '') +
        f'pin "$ROOT/{CODEX_HOOKS_PROJECT_PATH}" {hooks_sha}\n'
        'case "$ROOT" in *[\\"\\\\]*|*[[:cntrl:]]*)\n'
        '  echo "REFUSING: the project path has a quote, backslash or control character; config.toml cannot name it safely." >&2; exit 2 ;; esac\n'
        '# The gate and the server run under an ABSOLUTE interpreter resolved here, outside the launcher, so no\n'
        '# writable PATH entry (a project venv, say) can stand in for python3. Override: AGENTTEAMS_CODEX_PYTHON.\n'
        'PY="${AGENTTEAMS_CODEX_PYTHON:-$(command -v python3 || true)}"\n'
        'case "$PY" in /*) ;; *) echo "REFUSING: no absolute python3 (set AGENTTEAMS_CODEX_PYTHON)." >&2; exit 2 ;; esac\n'
        'outside "$PY" python3 "set AGENTTEAMS_CODEX_PYTHON to an interpreter outside the project."; PY="$RESOLVED"\n'
        + ('if grep -qs agentteams_readfs "$ROOT/.codex/config.toml"; then   # any form: table, dotted key, inline\n'
           '  echo "REFUSING: $ROOT/.codex/config.toml mentions agentteams_readfs; only the runner may define that server." >&2; exit 2; fi\n'
           if readfs else '') +
        '# Nested Codex config or hooks (subdir/.codex/) would apply to a session started below the root; refuse them.\n'
        '# (|| true: an unreadable dir or head closing the pipe must not kill the runner under pipefail.)\n'
        '# Case-insensitive (APFS resolves .CODEX to .codex); files or symlinks, and a symlinked .codex dir itself.\n'
        'NESTED="$( { find "$ROOT" \\( -path "$ROOT/.git" -o -path "$ROOT/.codex" \\) -prune -o \\\n'
        '  \\( \\( -type f -o -type l \\) \\( -ipath "*/.codex/hooks.json" -o -ipath "*/.codex/config.toml" \\) \\) -print -o \\\n'
        '  \\( -type l -iname .codex \\) -print 2>/dev/null || true; } | head -n 5)"\n'
        'if [ -n "$NESTED" ]; then\n'
        f'  echo "REFUSING: nested Codex config or hooks found; under {policy} only $ROOT/.codex/ may hold them:" >&2\n'
        '  printf \'%s\\n\' "$NESTED" >&2; exit 2; fi\n'
        + (_readfs_config_block(READFS_PROTECTED_PATH) if readfs else "")
    )


#: Seconds the runner waits for ``codex --version`` before refusing.
_VERSION_TIMEOUT_SECONDS = 10
_VERSION_RE = re.compile(r"[0-9]+(?:\.[0-9]+)+", re.ASCII)


def _runner_outside_block(writable: str) -> str:
    """Return the bash ``outside`` function: resolve an absolute program path and refuse one agents could write.

    ``outside PATH WHAT HINT`` follows PATH's symlinks (at most 40), makes its directory physical, and refuses
    (exit 2) a result inside the project, ``CODEX_HOME`` or a write root, or one with a quote, backslash or
    control character. It sets ``RESOLVED``. The runner uses it for ``python3`` and for ``codex``.

    Args:
        writable: The runner's write-root bash expressions, space-separated.

    Returns:
        Bash lines.
    """
    return (
        f'WROOTS=( "$ROOT" "$CODEX_HOME" {writable} )\n'
        '# Follow a symlinked program to its target, so a link from outside into a writable path is caught.\n'
        'outside(){ local p="$1" n=0 t r\n'
        '  while [ -L "$p" ] && [ "$n" -lt 40 ]; do\n'
        '    t="$(readlink "$p")"; case "$t" in /*) p="$t" ;; *) p="$(dirname "$p")/$t" ;; esac; n=$((n + 1)); done\n'
        '  p="$(cd "$(dirname "$p")" && pwd -P)/$(basename "$p")"\n'
        '  for r in "${WROOTS[@]}"; do r="$(cd "$r" 2>/dev/null && pwd -P || printf %s "$r")"\n'
        '    case "$p/" in "$r"/*) echo "REFUSING: $2 at $p is inside a path agents can write; $3" >&2; exit 2 ;; esac; done\n'
        '  case "$p" in *[\\"\\\\]*|*[[:cntrl:]]*) echo "REFUSING: $2 at $p is unquotable; $3" >&2; exit 2 ;; esac\n'
        '  RESOLVED="$p"; }\n'
    )


def _runner_version_block() -> str:
    """Return the runner lines that refuse a codex-cli the role gate was not tested on.

    Resolves ``codex`` once (``CODEX_BIN``, through ``outside``), runs ``"$CODEX_BIN" --version`` outside the
    launcher, and the launcher later starts that same path (``AGENTTEAMS_CODEX_BIN``). The output must be exactly
    ``codex-cli <v>`` and one newline, byte for byte (so a NUL that bash would drop still refuses), for a ``<v>`` in
    :data:`CODEX_TESTED_VERSIONS`, with exit 0 within :data:`_VERSION_TIMEOUT_SECONDS`. Anything else refuses with
    exit 2. There is no way to accept another version short of adding it to the tuple, which re-pins this module.

    Returns:
        Bash lines.

    Raises:
        ValueError: When :data:`CODEX_TESTED_VERSIONS` is empty or an entry is not a dotted number.
    """
    if not CODEX_TESTED_VERSIONS:
        raise ValueError("CODEX_TESTED_VERSIONS is empty: the Codex runner would refuse every codex-cli")
    bad = [v for v in CODEX_TESTED_VERSIONS if not (isinstance(v, str) and _VERSION_RE.fullmatch(v))]
    if bad:
        raise ValueError(f"CODEX_TESTED_VERSIONS entries must be dotted numbers such as 0.160.1, not {bad!r}")
    tested = ", ".join(CODEX_TESTED_VERSIONS)
    patterns = "|".join(f"$'{len(f'codex-cli {v}'.encode()) + 1}:codex-cli {v}\\n'" for v in CODEX_TESTED_VERSIONS)
    secs = _VERSION_TIMEOUT_SECONDS
    return (
        "# The role gate reads hook input Codex does not document, so it runs only on a codex-cli it was tested on.\n"
        "# codex is resolved once; the launcher starts exactly the path checked here.\n"
        'CODEX_BIN="$(command -v codex || true)"\n'
        'case "$CODEX_BIN" in /*) ;; *) echo "REFUSING: codex on PATH is not a program file ($CODEX_BIN)." >&2; exit 2 ;; esac\n'
        'outside "$CODEX_BIN" codex "install codex-cli outside the project and its write roots."; CODEX_BIN="$RESOLVED"\n'
        "# Output goes to a file, not a pipe, so a process that keeps the output open cannot stall the check.\n"
        'VF="$(mktemp "${TMPDIR:-/tmp}/codex-version.XXXXXX")" || {\n'
        '  echo "REFUSING: cannot create a temporary file to read codex --version (check TMPDIR)." >&2; exit 2; }\n'
        """trap 'rm -f "$VF"; exit 2' INT TERM HUP\n"""
        '"$CODEX_BIN" --version </dev/null >"$VF" 2>/dev/null & VP=$!\n'
        """{ trap 'kill "$VS"; exit 0' TERM; """
        f'sleep {secs} & VS=$!; wait "$VS"; kill -9 "$VP"; }} >/dev/null 2>&1 & VW=$!\n'
        'VR=0; wait "$VP" || VR=$?; kill "$VW" 2>/dev/null || true\n'
        'VB="$(wc -c < "$VF")"; CV="$(cat "$VF"; echo .)"; rm -f "$VF"; trap - INT TERM HUP\n'
        'CV="${CV%.}"; [ "$VR" = 0 ] || CV=""\n'
        f'case "$((VB)):$CV" in {patterns}) ;; *)\n'
        '  SEEN="$( { printf %s "$CV" | head -n 1 | LC_ALL=C tr -cd "[:print:]" | cut -c1-80; } || true)"\n'
        f'  echo "REFUSING: the agentteams role gate was tested only on codex-cli {tested}, and $CODEX_BIN --version" >&2\n'
        f'  echo "  reported \'${{SEEN:-nothing usable (it failed, printed nothing or took over {secs} seconds)}}\'. A codex-cli it was not tested on may" >&2\n'
        '  echo "  send hook input the gate misreads, which would let spawned agents past it. Install a tested version" >&2\n'
        f'  echo "  (for example: npm install -g @openai/codex@{CODEX_TESTED_VERSIONS[-1]}) and rerun, or update agentteams" >&2\n'
        '  echo "  to a release that lists yours." >&2; exit 2 ;; esac\n'
    )


def _readfs_config_block(readfs_path: str) -> str:
    """The runner lines that put the read-only server's entry in ``CODEX_HOME/config.toml`` (write policy only)."""
    return (
        'READFS_TOML="[mcp_servers.agentteams_readfs]\n'
        'command = \\"$PY\\"\n'
        f'args = [\\"-I\\", \\"-S\\", \\"$ROOT/{readfs_path}\\", \\"--root\\", \\"$ROOT\\"]"\n'
        'if [ ! -s "$CODEX_HOME/config.toml" ]; then printf \'%s\\n\' "$READFS_TOML" > "$CODEX_HOME/config.toml"\n'
        'elif [ "$(grep -xF -A2 -- "[mcp_servers.agentteams_readfs]" "$CODEX_HOME/config.toml")" != "$READFS_TOML" ]; then\n'
        '  echo "REFUSING: $CODEX_HOME/config.toml lacks the read-only server agents need under write_policy" >&2\n'
        '  echo "orchestrator-only (exactly once, as one block). Add these lines to it (outside the launcher), then rerun:" >&2\n'
        '  printf \'%s\\n\' "$READFS_TOML" >&2; exit 2; fi\n'
    )


def confined_home_bash(var: str, subdir: str, override_env: str) -> str:
    """Return the bash that places and validates a writable tool home for a launcher-run agent CLI.

    Shared by the Codex and Grok runners (``CODEX_HOME`` / ``GROK_HOME``). Defines ``refuse`` and
    ``check_home``, sets ``$var`` to ``$override_env`` or ``~/.config/agentteams/<subdir>/<project>-<hash>``,
    and refuses (before anything is created, then again with symlinks resolved) a relative path, ``/``, ``//``,
    ``.``/``..`` segments, anywhere in ``~/.config/agentteams`` outside ``<subdir>/``, ``$HOME`` or a parent of
    it, the project or a parent of it, and anything inside the project.

    Args:
        var: The environment variable naming the home (e.g. ``CODEX_HOME``).
        subdir: Its allowed directory under ``~/.config/agentteams`` (e.g. ``codex-home``).
        override_env: The variable an operator sets to choose another home.

    Returns:
        The bash text (newline-terminated lines).

    Raises:
        Nothing.
    """
    return (
        f'refuse(){{ echo "REFUSING {var}=$1: $2" >&2; exit 2; }}\n'
        f'check_home(){{   # path home cfg root -> refuse unless an allowed {var} placement\n'
        '  case "$1" in /*) ;; *) refuse "$1" "it must be an absolute path" ;; esac\n'
        '  case "$1" in /|*//*) refuse "$1" "it must not be / or contain //" ;; esac\n'
        '  case "/$1/" in */../*|*/./*) refuse "$1" "it must not contain . or .. segments" ;; esac\n'
        '  case "$1/" in\n'
        f'    "$3/{subdir}/"?*) ;;\n'
        f'    "$3"/*) refuse "$1" "inside ~/.config/agentteams it must be under {subdir}/ (the keys and operator files stay out of reach)" ;;\n'
        '  esac\n'
        '  case "$2/" in "$1"/*) refuse "$1" "it is \\$HOME or one of its parents" ;; esac\n'
        '  case "$4/" in "$1"/*) refuse "$1" "it is this project or one of its parents" ;; esac\n'
        '  case "$1/" in "$4"/*) refuse "$1" "it is inside this project; keep it outside the repo" ;; esac\n'
        '}\n'
        'HASH="$(printf %s "$ROOT" | { sha256sum 2>/dev/null || shasum -a 256; } | cut -c1-12)"\n'
        f'{var}="${{{override_env}:-$HOME/.config/agentteams/{subdir}/$(basename "$ROOT")-$HASH}}"\n'
        f'check_home "${{{var}%/}}" "$HOME" "$HOME/.config/agentteams" "$ROOT"   # BEFORE anything is created\n'
        f'mkdir -p "${var}"; {var}="$(cd "${var}" && pwd -P)"\n'
        'HOME_P="$(cd "$HOME" && pwd -P)"; CFG_P="$HOME_P/.config/agentteams"\n'
        '[ -d "$CFG_P" ] && CFG_P="$(cd "$CFG_P" && pwd -P)"\n'
        f'check_home "${var}" "$HOME_P" "$CFG_P" "$ROOT"   # again with symlinks resolved\n'
    )


def _build_codex_runner(manifest: dict[str, Any]) -> str:
    """Build the INERT ``.codex/confined-run.example.sh`` text.

    Paths it computes itself (the project, ``CODEX_HOME``, scratch) come from its own location and
    ``$HOME`` at run time. The only brief-derived values are the ``workspace_write_roots`` (validated, then
    single-quoted by the goose runner's helper) and, for an ``exclusive`` team, the ``protected_read_paths``
    carried as ``--exclude`` (unsafe ones skipped with a visible note), so nothing from the brief can expand
    in the operator's shell.

    Args:
        manifest: The team manifest.

    Returns:
        The bash script text.
    """
    from agentteams.frameworks._goose_sandbox_emit import _runner_root_expr
    from agentteams.frameworks._write_roots import runner_exclude_flags, validate_write_roots

    roots = validate_write_roots(manifest.get("workspace_write_roots") or ["."], manifest)
    root_exprs = " ".join(_runner_root_expr(r) for r in roots)
    writable_flags = " ".join(f"--writable {_runner_root_expr(r)}" for r in roots)
    exclude_flags, skipped_note = runner_exclude_flags(manifest)
    gate = codex_role_gate_enabled(manifest)
    from agentteams.frameworks._codex_wasm_gate import codex_wasm_gate_enabled, runner_env_flags

    wasm_gate = codex_wasm_gate_enabled(manifest)   # P13: never together with gate (needs no write_policy)
    hook = gate or wasm_gate
    gate_block = _runner_gate_block(root_exprs, readfs=gate) if hook else ""
    # METAPLAN R1 (P00 D11): .agentteams is protected unconditionally below; when WASM is on, also each MCP config
    # path that launches agentteams_wasm (validated plain relative paths, so safe unquoted in the loop).
    from agentteams.frameworks._control_plane_protect import control_plane_for

    extra = control_plane_for(manifest) or ()
    extra_block = (f'for p in {" ".join(extra)}; do [ -e "$ROOT/$p" ] && PROTECT+=( --protect "$ROOT/$p" ); done\n'
                   if extra else "")
    bypass = " --dangerously-bypass-hook-trust" if hook else ""
    # Under the write policy the runner pins WASM mode off and marks the policy, so the gate never runs in WASM mode
    # there whatever the launcher's environment carries (an explicit --setenv wins over --env-allow).
    policy_flags = " --setenv AGENTTEAMS_CODEX_WASM=0 --setenv AGENTTEAMS_CODEX_WRITE_POLICY=1" if gate else ""
    py_setenv = ((' --setenv AGENTTEAMS_PYTHON="$PY" --setenv AGENTTEAMS_CODEX_BIN="$CODEX_BIN"' if hook
                  else " --setenv AGENTTEAMS_CODEX_BIN=codex") + policy_flags
                 + (runner_env_flags(manifest) if wasm_gate else ""))
    return (
        "#!/usr/bin/env bash\n"
        "# .codex/confined-run.example.sh - EXAMPLE: run Codex inside agentteams' launcher (Linux + macOS).\n"
        "# INERT / operator-run: agentteams never runs this or edits your Codex config. Adapt and run it:\n"
        "#   .codex/confined-run.example.sh                 # interactive Codex\n"
        "#   .codex/confined-run.example.sh exec \"...\"      # any codex arguments pass through\n"
        "#\n"
        "# WHY CODEX'S OWN SANDBOX IS OFF: Codex's sandbox cannot nest inside sandbox/confine-run.sh (its\n"
        "# sandbox setup fails inside bwrap/Seatbelt). So Codex runs with --sandbox danger-full-access\n"
        "# INSIDE the launcher, and the launcher is the boundary: writes reach only the project's write roots\n"
        "# and CODEX_HOME, the agentteams control plane, .agentteams and prompt roots are read-only, and\n"
        "# credential dirs (including ~/.config/agentteams/keys) are masked. Run Codex this way or not at\n"
        "# all: outside the launcher, danger-full-access confines nothing.\n"
        "#\n"
        + _runner_label(gate, wasm_gate) +
        "#\n"
        "# CODEX_HOME: Codex must write its home (sessions, logs, auth), so it is writable for every agent\n"
        "# command. Default: $HOME/.config/agentteams/codex-home/<project>-<hash>; override with\n"
        "# AGENTTEAMS_CODEX_HOME. It must be strictly under ~/.config/agentteams/codex-home/ or outside\n"
        "# ~/.config/agentteams entirely, and never $HOME, an ancestor of it, inside this project, or an\n"
        "# ancestor of it. Authenticate it once, OUTSIDE the launcher:  CODEX_HOME=<that dir> codex login\n"
        "# Before launch, config.toml, hooks.json, AGENTS.md and AGENTS.override.md (and the rules/ prompts/\n"
        "# skills/ plugins/ dirs) are created empty if absent and then made read-only, so a confined agent\n"
        "# cannot plant config, hooks, instructions or plugin code that Codex would honour on its next run,\n"
        "# inside or outside the launcher.\n"
        "# Its auth is readable by every agent command.\n"
        "#\n"
        "# EGRESS: host by default, because Codex must reach its API. Host egress lets a confined process\n"
        "# reach any host, so whatever it can read (the Codex auth included) could leave the box. For a\n"
        "# pinned loopback proxy instead, set CODEX_CONFINE_EGRESS=proxy and add --proxy ADDR:PORT to the\n"
        "# exec line below (confine-run.sh --egress proxy; see the agentteams sandboxing guide).\n"
        "#\n"
        "# RUN AS THE WORKSPACE-OWNING USER, not root (on Linux, bwrap --unshare-user as root loses DAC\n"
        "# over your files).\n"
        "set -euo pipefail\n"
        'HERE="$(cd "$(dirname "$0")" && pwd -P)"; ROOT="$(cd "$HERE/.." && pwd -P)"; REPO_ROOT="$ROOT"\n'
        'LAUNCHER="$ROOT/sandbox/confine-run.sh"\n'
        '[ -x "$LAUNCHER" ] || { echo "neutral launcher missing at $LAUNCHER (is confinement emitted for this team?)" >&2; exit 1; }\n'
        '[ "$(id -u)" -ne 0 ] || echo "WARNING: running as root; run as the workspace user." >&2\n'
        'command -v codex >/dev/null 2>&1 || { echo "codex not found on PATH" >&2; exit 1; }\n'
        + confined_home_bash("CODEX_HOME", "codex-home", "AGENTTEAMS_CODEX_HOME") +
        '# Config Codex trusts on its next run: create empty if absent, then protect, so it cannot be planted.\n'
        'for d in rules prompts skills plugins; do mkdir -p "$CODEX_HOME/$d"; done\n'
        '[ -e "$CODEX_HOME/config.toml" ] || : > "$CODEX_HOME/config.toml"\n'
        'for f in AGENTS.md AGENTS.override.md; do [ -e "$CODEX_HOME/$f" ] || : > "$CODEX_HOME/$f"; done\n'
        '[ -e "$CODEX_HOME/hooks.json" ] || printf \'{}\\n\' > "$CODEX_HOME/hooks.json"\n'
        + gate_block +
        f'if awk -v gate={int(gate)} \'gate && $0 == "[mcp_servers.agentteams_readfs]" {{ next }}\n'
        '    /^[[:space:]]*(approval_policy|sandbox_mode|notify)[[:space:]]*=/ || /^[[:space:]]*\\[(mcp_servers|sandbox_workspace_write|hooks|plugins)/ || /^[[:space:]]*plugins\\./ { f = 1 }\n'
        '    END { exit !f }\' "$CODEX_HOME/config.toml"; then\n'
        '  echo "WARNING: $CODEX_HOME/config.toml sets security-relevant keys; review it (it is read-only in the sandbox, but Codex honours it)." >&2\n'
        'fi\n'
        'SCRATCH="${CODEX_CONFINE_SCRATCH:-$(mktemp -d "${TMPDIR:-/tmp}/codex-confined.XXXXXX")}"\n'
        'PROTECT=()\n'
        'if [ -e "$ROOT/.agentteams" ]; then PROTECT+=( --protect "$ROOT/.agentteams" ); fi\n'
        'if [ -e "$ROOT/.agentteams-status" ]; then PROTECT+=( --protect "$ROOT/.agentteams-status" ); fi\n'
        + extra_block +
        'for f in config.toml hooks.json AGENTS.md AGENTS.override.md rules prompts skills plugins; do\n'
        '  PROTECT+=( --protect "$CODEX_HOME/$f" ); done\n'
        'EGRESS="${CODEX_CONFINE_EGRESS:-host}"\n'
        + skipped_note +
        '# Self-probe facts are read OUTSIDE the launcher (inside, a denied path can look absent).\n'
        'PK=0; [ -n "$(ls -A "$HOME/.config/agentteams/keys" 2>/dev/null)" ] && PK=1\n'
        'PA=0; [ -e "$ROOT/.agentteams" ] && PA=1\n'
        'PC=0; [ -d "$ROOT/.codex" ] && PC=1\n'
        'PEM=""; for p in "$HOME"/.config/agentteams/*.pem; do [ -f "$p" ] && { PEM="$p"; break; }; done\n'
        + _RUNNER_SELF_PROBE +
        f'exec "$LAUNCHER" --scratch "$SCRATCH" {writable_flags} --writable "$CODEX_HOME" \\\n'
        f'  ${{PROTECT[@]+"${{PROTECT[@]}}"}} --protect-prompt-roots{exclude_flags} --egress "$EGRESS" \\\n'
        f'  --setenv CODEX_HOME="$CODEX_HOME" --setenv AGENTTEAMS_ROOT="$ROOT" --setenv AGENTTEAMS_CODEX_CONFINED=1 \\\n'
        f'  --setenv AGENTTEAMS_PROBE_KEYS="$PK" --setenv AGENTTEAMS_PROBE_AT="$PA" --setenv AGENTTEAMS_PROBE_GATE={int(hook)} \\\n'
        f'  --setenv AGENTTEAMS_PROBE_PEM="$PEM" --setenv AGENTTEAMS_PROBE_CODEX="$PC"{py_setenv} --env-allow PATH --env-allow HOME \\\n'
        f'  -- bash -c "$SELF_PROBE" codex-confined --sandbox danger-full-access{bypass} "$@"\n'
    )


def codex_sandbox_output_files(
    manifest: dict[str, Any], platform: str | None = None
) -> list[tuple[str, str]]:
    """Return the ``(rel_path, content)`` files for the Codex confinement runner, or ``[]``.

    Emits ``.codex/confined-run.example.sh`` when, and only when, confinement is requested for
    this Codex team (:func:`codex_sandbox_feature_enabled`) AND the build host is Linux or macOS,
    the two platforms where the neutral launcher it wraps is emitted
    (``_linux_sandbox_emit.linux_sandbox_output_files`` / ``macos_sandbox_output_files``).
    Elsewhere there is no launcher to wrap, so nothing is emitted.

    Args:
        manifest: The team manifest.
        platform: Override for the platform string (defaults to live ``sys.platform``); lets
            tests exercise each branch deterministically.

    Under ``write_policy: "orchestrator-only"`` (:func:`codex_role_gate_enabled`) it also emits the role
    gate (``.agentteams/bin/codex-role-gate.py``), the read-only file server Goose uses under the policy
    (``.agentteams/bin/goose-readfs-mcp.py``) and ``.codex/hooks.json``, each checked against its pin.

    Returns:
        The runner (plus the role-gate files under the policy), or ``[]``.

    Raises:
        FileNotFoundError: When the role gate or read-only server is missing from the install.
        ValueError: When either doesn't match its pinned hash.
    """
    if not codex_sandbox_feature_enabled(manifest):
        return []
    plat = sys.platform if platform is None else platform
    if not (plat.startswith("linux") or plat.startswith("darwin")):
        return []
    files = [(CODEX_RUNNER_REL, _build_codex_runner(manifest))]
    if codex_role_gate_enabled(manifest):
        files += role_gate_output_files()
    else:
        from agentteams.frameworks._codex_wasm_gate import codex_wasm_gate_enabled, wasm_gate_output_files

        if codex_wasm_gate_enabled(manifest):   # P13: the same pinned gate, run in WASM mode by the runner
            files += wasm_gate_output_files()
    return files
