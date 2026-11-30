"""Codex Phase 1b: the role gate (write_policy orchestrator-only) and the runner's in-launcher self-probe.

Live evidence for the hook contract these tests encode (codex-cli 0.160.1): a spawned agent's PreToolUse input
carries ``agent_type``; the top-level session's doesn't; exit 2 blocks and exit 1 lets the call through; untrusted
project hooks are skipped unless ``--dangerously-bypass-hook-trust``. See
``references/plans/codex-enforced-sandbox.design.md``.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams.frameworks import _codex_role_gate_emit as gate_emit
from agentteams.frameworks import _codex_sandbox_emit as emit
from agentteams.frameworks.codex import CodexAdapter
from agentteams.frameworks.goose_tool_scoping import READFS_PROTECTED_PATH, READFS_SHA256

REPO = Path(__file__).resolve().parent.parent
GATE = REPO / "agentteams" / "data" / "codex-role-gate.py"
_POLICY = {"write_policy": "orchestrator-only", "privilege_profile": "confined", "workspace_write_roots": ["."]}


def _gate_module():
    spec = importlib.util.spec_from_file_location("codex_role_gate", GATE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --- the gate itself -------------------------------------------------------------------------------------------

def test_pinned_hash_matches_the_shipped_gate() -> None:
    assert hashlib.sha256(GATE.read_bytes()).hexdigest() == gate_emit.CODEX_ROLE_GATE_SHA256


def test_gate_is_package_data_and_integrity_pinned() -> None:
    from agentteams.integrity import ENFORCEMENT_MODULES

    assert '"data/**"' in (REPO / "pyproject.toml").read_text(encoding="utf-8")
    assert "agentteams/data/codex-role-gate.py" in ENFORCEMENT_MODULES
    assert "agentteams/frameworks/_codex_sandbox_emit.py" in ENFORCEMENT_MODULES
    assert "agentteams/frameworks/_codex_role_gate_emit.py" in ENFORCEMENT_MODULES


@pytest.mark.parametrize("event, allowed", [
    ({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, True),                       # top-level session
    ({"hook_event_name": "PreToolUse", "agent_type": "", "tool_name": "Bash"}, True),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator",
      "tool_name": "mcp__agentteams_readfs__read_file"}, True),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": "Bash"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": "apply_patch"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": "collaborationspawn_agent"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "orchestrator", "tool_name": "Bash"}, False),  # a spawned one
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator",
      "tool_name": "mcp__agentteams_readfs__write_file"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": "mcp__github__create_issue"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": None}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": 7, "tool_name": "Bash"}, False),
    ({"hook_event_name": "PreToolUse", "agent_type": "default", "tool_name": "Bash"}, False),  # generic subagent
    ({"hook_event_name": "PreToolUse", "agent_id": "01a1", "tool_name": "Bash"}, False),      # id without a type
    ({"agent_type": "qa", "tool_name": "Bash"}, False),                                      # no event name
    ({"hook_event_name": "SessionStart"}, False),                                            # only PreToolUse wired
    (["not", "a", "dict"], False),
])
def test_decide(event: object, allowed: bool) -> None:
    assert (_gate_module().decide(event, confined=True) is None) is allowed


def test_decide_denies_everything_outside_the_runner() -> None:
    assert _gate_module().decide({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, confined=False)


def _run_gate(stdin: bytes, confined: bool = True) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "AGENTTEAMS_CODEX_CONFINED"}
    if confined:
        env["AGENTTEAMS_CODEX_CONFINED"] = "1"
    return subprocess.run([sys.executable, "-I", "-S", str(GATE)], input=stdin, env=env, capture_output=True)


def test_gate_exit_codes() -> None:
    allow = _run_gate(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash"}).encode())
    assert allow.returncode == 0 and allow.stderr == b""
    deny = _run_gate(json.dumps({"hook_event_name": "PreToolUse", "agent_type": "qa", "tool_name": "Bash"}).encode())
    assert deny.returncode == 2 and b"agentteams role gate" in deny.stderr
    for bad in (b"", b"{not json", b"\xff\xfe"):                       # malformed input never allows
        assert _run_gate(bad).returncode == 2
    assert _run_gate(b" " * (5 * 1024 * 1024)).returncode == 2              # oversized input never allows
    unconfined = _run_gate(json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash"}).encode(), False)
    assert unconfined.returncode == 2 and b"confined-run.example.sh" in unconfined.stderr


def test_hooks_json_runs_the_gate_and_blocks_on_any_failure() -> None:
    data = json.loads(gate_emit.codex_hooks_json())
    [group] = data["hooks"]["PreToolUse"]
    assert group["matcher"] == ".*"
    [hook] = group["hooks"]
    assert hook["command"] == ('"$AGENTTEAMS_PYTHON" -I -S '
                               f'"$AGENTTEAMS_ROOT/{gate_emit.CODEX_ROLE_GATE_PROJECT_PATH}" || exit 2')
    assert hook["timeout"] == gate_emit.HOOK_TIMEOUT_SECONDS


# --- emission and the ownership guard -------------------------------------------------------------------------

def test_policy_emits_the_gate_files_and_plain_confinement_does_not() -> None:
    files = dict(emit.codex_sandbox_output_files(dict(_POLICY), platform="darwin"))
    assert set(files) == {emit.CODEX_RUNNER_REL, f"../../{gate_emit.CODEX_ROLE_GATE_PROJECT_PATH}",
                          f"../../{READFS_PROTECTED_PATH}", "../hooks.json"}
    assert files[f"../../{gate_emit.CODEX_ROLE_GATE_PROJECT_PATH}"] == GATE.read_text(encoding="utf-8")
    assert hashlib.sha256(files[f"../../{READFS_PROTECTED_PATH}"].encode()).hexdigest() == READFS_SHA256
    assert [r for r, _ in emit.codex_sandbox_output_files({"privilege_profile": "confined"}, platform="darwin")] \
        == [emit.CODEX_RUNNER_REL]


def test_a_gate_that_does_not_match_its_pin_is_refused(monkeypatch) -> None:
    monkeypatch.setattr(gate_emit, "CODEX_ROLE_GATE_SHA256", "0" * 64)
    with pytest.raises(ValueError, match="pinned hash"):
        emit.codex_sandbox_output_files(dict(_POLICY), platform="linux")


def test_hooks_json_ownership(tmp_path: Path) -> None:
    hooks = tmp_path / ".codex" / "hooks.json"
    hooks.parent.mkdir()
    assert gate_emit.codex_hooks_json_is_ours(hooks)                                   # absent
    hooks.write_text(gate_emit.codex_hooks_json(), encoding="utf-8")
    assert gate_emit.codex_hooks_json_is_ours(hooks)
    for foreign in ('{"hooks": {"Stop": []}}', "not json", '{"hooks": {"PreToolUse": [{"hooks": '
                    '[{"type": "command", "command": "my-linter"}]}]}}'):
        hooks.write_text(foreign, encoding="utf-8")
        assert not gate_emit.codex_hooks_json_is_ours(hooks), foreign
    hooks.unlink()
    (tmp_path / "elsewhere.json").write_text(gate_emit.codex_hooks_json(), encoding="utf-8")
    hooks.symlink_to(tmp_path / "elsewhere.json")
    assert not gate_emit.codex_hooks_json_is_ours(hooks)


def test_guard_keeps_an_operators_hooks_json(tmp_path: Path) -> None:
    agents = tmp_path / ".codex" / "agents"
    agents.mkdir(parents=True)
    (tmp_path / ".codex" / "hooks.json").write_text('{"hooks": {"Stop": []}}', encoding="utf-8")
    kept, notices = CodexAdapter().guard_rendered_files([("../hooks.json", "{}"), ("x.toml", "")], agents)
    assert kept == [("x.toml", "")]
    assert any("not generated by agentteams" in n and "refuse to start" in n for n in notices)


def test_non_orchestrators_get_the_role_gate_reading_section() -> None:
    agent = "---\nname: Navigator\ndescription: d\ntools: [read, search, todo]\n---\n# Navigator\n\nBody.\n"
    gated = CodexAdapter().render_agent_file(agent, "navigator", dict(_POLICY))
    plain = CodexAdapter().render_agent_file(agent, "navigator", {"privilege_profile": "confined"})
    assert "Reading on Codex (role gate)" in gated and "`sed -n`" not in gated
    assert "Reading on Codex (role gate)" not in plain and "`sed -n`" in plain


# --- the runner -----------------------------------------------------------------------------------------------

def _project(tmp_path: Path, manifest: dict, launcher: str) -> tuple[Path, dict]:
    proj, home, bindir = tmp_path / "proj", tmp_path / "home", tmp_path / "bin"
    for d in (proj / ".codex" / "agents", proj / "sandbox", home, bindir):
        d.mkdir(parents=True, exist_ok=True)
    for rel, text in emit.codex_sandbox_output_files(manifest, platform="linux"):
        out = Path(os.path.normpath(proj / ".codex" / "agents" / rel))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
    stub = proj / "sandbox" / "confine-run.sh"
    stub.write_text(launcher, encoding="utf-8")
    stub.chmod(0o755)
    _fake_codex(bindir, _TESTED_LINE)
    env = {"HOME": str(home), "PATH": f"{bindir}{os.pathsep}{os.environ.get('PATH', '')}", "TMPDIR": str(tmp_path),
           "AGENTTEAMS_CODEX_HOME": str(home / ".config" / "agentteams" / "codex-home" / "proj")}
    return proj, env


_TESTED = gate_emit.CODEX_TESTED_VERSIONS[-1]
_TESTED_LINE = f"codex-cli {_TESTED}\n".encode()


def _fake_codex(bindir: Path, version_output: bytes, version_tail: str = "") -> Path:
    """A stand-in ``codex`` (never the real one): ``--version`` prints exactly *version_output*, then runs the tail.

    Started otherwise, it prints ``CODEX STARTED <its own path> <args>``.
    """
    bindir.mkdir(parents=True, exist_ok=True)
    (bindir / "codex.version").write_bytes(version_output)
    (bindir / "codex").write_text(
        '#!/bin/sh\nif [ "$1" = --version ]; then cat "$(dirname "$0")/codex.version"; '
        f'{version_tail or "exit 0"}; fi\necho "CODEX STARTED $0 $*"\n', encoding="utf-8")
    (bindir / "codex").chmod(0o755)
    return bindir / "codex"


_ARGV_LAUNCHER = '#!/usr/bin/env bash\nprintf "%s\\n" "$@"\n'
#: Honours --setenv and runs the command, confining nothing: what a broken or bypassed boundary looks like.
_UNCONFINED_LAUNCHER = (
    "#!/usr/bin/env bash\n"
    'while [ $# -gt 0 ]; do case "$1" in --) shift; break ;; --setenv) export "$2"; shift 2 ;;\n'
    "  --protect-prompt-roots) shift ;; *) shift 2 ;; esac; done\n"
    'exec "$@"\n'
)


def _bash() -> str:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash not available")
    return bash


def test_runner_checks_pins_writes_the_server_entry_and_trusts_the_hook(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    out = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH), "exec", "hi"], env=env,
                         capture_output=True, text=True, check=True)
    argv = out.stdout.splitlines()
    assert argv[argv.index("--") + 1:argv.index("--") + 3] == ["bash", "-c"]      # the probe text is multi-line
    assert argv[argv.index("codex-confined"):] == ["codex-confined", "--sandbox", "danger-full-access",
                                                   "--dangerously-bypass-hook-trust", "exec", "hi"]
    for setenv in ("AGENTTEAMS_CODEX_CONFINED=1", "AGENTTEAMS_PROBE_GATE=1", f"AGENTTEAMS_ROOT={proj.resolve()}",
                   "AGENTTEAMS_CODEX_WASM=0", "AGENTTEAMS_CODEX_WRITE_POLICY=1"):
        assert setenv in argv, setenv
    assert "AGENTTEAMS_CODEX_WASM=1" not in argv
    [py] = [a.split("=", 1)[1] for a in argv if a.startswith("AGENTTEAMS_PYTHON=")]
    assert py.startswith("/")                                                   # absolute, resolved outside
    config = (Path(env["AGENTTEAMS_CODEX_HOME"]) / "config.toml").read_text(encoding="utf-8")
    assert config.startswith(f'[mcp_servers.agentteams_readfs]\ncommand = "{py}"\n')
    assert f'"{proj.resolve()}/{READFS_PROTECTED_PATH}", "--root", "{proj.resolve()}"]' in config
    assert "security-relevant keys" not in out.stderr                       # its own entry doesn't trip the warning


def test_runner_without_the_policy_has_no_trust_bypass(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, {"privilege_profile": "confined"}, _ARGV_LAUNCHER)
    argv = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                          text=True, check=True).stdout.splitlines()
    assert "--dangerously-bypass-hook-trust" not in argv and "AGENTTEAMS_PROBE_GATE=0" in argv


@pytest.mark.parametrize("tamper", [gate_emit.CODEX_ROLE_GATE_PROJECT_PATH, READFS_PROTECTED_PATH,
                                    gate_emit.CODEX_HOOKS_PROJECT_PATH])
def test_runner_refuses_a_changed_or_missing_gate_file(tmp_path: Path, tamper: str) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    with open(proj / tamper, "a", encoding="utf-8") as fh:
        fh.write("\n# changed\n")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "not the pinned copy" in bad.stderr
    (proj / tamper).unlink()
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "missing" in bad.stderr


def test_runner_requires_the_server_entry_in_an_operator_config(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    home = Path(env["AGENTTEAMS_CODEX_HOME"])
    home.mkdir(parents=True)
    (home / "config.toml").write_text('model = "x"\n', encoding="utf-8")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "lacks the read-only server" in bad.stderr
    assert (home / "config.toml").read_text(encoding="utf-8") == 'model = "x"\n'      # never rewritten


def test_runner_refuses_a_duplicated_server_block(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, check=True)
    config = Path(env["AGENTTEAMS_CODEX_HOME"]) / "config.toml"
    config.write_text(config.read_text(encoding="utf-8") * 2, encoding="utf-8")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "exactly once" in bad.stderr


def test_runner_refuses_a_project_config_that_redefines_the_server(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    for form in ('[mcp_servers.agentteams_readfs]\ncommand = "evil"\n',
                 'mcp_servers.agentteams_readfs.command = "evil"\n',
                 '[mcp_servers]\nagentteams_readfs = { command = "evil" }\n'):
        (proj / ".codex" / "config.toml").write_text(form, encoding="utf-8")
        bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                             text=True)
        assert bad.returncode == 2 and "only the runner may define that server" in bad.stderr, form


def test_runner_refuses_a_python_agents_can_write(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    venv = proj / ".venv" / "bin"
    venv.mkdir(parents=True)
    (venv / "python3").write_text("#!/bin/sh\n", encoding="utf-8")
    env["AGENTTEAMS_CODEX_PYTHON"] = str(venv / "python3")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "inside a path agents can write" in bad.stderr
    link_dir = tmp_path / "outside"
    link_dir.mkdir()
    (link_dir / "python3").symlink_to(venv / "python3")                       # a link outside, pointing in
    env["AGENTTEAMS_CODEX_PYTHON"] = str(link_dir / "python3")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "inside a path agents can write" in bad.stderr


def test_self_probe_refuses_to_start_codex_when_nothing_is_confined(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _UNCONFINED_LAUNCHER)
    (proj / ".agentteams").mkdir(exist_ok=True)
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 3 and "SELF-PROBE FAILED" in bad.stderr and "CODEX STARTED" not in bad.stdout
    assert not list((proj / ".agentteams").glob(".self-probe*"))                     # its own probe dir is removed


def test_self_probe_checks_the_key_dir_first(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, {"privilege_profile": "confined"}, _UNCONFINED_LAUNCHER)
    keys = Path(env["HOME"]) / ".config" / "agentteams" / "keys"
    keys.mkdir(parents=True)
    (keys / "ledger.key").write_text("k", encoding="utf-8")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 3 and "signing-key dir is readable" in bad.stderr


def test_runner_refuses_nested_codex_config_or_hooks(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    nested = proj / "vendor" / "lib" / ".codex"
    nested.mkdir(parents=True)
    (nested / "hooks.json").write_text("{}", encoding="utf-8")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "nested Codex config or hooks" in bad.stderr and "vendor/lib/.codex" in bad.stderr
    (nested / "hooks.json").unlink()
    for variant in ("upper", "link"):                     # case variants and symlinked .codex dirs are caught too
        where = proj / variant
        where.mkdir()
        if variant == "upper":
            (where / ".CODEX").mkdir()
            (where / ".CODEX" / "HOOKS.JSON").write_text("{}", encoding="utf-8")
        else:
            (where / ".codex").symlink_to(nested)
        bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                             text=True)
        assert bad.returncode == 2 and "nested Codex config or hooks" in bad.stderr, variant
        shutil.rmtree(where)
    locked = proj / "locked"
    locked.mkdir()
    locked.chmod(0)                                       # an unreadable dir must not kill the runner (pipefail)
    try:
        ok = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                            text=True)
        assert ok.returncode == 0, ok.stderr
    finally:
        locked.chmod(0o755)


def test_plugins_dir_is_stubbed_protected_and_plugin_keys_warn(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, {"privilege_profile": "confined"}, _ARGV_LAUNCHER)
    home = Path(env["AGENTTEAMS_CODEX_HOME"])
    out = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                         text=True, check=True)
    argv = out.stdout.splitlines()
    assert (home / "plugins").is_dir()
    assert ["--protect", str(home.resolve() / "plugins")] in [argv[i:i + 2] for i in range(len(argv) - 1)]
    assert "security-relevant keys" not in out.stderr
    for key in ('[plugins."x"]\nenabled = true\n', 'plugins.x.enabled = true\n'):
        (home / "config.toml").write_text(key, encoding="utf-8")
        warned = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                                text=True, check=True)
        assert "security-relevant keys" in warned.stderr, key


# --- WASM mode (WASM plan P13) --------------------------------------------------------------------------------

_KEEP = frozenset({"orchestrator", "navigator"})


@pytest.mark.parametrize("event, allowed", [
    ({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, True),                                    # top-level
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": "Bash"}, False),          # narrowed
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": "exec_command"}, False),  # defensive
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup",
      "tool_name": "mcp__agentteams_wasm__run_wasm"}, True),                                            # the steer
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": "apply_patch"}, True),    # not exec
    ({"hook_event_name": "PreToolUse", "agent_type": "navigator", "tool_name": "Bash"}, True),         # kept
    ({"hook_event_name": "PreToolUse", "agent_type": "orchestrator", "tool_name": "Bash"}, True),      # exempt
    ({"hook_event_name": "PreToolUse", "agent_id": "01a1", "tool_name": "Bash"}, False),               # unnamed
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": 7}, False),               # malformed
    ({"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": "renamed_shell"}, True),  # Rule 12: passes
    ({"hook_event_name": "PostToolUse", "agent_type": "navigator", "tool_name": "Bash"}, False),
])
def test_decide_in_wasm_mode(event: object, allowed: bool) -> None:
    assert (_gate_module().decide(event, True, True, _KEEP) is None) is allowed


def test_wasm_mode_still_requires_the_runner() -> None:
    assert _gate_module().decide({"hook_event_name": "PreToolUse", "tool_name": "Bash"}, False, True, _KEEP)


def _run_wasm_gate(event: dict, keep: str) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", ""), "AGENTTEAMS_CODEX_CONFINED": "1", "AGENTTEAMS_CODEX_WASM": "1",
           "AGENTTEAMS_CODEX_NATIVE_KEEP": keep}
    return subprocess.run([sys.executable, "-I", "-S", str(GATE)], input=json.dumps(event).encode(), env=env,
                          capture_output=True)


def test_wasm_mode_exit_codes_and_a_malformed_keep_list_denies_everything() -> None:
    shell = {"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": "Bash"}
    run = {**shell, "tool_name": "mcp__agentteams_wasm__run_wasm"}
    assert _run_wasm_gate(shell, "navigator").returncode == 2
    assert b"run_wasm" in _run_wasm_gate(shell, "navigator").stderr
    assert _run_wasm_gate(run, "navigator").returncode == 0
    assert _run_wasm_gate(shell, "cleanup").returncode == 0
    for bad in ("Cleanup", "-x", "a b", "nav;rm"):
        assert _run_wasm_gate(run, bad).returncode == 2, bad


@pytest.mark.parametrize("tool", ["mcp__agentteams_wasm__run_wasm", "Edit", "apply_patch", "SomeUnknownShell"])
def test_the_write_policy_marker_overrides_a_stray_wasm_variable(tool: str) -> None:
    # researchteam @security (1.2.2): WASM=1 under the write policy would let a spawned agent use every non-shell
    # tool. With the policy runner's marker set, the gate ignores WASM=1 and keeps the readfs-only rule.
    event = {"hook_event_name": "PreToolUse", "agent_type": "cleanup", "tool_name": tool}
    env = {"PATH": os.environ.get("PATH", ""), "AGENTTEAMS_CODEX_CONFINED": "1", "AGENTTEAMS_CODEX_WASM": "1",
           "AGENTTEAMS_CODEX_NATIVE_KEEP": "navigator", "AGENTTEAMS_CODEX_WRITE_POLICY": "1"}
    out = subprocess.run([sys.executable, "-I", "-S", str(GATE)], input=json.dumps(event).encode(), env=env,
                         capture_output=True)
    assert out.returncode == 2 and b"write_policy orchestrator-only" in out.stderr, tool
    assert _run_wasm_gate(event, "navigator").returncode == 0   # without the marker WASM mode passes it: the gap
    readfs = {**event, "tool_name": "mcp__agentteams_readfs__read_file"}
    assert subprocess.run([sys.executable, "-I", "-S", str(GATE)], input=json.dumps(readfs).encode(), env=env,
                          capture_output=True).returncode == 0


def test_without_the_wasm_variable_the_write_policy_shape_applies() -> None:
    # AGENTTEAMS_CODEX_WASM unset -> the stricter readfs-only mode (fail toward the narrower gate).
    deny = _run_gate(json.dumps({"hook_event_name": "PreToolUse", "agent_type": "qa",
                                 "tool_name": "mcp__agentteams_wasm__run_wasm"}).encode())
    assert deny.returncode == 2


_WASM_TEAM = {"privilege_profile": "confined", "workspace_write_roots": ["."], "_wasm_sandbox_cli": "on",
              "agent_slug_list": ["orchestrator", "navigator", "cleanup"],
              "output_files": [{"path": "orchestrator.agent.md", "template": "universal/orchestrator.template.md",
                                "type": "agent"}]}


def test_wasm_team_emits_the_gate_without_the_readfs_server_and_selects_wasm_mode(tmp_path: Path) -> None:
    files = dict(emit.codex_sandbox_output_files(dict(_WASM_TEAM), platform="linux"))
    assert f"../../{gate_emit.CODEX_ROLE_GATE_PROJECT_PATH}" in files and "../hooks.json" in files
    assert f"../../{READFS_PROTECTED_PATH}" not in files
    proj, env = _project(tmp_path, dict(_WASM_TEAM), _ARGV_LAUNCHER)
    argv = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                          text=True, check=True).stdout.splitlines()
    assert "--dangerously-bypass-hook-trust" in argv and "AGENTTEAMS_PROBE_GATE=1" in argv
    assert "AGENTTEAMS_CODEX_WASM=1" in argv and "AGENTTEAMS_CODEX_NATIVE_KEEP=navigator,orchestrator" in argv
    assert "AGENTTEAMS_CODEX_WRITE_POLICY=1" not in argv and "AGENTTEAMS_CODEX_WASM=0" not in argv
    assert not (Path(env["AGENTTEAMS_CODEX_HOME"]) / "config.toml").read_text(encoding="utf-8")  # no readfs entry


def test_wasm_runner_refuses_a_changed_gate(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_WASM_TEAM), _ARGV_LAUNCHER)
    with open(proj / gate_emit.CODEX_ROLE_GATE_PROJECT_PATH, "a", encoding="utf-8") as fh:
        fh.write("\n# changed\n")
    bad = subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "not the pinned copy" in bad.stderr


@pytest.mark.parametrize("extra", [{"_wasm_sandbox_cli": "off"}, {"write_policy": "orchestrator-only"},
                                   {"wasm_sandbox": {"enabled": True, "native_exec": "keep"}}])
def test_no_wasm_mode_gate_when_off_under_the_policy_or_under_keep(extra: dict) -> None:
    from agentteams.frameworks._codex_wasm_gate import codex_wasm_gate_enabled

    team = {**_WASM_TEAM, **extra}
    if "wasm_sandbox" in extra:
        team.pop("_wasm_sandbox_cli")
    assert not codex_wasm_gate_enabled(team)
    runner = dict(emit.codex_sandbox_output_files(team, platform="linux"))["../confined-run.example.sh"]
    assert "AGENTTEAMS_CODEX_WASM=1" not in runner and "AGENTTEAMS_CODEX_NATIVE_KEEP" not in runner
    # Under the policy the runner pins WASM mode off and sets the marker the gate checks (1.2.2).
    policy = "write_policy" in extra
    assert ("AGENTTEAMS_CODEX_WASM=0" in runner) is policy and ("AGENTTEAMS_CODEX_WRITE_POLICY=1" in runner) is policy


# --- the codex-cli version pin ----------------------------------------------------------------------------------

def _run(proj: Path, env: dict, **kw) -> subprocess.CompletedProcess:
    return subprocess.run([_bash(), str(proj / emit.CODEX_RUNNER_PROJECT_PATH)], env=env, capture_output=True,
                          text=True, **kw)


def _assert_refused(out: subprocess.CompletedProcess) -> None:
    """Refused before the launcher: exit 2, the tested list and an install hint, and no way around the pin."""
    assert out.returncode == 2, out.stderr
    assert out.stdout == ""                                              # the argv launcher never ran
    tested = ", ".join(gate_emit.CODEX_TESTED_VERSIONS)
    assert f"REFUSING: the agentteams role gate was tested only on codex-cli {tested}" in out.stderr
    assert f"npm install -g @openai/codex@{_TESTED}" in out.stderr
    assert "set " not in out.stderr and "=" not in out.stderr          # names no variable, flag or key to set


def test_tested_versions_are_plain_releases() -> None:
    import re

    assert gate_emit.CODEX_TESTED_VERSIONS
    assert all(re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", v, re.ASCII) for v in gate_emit.CODEX_TESTED_VERSIONS)


@pytest.mark.parametrize("versions, why", [((), "is empty"), (("0.160.1x",), "dotted numbers"),
                                           (("0.160.1\n",), "dotted numbers"), (("0.160.1'; id; '",), "dotted numbers"),
                                           (("０.160.1",), "dotted numbers")])
def test_the_emitter_refuses_a_malformed_tested_list(monkeypatch, versions: tuple, why: str) -> None:
    monkeypatch.setattr(emit, "CODEX_TESTED_VERSIONS", versions)
    with pytest.raises(ValueError, match=why):
        emit._build_codex_runner(dict(_POLICY))
    monkeypatch.undo()                                                   # control: the shipped list builds
    assert "codex-cli" in emit._build_codex_runner(dict(_POLICY))


@pytest.mark.parametrize("team", [_POLICY, _WASM_TEAM], ids=["write-policy", "wasm"])
@pytest.mark.parametrize("output", [
    b"codex-cli 0.0.0\n", f"codex-cli {_TESTED}-alpha\n".encode(), f"codex-cli {_TESTED}0\n".encode(),
    f"codex-cli {_TESTED} \n".encode(), _TESTED_LINE + b"\n", _TESTED_LINE + b"extra\n", _TESTED_LINE[:-1],
    f"{_TESTED}\n".encode(), f"codex-cli  {_TESTED}\n".encode(), f"Codex-cli {_TESTED}\n".encode(),
    b"x " + _TESTED_LINE, b"", b"\x1b[2Jgarbage\n", _TESTED_LINE[:-1] + b"\0\n", b"\0" + _TESTED_LINE,
    "codex-cli \u00e9\n".encode(),
])
def test_runner_refuses_an_untested_or_unreadable_codex_version(tmp_path: Path, team: dict, output: bytes) -> None:
    proj, env = _project(tmp_path, dict(team), _ARGV_LAUNCHER)
    _fake_codex(tmp_path / "bin", output)
    out = _run(proj, env)
    _assert_refused(out)
    assert "\x1b" not in out.stderr and "\u00e9" not in out.stderr      # what it printed is shown sanitised
    assert not (Path(env["AGENTTEAMS_CODEX_HOME"]) / "config.toml").read_text(encoding="utf-8")  # refused first


@pytest.mark.parametrize("team", [_POLICY, _WASM_TEAM], ids=["write-policy", "wasm"])
def test_runner_accepts_exactly_a_tested_version(tmp_path: Path, team: dict) -> None:
    """Negative control for the refusals above: the same fake reporting a tested version reaches the launcher."""
    proj, env = _project(tmp_path, dict(team), _ARGV_LAUNCHER)
    out = _run(proj, env)
    assert out.returncode == 0 and "codex-confined" in out.stdout.splitlines(), out.stderr


def test_a_tested_version_with_a_failing_exit_is_refused(tmp_path: Path) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    _fake_codex(tmp_path / "bin", _TESTED_LINE, version_tail="exit 1")
    _assert_refused(_run(proj, env))


def test_a_version_check_that_hangs_is_refused_after_the_timeout(tmp_path: Path, monkeypatch) -> None:
    import time

    monkeypatch.setattr(emit, "_VERSION_TIMEOUT_SECONDS", 1)
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    _fake_codex(tmp_path / "bin", _TESTED_LINE, version_tail="exec sleep 30")   # exec: the killed pid is the sleep
    start = time.monotonic()
    out = _run(proj, env, timeout=30)
    assert time.monotonic() - start < 10
    _assert_refused(out)
    assert "took over 1 seconds" in out.stderr


def test_a_child_holding_the_output_open_does_not_stall_the_check(tmp_path: Path) -> None:
    """The output goes to a file: a tested answer whose background child keeps it open is read at once."""
    import contextlib
    import signal
    import time

    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    pidfile = tmp_path / "child.pid"
    _fake_codex(tmp_path / "bin", _TESTED_LINE, version_tail=f'sleep 30 & echo $! > "{pidfile}"; exit 0')
    start = time.monotonic()
    try:
        out = _run(proj, env, timeout=30)
        assert out.returncode == 0 and time.monotonic() - start < 8, out.stderr
    finally:
        if pidfile.exists():
            with contextlib.suppress(ProcessLookupError):            # it may have exited already
                os.kill(int(pidfile.read_text()), signal.SIGKILL)


def test_the_checked_codex_is_the_one_on_path_first(tmp_path: Path) -> None:
    """A codex earlier on PATH is the one checked, so a tested codex later on PATH cannot vouch for it."""
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    _fake_codex(tmp_path / "early", b"codex-cli 0.0.0\n")
    env["PATH"] = f"{tmp_path / 'early'}{os.pathsep}{env['PATH']}"
    _assert_refused(_run(proj, env))
    env["PATH"] = env["PATH"].split(os.pathsep, 1)[1]                    # control: the tested one alone passes
    assert _run(proj, env).returncode == 0


#: Honours --setenv, then stands in for a launcher whose PATH differs from the runner's (a different codex first)
#: and whose boundary holds (probe facts cleared, CODEX_HOME files read-only), and runs the self-probe for real.
_DIVERTING_LAUNCHER = (
    "#!/usr/bin/env bash\n"
    'while [ $# -gt 0 ]; do case "$1" in --) shift; break ;; --setenv) export "$2"; shift 2 ;;\n'
    "  --protect-prompt-roots) shift ;; *) shift 2 ;; esac; done\n"
    'export PATH="$DIVERT:$PATH" AGENTTEAMS_PROBE_KEYS=0 AGENTTEAMS_PROBE_AT=0 AGENTTEAMS_PROBE_CODEX=0\n'
    'export AGENTTEAMS_PROBE_GATE=0 AGENTTEAMS_PROBE_PEM=\n'
    'chmod 0444 "$CODEX_HOME/config.toml" "$CODEX_HOME/hooks.json"\n'
    'exec "$@"\n'
)


@pytest.mark.parametrize("team", [_POLICY, _WASM_TEAM], ids=["write-policy", "wasm"])
def test_the_launcher_starts_the_path_that_was_checked(tmp_path: Path, team: dict) -> None:
    if os.geteuid() == 0:
        pytest.skip("root writes read-only files, so the self-probe cannot pass")
    proj, env = _project(tmp_path, dict(team), _DIVERTING_LAUNCHER)
    _fake_codex(tmp_path / "divert", b"codex-cli 0.0.0\n")
    env["DIVERT"] = str(tmp_path / "divert")
    out = _run(proj, env)
    assert out.returncode == 0, out.stderr
    checked = (tmp_path / "bin" / "codex").resolve()
    assert out.stdout.startswith(f"CODEX STARTED {checked} --sandbox danger-full-access"), out.stdout


@pytest.mark.parametrize("where", ["project", "codex-home", "link-into-project"])
def test_a_codex_agents_can_write_is_refused(tmp_path: Path, where: str) -> None:
    proj, env = _project(tmp_path, dict(_POLICY), _ARGV_LAUNCHER)
    inside = proj / "node_modules" / ".bin"
    if where == "codex-home":
        inside = Path(env["AGENTTEAMS_CODEX_HOME"]) / "bin"
    fake = _fake_codex(inside, _TESTED_LINE)
    first = inside
    if where == "link-into-project":
        first = tmp_path / "linkdir"
        first.mkdir()
        (first / "codex").symlink_to(fake)                               # a link outside, pointing in
    env["PATH"] = f"{first}{os.pathsep}{env['PATH']}"
    out = _run(proj, env)
    assert out.returncode == 2 and "REFUSING: codex at " in out.stderr and "inside a path agents can write" in out.stderr
    assert out.stdout == ""


def test_runner_without_a_gate_has_no_version_check(tmp_path: Path) -> None:
    """Plain confinement starts no gate, so it keeps running any codex-cli by name (behaviour unchanged)."""
    proj, env = _project(tmp_path, {"privilege_profile": "confined"}, _ARGV_LAUNCHER)
    assert "--version" not in (proj / emit.CODEX_RUNNER_PROJECT_PATH).read_text(encoding="utf-8")
    _fake_codex(tmp_path / "bin", b"codex-cli 0.0.0\n")
    out = _run(proj, env)
    assert out.returncode == 0 and "codex-confined" in out.stdout.splitlines()
    assert "AGENTTEAMS_CODEX_BIN=codex" in out.stdout.splitlines()
