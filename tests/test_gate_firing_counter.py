"""The optional gate firing counter: the hook, its emission, and the ledger that reads it."""

from __future__ import annotations

import ast
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams import gate_catch_ledger as ledger
from agentteams.frameworks._gate_firing_hook_emit import (
    COUNTER_REL,
    DIGEST_PLACEHOLDER,
    EXAMPLE_REL,
    gate_firing_hook_files,
)
from agentteams.frameworks.claude import ClaudeAdapter

_REPO = Path(__file__).resolve().parents[1]
_HOOKS = _REPO / "agentteams" / "templates" / "universal" / "hooks"
_COUNTER = _HOOKS / "gate-firing-counter.py"


@pytest.fixture()
def hook(monkeypatch, tmp_path):
    for name in ("AGENTTEAMS_GATE_FIRINGS_LOG", "AGENTTEAMS_GATE_FIRINGS_DISABLE", "CLAUDE_PROJECT_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "config"))
    spec = importlib.util.spec_from_file_location("gate_firing_counter", _COUNTER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _call(agent: object = "Conflict Auditor — My Project", **extra) -> dict:
    return {"tool_name": "Agent", "tool_input": {"subagent_type": agent, "prompt": "SECRET PROMPT"},
            "session_id": "session-one", **extra}


# ── the hook ──────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("name, slug", [
    ("Conflict Auditor — My Project", "conflict-auditor"),
    ("DevOps Bloat - Some Team", "devops-bloat"),
    ("security", "security"),
    ("  Code_Hygiene  ", "code-hygiene"),
    ("", "unspecified"),
    (None, "unspecified"),
    ("a,b\nc", "a-b-c"),
    ("x" * 200, "x" * 64),
])
def test_agent_names_become_slugs(hook, name, slug) -> None:
    assert hook.agent_slug(name) == slug


def test_one_row_per_agent_call_and_nothing_but_time_slug_and_session_hash(hook, tmp_path) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    when = datetime.datetime(2026, 11, 28, 14, 3, 7, tzinfo=datetime.timezone.utc)
    assert hook.record(_call(cwd=str(root)), now=when) is True
    assert hook.record(_call("Security — My Project", cwd=str(root)), now=when) is True
    path = hook.firings_log(root.resolve())
    text = path.read_text(encoding="utf-8")
    tag = hashlib.sha256(b"session-one").hexdigest()[:8]
    assert text.splitlines() == ["timestamp,agent,session", f"2026-11-28T14:03:07Z,conflict-auditor,{tag}",
                                 f"2026-11-28T14:03:07Z,security,{tag}"]
    assert "SECRET" not in text and "session-one" not in text and "My Project" not in text
    assert tmp_path / "config" in path.parents and root not in path.parents
    assert path.stat().st_mode & 0o077 == 0


def test_other_tools_bad_input_and_the_off_switch_record_nothing(hook, tmp_path, monkeypatch) -> None:
    log = tmp_path / "f.csv"
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(log))
    assert hook.record({"tool_name": "Bash", "tool_input": {"command": "ls"}}) is False
    assert hook.record(["not", "a", "dict"]) is False
    assert hook.record({"tool_name": "Agent", "tool_input": "oops"}) is True  # still a call: agent unspecified
    assert log.read_text(encoding="utf-8").splitlines()[1].split(",")[1] == "unspecified"
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_DISABLE", "1")
    before = log.read_text(encoding="utf-8")
    assert hook.record(_call()) is False and log.read_text(encoding="utf-8") == before


def test_a_full_or_unwritable_file_is_left_alone(hook, tmp_path, monkeypatch) -> None:
    log = tmp_path / "f.csv"
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(log))
    monkeypatch.setattr(hook, "MAX_BYTES", 10)
    log.write_text("timestamp,agent,session\n", encoding="utf-8")
    assert hook.record(_call()) is False
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(tmp_path / "f.csv" / "under-a-file.csv"))
    assert hook.record(_call()) is False


def test_a_symbolic_link_or_a_fifo_at_the_path_is_never_written_to(hook, tmp_path, monkeypatch) -> None:
    victim = tmp_path / "victim.txt"
    victim.write_text("untouched\n", encoding="utf-8")
    link = tmp_path / "link.csv"
    link.symlink_to(victim)
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(link))
    assert hook.record(_call()) is False and victim.read_text(encoding="utf-8") == "untouched\n"
    fifo = tmp_path / "fifo.csv"
    os.mkfifo(fifo)
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(fifo))
    assert hook.record(_call()) is False  # returns at once: no reader, and it must not wait for one


def test_the_log_folder_is_private(hook, tmp_path) -> None:
    root = tmp_path / "proj"
    root.mkdir()
    assert hook.record(_call(cwd=str(root))) is True
    assert hook.firings_log(root.resolve()).parent.stat().st_mode & 0o077 == 0


def test_wired_command_runs_the_bytes_it_hashed() -> None:
    """@security 2026-11-28: hashing one read and running another would let a swapped file through."""
    command = _emitted_command()
    assert "runpy" not in command and command.count("open(p,'rb')") == 1
    assert "exec(compile(b,p,'exec')" in command and "sha256(b)" in command


def test_the_script_never_blocks_and_prints_nothing(tmp_path) -> None:
    env = {"PATH": "/usr/bin:/bin", "AGENTTEAMS_GATE_FIRINGS_LOG": str(tmp_path / "f.csv")}
    lone_surrogate = json.dumps(_call(session_id="\ud800"))  # ASCII-escaped: decodes to an unencodable string
    for stdin in (json.dumps(_call()), "not json", "", "[1, 2]", "[" * 200000, lone_surrogate):
        done = subprocess.run([sys.executable, "-I", str(_COUNTER)], input=stdin, env=env,
                              capture_output=True, text=True, timeout=20)
        assert (done.returncode, done.stdout, done.stderr) == (0, "", "")
    assert len((tmp_path / "f.csv").read_text(encoding="utf-8").splitlines()) == 3


def test_the_script_is_stdlib_only_and_starts_nothing() -> None:
    tree = ast.parse(_COUNTER.read_text(encoding="utf-8"))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported.add((node.module or "").split(".")[0])
    assert imported == {"__future__", "datetime", "hashlib", "json", "os", "re", "stat", "sys", "pathlib"}


# ── emission ──────────────────────────────────────────────────────────────────────────────────


def test_emitted_only_for_a_team_with_the_devops_bloat_agent() -> None:
    assert gate_firing_hook_files({"agent_slug_list": ["orchestrator", "work-summarizer"]}) == []
    files = dict(gate_firing_hook_files({"agent_slug_list": ["orchestrator", "devops-bloat"]}))
    assert set(files) == {COUNTER_REL, EXAMPLE_REL}
    assert files[COUNTER_REL] == _COUNTER.read_text(encoding="utf-8")


def test_claude_adapter_ships_both_files_and_leaves_the_gate_example_alone() -> None:
    base = {"framework": "claude", "privilege_profile": "cooperative"}
    without = dict(ClaudeAdapter().extra_output_files(dict(base, agent_slug_list=["orchestrator"])))
    with_ = dict(ClaudeAdapter().extra_output_files(dict(base, agent_slug_list=["orchestrator", "devops-bloat"])))
    assert COUNTER_REL not in without and EXAMPLE_REL not in without
    assert COUNTER_REL in with_ and EXAMPLE_REL in with_
    # Wiring the gate must never switch the counter on.
    assert with_["../settings.hooks.example.json"] == without["../settings.hooks.example.json"]
    assert "gate-firing-counter" not in with_["../settings.hooks.example.json"]


def _emitted_command() -> str:
    files = dict(gate_firing_hook_files({"agent_slug_list": ["devops-bloat"]}))
    example = json.loads(files[EXAMPLE_REL])
    assert list(example["hooks"]) == ["PreToolUse"]
    (entry,) = example["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Agent|Task"
    return entry["hooks"][0]["command"]


def test_example_command_carries_the_digest_of_the_emitted_script() -> None:
    template = (_HOOKS / "settings.gatefirings.example.json").read_text(encoding="utf-8")
    assert template.count(DIGEST_PLACEHOLDER) == 1
    command = _emitted_command()
    assert DIGEST_PLACEHOLDER not in command
    assert command.endswith(" " + hashlib.sha256(_COUNTER.read_bytes()).hexdigest())
    assert '"${CLAUDE_PROJECT_DIR}/.claude/hooks/gate-firing-counter.py"' in command and " -I -c " in command


def _wire(root: Path, body: str) -> list[str]:
    hooks = root / ".claude" / "hooks"
    hooks.mkdir(parents=True)
    (hooks / "gate-firing-counter.py").write_text(body, encoding="utf-8")
    argv = shlex.split(_emitted_command().replace("${CLAUDE_PROJECT_DIR}", str(root)))
    return [sys.executable, "-B", *argv[1:]]


def test_wired_command_runs_the_intact_script_and_skips_an_edited_one(tmp_path) -> None:
    env = {"PATH": "/usr/bin:/bin", "AGENTTEAMS_GATE_FIRINGS_LOG": str(tmp_path / "f.csv")}
    good = subprocess.run(_wire(tmp_path / "a", _COUNTER.read_text(encoding="utf-8")), input=json.dumps(_call()),
                          env=env, capture_output=True, text=True, timeout=20)
    assert (good.returncode, good.stdout, good.stderr) == (0, "", "")
    assert len((tmp_path / "f.csv").read_text(encoding="utf-8").splitlines()) == 2
    marker = tmp_path / "ran"
    tampered = f"open({str(marker)!r}, 'w').close()\n" + _COUNTER.read_text(encoding="utf-8")
    bad = subprocess.run(_wire(tmp_path / "b", tampered), input=json.dumps(_call()), env=env,
                         capture_output=True, text=True, timeout=20)
    # Exit 1 is a visible, non-blocking hook error; exit 2 would block the agent call.
    assert bad.returncode == 1 and "does not match the digest" in bad.stderr
    assert not marker.exists()
    assert len((tmp_path / "f.csv").read_text(encoding="utf-8").splitlines()) == 2


def test_the_script_and_its_emitter_are_integrity_pinned() -> None:
    from agentteams import integrity

    manifest = json.loads((_REPO / "references" / "enforcement-integrity.json").read_text(encoding="utf-8"))
    for rel in ("agentteams/templates/universal/hooks/gate-firing-counter.py",
                "agentteams/frameworks/_gate_firing_hook_emit.py"):
        assert rel in integrity.ENFORCEMENT_MODULES, rel
        assert rel in manifest["modules"] and re.fullmatch(r"[0-9a-f]{64}", str(manifest["modules"][rel])), rel


# ── the ledger ────────────────────────────────────────────────────────────────────────────────


_REAL_CONFIG_DIR = ledger._claude_config_dir  # captured at import, before conftest replaces it per test


def test_hook_and_ledger_agree_on_where_the_file_is(hook, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ledger, "_claude_config_dir", _REAL_CONFIG_DIR)
    root = tmp_path / "proj"
    root.mkdir()
    assert ledger.default_firings_log(root) == hook.firings_log(root.resolve())
    monkeypatch.setenv("AGENTTEAMS_GATE_FIRINGS_LOG", str(tmp_path / "elsewhere.csv"))
    assert ledger.default_firings_log(root) == hook.firings_log(root.resolve()) == tmp_path / "elsewhere.csv"


def test_the_ledger_finds_what_the_hook_wrote_through_a_symlinked_root_and_the_default_folder(
        hook, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(ledger, "_claude_config_dir", _REAL_CONFIG_DIR)
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    root = tmp_path / "proj"
    root.mkdir()
    link = tmp_path / "link"
    link.symlink_to(root)
    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(link))
    assert hook.record(_call(cwd="/somewhere/else")) is True
    found = ledger.default_firings_log(root)
    assert found.exists() and tmp_path / "home" / ".claude" in found.parents
    assert ledger.build_ledger(link)["firings"]["gate_calls"]["conflict-auditor"] == 1


def test_an_unreadable_firing_log_gives_no_counts(tmp_path) -> None:
    folder = tmp_path / "firings.csv"
    folder.mkdir()
    built = ledger.build_ledger(tmp_path, firings_log=folder)
    assert built["firings"] is None and built["coverage"]["firings_log"] == "unreadable"
    assert built["coverage"]["gates_without_denominator"]


def _rows(*triples: tuple[str, str, str]) -> list[dict[str, str]]:
    return [{"timestamp": t, "agent": a, "session": s} for t, a, s in triples]


def test_firing_ledger_counts_gates_and_never_echoes_other_names() -> None:
    result = ledger.firing_ledger(_rows(
        ("2026-11-28T01:00:00Z", "conflict-auditor", "aa"),
        ("2026-11-28T02:00:00Z", "conflict-auditor", "aa"),
        ("2026-11-30T02:00:00Z", "security", "bb"),
        ("2026-11-29T02:00:00Z", "my-private-agent", "bb"),
        ("garbage", "security", "cc"),
    ))
    assert (result["first_day"], result["last_day"]) == ("2026-11-28", "2026-11-30")
    assert (result["calls"], result["sessions"], result["other_agent_calls"], result["malformed_rows"]) == (4, 2, 1, 1)
    assert result["gate_calls"]["conflict-auditor"] == 2 and result["gate_sessions"]["conflict-auditor"] == 1
    assert result["gate_calls"]["adversarial"] == 0  # a gate never called in the period is a real zero
    assert set(result["gate_calls"]) == set(ledger.GATE_AGENTS)
    assert "my-private-agent" not in json.dumps(result)
    assert ledger.firing_ledger(_rows(("garbage", "security", ""))) is None


def test_ledger_without_a_firing_log_says_so(tmp_path) -> None:
    built = ledger.build_ledger(tmp_path)
    assert built["firings"] is None and built["coverage"]["firings_log"] == "absent"
    assert "conflict-auditor" in built["coverage"]["gates_without_denominator"]
    assert built["coverage"]["gates_with_call_count"] == []
    assert "No firing log: no call counts." in ledger.render_markdown(built)


def test_ledger_with_a_firing_log_gives_every_gate_a_count_for_the_period_only(tmp_path) -> None:
    team = tmp_path / ".claude" / "agents"
    (team / "references").mkdir(parents=True)
    (team / "references" / "conflict-log.csv").write_text(
        "date,category,code,severity,file,description,status,resolution\n"
        "2026-11-01,X,C-1,low,a,before the period,open,\n"
        "2026-11-28,X,C-2,low,a,inside the period,open,\n"
        "2026-11-28,CONFLICT_AUDIT,OK,info,a,clean audit,closed,\n", encoding="utf-8")
    log = tmp_path / "firings.csv"
    log.write_text("timestamp,agent,session\n2026-11-28T01:00:00Z,conflict-auditor,aa\n", encoding="utf-8")
    built = ledger.build_ledger(tmp_path, team, firings_log=log)
    assert built["coverage"]["firings_log"] == "found"
    # A call count is not a catch denominator: the two lists are separate (conflict audit, 2026-11-28).
    assert built["coverage"]["gates_with_call_count"] == list(ledger.GATE_AGENTS)
    assert built["coverage"]["gates_with_denominator"] == []
    assert "adversarial" in built["coverage"]["gates_without_denominator"]
    assert built["firings"]["conflict_findings_in_period"] == 1
    text = ledger.render_markdown(built)
    assert "| @conflict-auditor | 1 | 1 |" in text and "Period: 2026-11-28 to 2026-11-28." in text
    assert "Gates with a call count (calls, not catches): adversarial," in text and "this is not a rate" in text


def test_an_empty_firing_log_is_not_a_denominator(tmp_path) -> None:
    log = tmp_path / "firings.csv"
    log.write_text("timestamp,agent,session\n", encoding="utf-8")
    built = ledger.build_ledger(tmp_path, firings_log=log)
    assert built["firings"] is None and built["coverage"]["firings_log"] == "empty"
    assert built["coverage"]["gates_without_denominator"]


def test_cli_reads_the_given_firing_log(tmp_path, capsys) -> None:
    log = tmp_path / "firings.csv"
    log.write_text("timestamp,agent,session\n2026-11-28T01:00:00Z,security,aa\n", encoding="utf-8")
    assert ledger.main(["--root", str(tmp_path), "--firings-log", str(log), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["firings"]["gate_calls"]["security"] == 1
