"""``agentteams --knowledge-session "<command>"``: a knowledge check on each side of an agent session (F3 v2, item 3).

Security conditions under test: no shell (``shlex.split``), an empty command refused, refused inside an agent
session or without a terminal, the interrupt left to the command with the closing refresh still run, 127 for a
command that cannot start, and the command's own exit code returned.
"""

from __future__ import annotations

import io
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams import knowledge_refresh as kn
from agentteams import knowledge_session as ks
from agentteams.cli.app import _build_parser
from agentteams.cli.knowledge_switch import validate_knowledge_args
from agentteams.update_lock import INVOKER_ENV_MARKERS


@pytest.fixture()
def calls(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, bool]]:
    """Record every refresh (event, apply) instead of scanning."""
    seen: list[tuple[str, bool]] = []

    def fake(root: Path, event: str = "manual", *, apply: bool = False) -> kn.KnowledgeReport:
        seen.append((event, apply))
        report = kn.KnowledgeReport(event=event)
        report.findings.append(kn.Finding("BROKEN_REF", ".github/agents/a.agent.md", 3, "project", "", True, "k"))
        return report

    monkeypatch.setattr(kn, "refresh", fake)
    return seen


def _run(command: str, root: Path, **kw: object) -> tuple[int, str]:
    err = io.StringIO()
    kw.setdefault("env", {})
    kw.setdefault("is_terminal", lambda: True)
    code = ks.run_session(command, root, err=err, **kw)  # type: ignore[arg-type]
    return code, err.getvalue()


class _Proc:
    def __init__(self, codes: list[object]) -> None:
        self._codes = codes

    def wait(self) -> int:
        nxt = self._codes.pop(0)
        if isinstance(nxt, BaseException):
            raise nxt
        return int(nxt)  # type: ignore[arg-type]

    def poll(self) -> None:
        return None


def test_runs_the_command_without_a_shell_and_returns_its_code(tmp_path: Path, calls: list) -> None:
    seen: list[tuple[list[str], dict]] = []

    def popen(argv: list[str], **kw: object) -> _Proc:
        seen.append((argv, kw))
        return _Proc([5])

    code, err = _run("goose session --name 'a b'; rm -rf x", tmp_path, popen=popen)
    assert code == 5
    assert seen == [(["goose", "session", "--name", "a b;", "rm", "-rf", "x"], {"shell": False})]
    assert calls == [("manual", False), ("session-end", True)]
    assert err.count("BROKEN_REF .github/agents/a.agent.md:3") == 2


def test_real_child_exit_code_and_inherited_stdio(tmp_path: Path, calls: list) -> None:
    code, _ = _run(f"{shlex.quote(sys.executable)} -c 'import sys; sys.exit(7)'", tmp_path)
    assert code == 7 and calls[-1] == ("session-end", True)


def test_signal_death_maps_to_128_plus_signal(tmp_path: Path, calls: list) -> None:
    code, _ = _run("x", tmp_path, popen=lambda argv, **kw: _Proc([-15]))
    assert code == 143


def test_interrupt_waits_for_the_command_then_refreshes(tmp_path: Path, calls: list) -> None:
    code, _ = _run("x", tmp_path, popen=lambda argv, **kw: _Proc([KeyboardInterrupt(), KeyboardInterrupt(), 130]))
    assert code == 130
    assert calls == [("manual", False), ("session-end", True)]


def test_command_that_cannot_start_returns_127_and_still_refreshes(tmp_path: Path, calls: list) -> None:
    code, err = _run("agentteams-no-such-program-xyz --flag", tmp_path)
    assert code == ks.EXIT_NOT_STARTED
    assert "cannot start 'agentteams-no-such-program-xyz' (FileNotFoundError)" in err
    assert calls == [("manual", False), ("session-end", True)]


@pytest.mark.parametrize("command", ["", "   ", "'unbalanced"])
def test_empty_or_unsplittable_command_refused(tmp_path: Path, calls: list, command: str) -> None:
    code, err = _run(command, tmp_path, popen=pytest.fail)
    assert code == ks.EXIT_REFUSED and calls == [] and len(err.splitlines()) == 1


@pytest.mark.parametrize("var", [var for var, _ in INVOKER_ENV_MARKERS])
def test_refused_inside_an_agent_session(tmp_path: Path, calls: list, var: str) -> None:
    code, err = _run("goose session", tmp_path, env={var: "1"}, popen=pytest.fail)
    assert code == ks.EXIT_REFUSED and calls == []
    assert len(err.splitlines()) == 1 and "--knowledge-refresh" in err


def test_refused_without_a_terminal(tmp_path: Path, calls: list) -> None:
    code, err = _run("goose session", tmp_path, is_terminal=lambda: False, popen=pytest.fail)
    assert code == ks.EXIT_REFUSED and calls == []
    assert len(err.splitlines()) == 1 and "--knowledge-refresh" in err


def test_default_terminal_check_refuses_a_pipe(tmp_path: Path, calls: list, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    err = io.StringIO()
    assert ks.run_session("goose session", tmp_path, env={}, err=err, popen=pytest.fail) == ks.EXIT_REFUSED
    assert calls == []


def test_project_not_a_directory(tmp_path: Path, calls: list) -> None:
    code, _ = _run("x", tmp_path / "missing", popen=pytest.fail)
    assert code == ks.EXIT_NOT_A_DIRECTORY and calls == []


def test_refresh_failure_does_not_stop_the_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(root: Path, event: str = "manual", *, apply: bool = False) -> kn.KnowledgeReport:
        raise subprocess.SubprocessError("x")

    monkeypatch.setattr(kn, "refresh", boom)
    code, err = _run("x", tmp_path, popen=lambda argv, **kw: _Proc([0]))
    assert code == 0 and err.count("knowledge refresh skipped (SubprocessError)") == 2


# --- the CLI ------------------------------------------------------------------------------------------------------

def _parse(*argv: str):
    parser = _build_parser()
    args = parser.parse_args(list(argv))
    validate_knowledge_args(parser, args)
    return args


def test_flag_parses() -> None:
    assert _parse("--knowledge-session", "goose session").knowledge_session == "goose session"
    assert _parse("--knowledge-refresh").knowledge_session is None


@pytest.mark.parametrize("extra", [
    ["--knowledge-refresh"], ["--knowledge-apply"], ["--knowledge-event", "session-end"], ["--self"],
    ["--update"], ["--description", "x.json"], ["--json"], ["--serve-mcp", "recall"],
])
def test_flag_combinations_refused(extra: list[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        _parse("--knowledge-session", "goose session", *extra)
    assert exc.value.code == 2


def test_empty_flag_value_refused() -> None:
    with pytest.raises(SystemExit):
        _parse("--knowledge-session", " ")


def test_main_dispatches_to_the_session(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[tuple[str, Path]] = []
    monkeypatch.setattr(ks, "run_session", lambda command, root: seen.append((command, root)) or 9)
    from agentteams.cli.app import main

    assert main(["--knowledge-session", "codex", "--project", str(tmp_path)]) == 9
    assert seen == [("codex", tmp_path)]


def test_a_command_that_is_not_a_string_is_a_type_error(tmp_path) -> None:
    import pytest as _pytest

    from agentteams import knowledge_session

    with _pytest.raises(TypeError):
        knowledge_session.run_session(None, tmp_path, env={}, is_terminal=lambda: True)  # type: ignore[arg-type]
