"""collab-watch's responder (design revision 6): all_branches, the committer-gated trigger, the queue, the agent run,
the units and the config block. Offline: the agent is a double or a local script."""

from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path

import pytest

from agentteams.collab_watch import poll as cwp
from agentteams.collab_watch import respond as rs
from agentteams.collab_watch import units
from agentteams.collab_watch.config import ConfigError
from agentteams.collab_watch.state import State, check_state_dir
from tests._collab_watch_fakes import COAUTHOR, OPERATOR, T0, UP, FakeBackend, config, ok, sha, write_exe

LATER = T0 + dt.timedelta(minutes=10)
MARKER = "UNTRUSTED-MARKER-51c2"


def _sd(tmp_path: Path) -> Path:
    return check_state_dir(tmp_path / "state")


def _git_ws(ws: Path) -> Path:
    import subprocess

    if not (ws / ".git").exists():
        ws.mkdir(exist_ok=True)
        subprocess.run(["git", "init", "-q", str(ws)], check=True, env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})
        (ws / ".gitignore").write_text(".agentteams/collab-watch/\n")
    return ws


def _cfg(tmp_path: Path, repo: dict | None = None, **respond) -> dict:
    ws = _git_ws(tmp_path / "ws")
    block = {"enabled": True, "agent": "codex", "workspace": str(ws), **respond}
    return config(repos=[repo or {"slug": UP, "backend": "gh", "activity": True, "all_branches": True}],
                  respond=block)


def _run(cfg, sd, gh, now=T0):
    return cwp.run_poll(cfg, [], sd, backends={"gh": gh, "anonymous": FakeBackend("anonymous")}, now=now)


def _listing(**heads: str) -> dict:
    return {"branches?per_page=100": ok([{"name": n.replace("__", "/"), "commit": {"sha": s}}
                                         for n, s in heads.items()]),
            "issues?state=all*": ok([]), "issues/comments*": ok([]), "pulls/comments*": ok([])}


def _commit(c: str, author: str, committer: str | None = None, msg: str = "feat: x") -> dict:
    return {"sha": sha(c), "author": {"login": author}, "committer": {"login": committer or author},
            "commit": {"message": msg}}


def _queued(sd: Path) -> list[dict]:
    out: list[dict] = []
    for p in sorted((sd / "respond" / "pending").iterdir()):
        out += json.loads(p.read_text())
    return out


# ------------------------------------------------------------------------------------------------- all_branches
def test_the_first_listing_is_a_silent_baseline_and_a_new_branch_compares_from_base(tmp_path: Path) -> None:
    cfg, sd = _cfg(tmp_path), _sd(tmp_path)
    s = _run(cfg, sd, FakeBackend(table=_listing(main=sha("a"), dependabot__x=sha("9"))))
    assert s["delivered"] == [] and not (sd / "respond" / "pending").exists()
    heads = State(sd).load().data["heads"]
    assert heads == {f"{UP}@main": sha("a")}   # dependabot/ is ignored by default
    table = _listing(main=sha("a"), feature__y=sha("b"))
    table[f"compare/{sha('a')}...{sha('b')}"] = ok({"status": "ahead", "total_commits": 1,
                                                    "commits": [_commit("c", COAUTHOR, msg=f"x\n{MARKER}")]})
    s = _run(cfg, sd, FakeBackend(table=table), now=LATER)
    assert s["delivered"] == [f"{UP}:branch_created:feature/y:{sha('b')}", f"{UP}:commit:{sha('c')}"]
    assert s["respond_queued"] == 1
    queued = _queued(sd)
    assert [q["id"] for q in queued] == [f"{UP}:commit:{sha('c')}"]
    assert MARKER not in json.dumps(queued)   # ids, kinds and links only


def test_a_deleted_branch_leaves_the_state(tmp_path: Path) -> None:
    cfg, sd = _cfg(tmp_path), _sd(tmp_path)
    _run(cfg, sd, FakeBackend(table=_listing(main=sha("a"), old=sha("b"))))
    _run(cfg, sd, FakeBackend(table=_listing(main=sha("a"))), now=LATER)
    assert State(sd).load().data["heads"] == {f"{UP}@main": sha("a")}


@pytest.mark.parametrize("author, committer, triggers", [
    (COAUTHOR, COAUTHOR, True),
    (COAUTHOR, "web-flow", True),       # a merge or edit GitHub made for the coauthor
    (COAUTHOR, OPERATOR, False),        # the operator's rebase or cherry-pick of a coauthor's commit
    (OPERATOR, "web-flow", False),
    (COAUTHOR, "renovate[bot]", False),
])
def test_only_a_coauthors_own_commit_triggers(tmp_path: Path, author, committer, triggers) -> None:
    cfg, sd = _cfg(tmp_path), _sd(tmp_path)
    _run(cfg, sd, FakeBackend(table=_listing(main=sha("a"))))
    table = _listing(main=sha("b"))
    table["compare/*"] = ok({"status": "ahead", "total_commits": 1, "commits": [_commit("c", author, committer)]})
    s = _run(cfg, sd, FakeBackend(table=table), now=LATER)
    assert s.get("respond_queued", 0) == int(triggers)


def test_compares_past_the_cap_keep_their_old_head(tmp_path: Path) -> None:
    sd = _sd(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    cfg = config(repos=[{"slug": UP, "backend": "gh", "activity": True, "all_branches": True}],
                 limits={"max_compares_per_run": 1},
                 respond={"enabled": True, "agent": "codex", "workspace": str(ws)})
    _run(cfg, sd, FakeBackend(table=_listing(a=sha("1"), b=sha("2"))))
    table = _listing(a=sha("3"), b=sha("4"))
    table["compare/*"] = ok({"status": "ahead", "total_commits": 0, "commits": []})
    gh = FakeBackend(table=table)
    _run(cfg, sd, gh, now=LATER)
    assert sum(1 for _, p in gh.calls if p.startswith("compare/")) == 1
    assert State(sd).load().data["heads"] == {f"{UP}@a": sha("3"), f"{UP}@b": sha("2")}


@pytest.mark.parametrize("mutate", [
    lambda c: c["repos"][0].update(all_branches=True, branches=["main"]),
    lambda c: c["repos"][0].update(ignore_branch_prefixes=["../x"]),
    lambda c: c.update(respond={"enabled": True, "agent": "goose", "workspace": "/w"}),
    lambda c: c.update(respond={"enabled": True, "agent": "codex"}),
    lambda c: c.update(respond={"agent": "codex", "workspace": "rel"}),
    lambda c: c.update(respond={"env": ["GH_TOKEN"]}),
    lambda c: c.update(respond={"env": ["AGENTTEAMS_MANAGEMENT_SIGNING_KEY"]}),
    lambda c: c.update(respond={"env": ["GIT_ASKPASS"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(gh pr create)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(git push)"]}),
    lambda c: c.update(respond={"agent": "codex", "allow_tools": ["shell(git status)"]}),
    lambda c: c.update(respond={"on": []}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(python3)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(env make)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(git)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(git remote)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(git grep)"]}),
    lambda c: c.update(respond={"agent": "copilot-cli", "allow_tools": ["shell(git diff)"]}),
    lambda c: c.update(respond={"timeout_s": 9000}),
])
def test_bad_respond_and_branch_settings_are_refused(mutate) -> None:
    from tests._collab_watch_fakes import raw_config
    from agentteams.collab_watch.config import validate_config

    raw = raw_config()
    mutate(raw)
    with pytest.raises(ConfigError):
        validate_config(raw)


def test_respond_defaults_are_off() -> None:
    r = config()["respond"]
    assert r["enabled"] is False and r["timeout_s"] == 1800 and r["max_per_day"] == 6 and r["on"] == ["commit", "blocker"]
    ok_cfg = config(respond={"agent": "copilot-cli", "allow_tools": ["shell(ls)", "shell(git status)"]})
    assert ok_cfg["respond"]["allow_tools"] == ["shell(ls)", "shell(git status)"]


# ------------------------------------------------------------------------------------------------------ the run
def _queue(cfg, sd, n=1):
    entries = [{"id": f"{UP}:commit:{sha(str(i))}", "repo": UP, "kind": "commit", "trigger": True,
                "url": f"https://github.com/{UP}/commit/{sha(str(i))}", "actor": COAUTHOR,
                "title_untrusted": MARKER} for i in range(n)]
    return rs.queue_triggers(cfg, sd, entries, "2026-11-30T120000Z")


def _agent(tmp_path: Path, body: str = "print('done')") -> tuple[str, str]:
    path = tmp_path / "agent"
    digest = write_exe(path, body)
    path.chmod(0o700)
    return str(path), digest


class Runner:
    def __init__(self, rc=0):
        self.rc, self.calls = rc, []

    def __call__(self, argv, env, cwd, log, timeout):
        self.calls.append((argv, dict(env), cwd, log, timeout))
        return self.rc


def _ready(tmp_path: Path, **respond):
    agent, digest = _agent(tmp_path)
    return _cfg(tmp_path, agent_path=agent, agent_sha256=digest, **respond)


def test_nothing_queued_is_idle_and_off_is_off(tmp_path: Path) -> None:
    sd = _sd(tmp_path)
    assert rs.run_respond(config(), sd)["outcome"] == "off"
    runner = Runner()
    assert rs.run_respond(_ready(tmp_path), sd, session=lambda: None, runner=runner)["outcome"] == "idle"
    assert runner.calls == []


def test_an_agent_session_cannot_start_the_responder(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    _queue(cfg, sd)
    runner = Runner()
    r = rs.run_respond(cfg, sd, session=lambda: "collab-watch-respond", runner=runner)
    assert r["outcome"] == "refused" and runner.calls == [] and _queued(sd)


def test_a_run_starts_the_agent_with_a_fixed_prompt_and_no_credentials(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    assert _queue(cfg, sd, 2) == 2
    runner = Runner()
    environ = {"HOME": "/h", "PATH": "/usr/bin", "GH_TOKEN": "x", "GITHUB_TOKEN": "y", "SSH_AUTH_SOCK": "/s",
               "AGENTTEAMS_MANAGEMENT_SIGNING_KEY": "k"}
    r = rs.run_respond(cfg, sd, now=T0, session=lambda: None, runner=runner, environ=environ)
    assert r["outcome"] == "ok" and r["count"] == 2
    argv, env, cwd, _log, timeout = runner.calls[0]
    assert argv[1:5] == ["exec", "--ignore-user-config", "--sandbox", "workspace-write"]
    assert "network_access=false" in argv[6]
    assert MARKER not in " ".join(argv) and "batch-2026-11-30T120000Z.json" in argv[-1]
    assert not {"GH_TOKEN", "GITHUB_TOKEN", "SSH_AUTH_SOCK", "AGENTTEAMS_MANAGEMENT_SIGNING_KEY"} & set(env)
    assert env[rs.SESSION_MARKER] == "collab-watch-respond" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert Path(env["GIT_CONFIG_GLOBAL"]).read_text() == "[credential]\n\thelper =\n"
    assert cwd == cfg["respond"]["workspace"] and timeout == 1800
    batch = json.loads((Path(cwd) / rs.WORKSPACE_SUBDIR / "batch-2026-11-30T120000Z.json").read_text())
    assert len(batch["entries"]) == 2 and MARKER not in json.dumps(batch)
    assert _queued(sd) == []   # spent
    assert rs.run_respond(cfg, sd, session=lambda: None, runner=runner)["outcome"] == "idle"


@pytest.mark.parametrize("agent, expect", [
    ("claude-code", ["-p", "--restricted", "--permission-mode", "acceptEdits", "--strict-mcp-config", "--settings"]),
    ("copilot-cli", ["-p", "--disable-builtin-mcps", "--allow-tool", "shell(git status)", "shell(git push)"]),
    ("codex", ["exec", "--ignore-user-config", "workspace-write"]),
])
def test_each_agent_gets_its_own_restricted_command_line(tmp_path: Path, agent, expect) -> None:
    extra = {"allow_tools": ["shell(git status)"]} if agent == "copilot-cli" else {}
    cfg = _cfg(tmp_path, agent=agent, **extra)
    argv = rs.build_argv(cfg, "/bin/agent", "PROMPT", tmp_path / "mcp.json")
    assert all(x in argv for x in expect)
    if agent == "claude-code":
        i = argv.index("--disallowedTools")
        assert argv[i + 1:] == ["Bash", "WebFetch", "WebSearch"]
        deny = json.loads(argv[argv.index("--settings") + 1])["permissions"]["deny"]
        assert "Edit(./.git/**)" in deny and "Write(./.claude/**)" in deny
    assert "--dangerously-skip-permissions" not in argv and "--add-dir" not in argv


def test_the_daily_cap_leaves_the_batch_pending(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path, max_per_day=1), _sd(tmp_path)
    runner = Runner()
    _queue(cfg, sd)
    assert rs.run_respond(cfg, sd, now=T0, session=lambda: None, runner=runner)["outcome"] == "ok"
    _queue(cfg, sd)
    r = rs.run_respond(cfg, sd, now=LATER, session=lambda: None, runner=runner)
    assert r["outcome"] == "capped" and len(runner.calls) == 1 and _queued(sd)


def test_a_changed_agent_is_refused_and_repeated_failures_are_unhealthy(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    Path(cfg["respond"]["agent_path"]).write_text("#!/bin/sh\necho swapped\n")
    runner = Runner()
    for _ in range(rs.FAILURES_UNHEALTHY):
        _queue(cfg, sd)
        assert rs.run_respond(cfg, sd, session=lambda: None, runner=runner)["outcome"] == "refused"
    assert runner.calls == [] and rs.respond_problems(sd)


def test_run_logged_kills_a_slow_agent_and_caps_its_log(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(rs, "LOG_CAP", 1000)
    log = tmp_path / "a.log"
    rc = rs.run_logged([sys.executable, "-c", "import sys,time; sys.stdout.write('x'*5000); sys.stdout.flush(); "
                                              "time.sleep(30)"], {"PATH": os.environ["PATH"]}, str(tmp_path), log, 1.5)
    assert rc is None and log.stat().st_size < 1100 and "killed" in log.read_text()
    assert rs.run_logged([sys.executable, "-c", "pass"], {}, str(tmp_path), tmp_path / "b.log", 10) == 0
    chatty = [sys.executable, "-c", "import sys,time\nwhile True:\n sys.stdout.write('y'*100); sys.stdout.flush(); "
                                    "time.sleep(0.01)"]
    assert rs.run_logged(chatty, {}, str(tmp_path), tmp_path / "c.log", 1.5) is None   # never quiet, still killed


def test_a_governed_governance_dir_needs_the_grant(tmp_path: Path, monkeypatch) -> None:
    gov = tmp_path / "gov"
    gov.mkdir()
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    cfg["governance_dir"] = str(gov)
    import agentteams.cli.decision_log as dl

    monkeypatch.setattr(dl, "_enforce_decision_signing", lambda _p: True)
    _queue(cfg, sd)
    runner = Runner()
    r = rs.run_respond(cfg, sd, manifest_sha256="a" * 64, session=lambda: None, runner=runner)
    assert r["outcome"] == "refused" and "collab-respond:" in r["reason"] and runner.calls == []
    r = rs.run_respond(cfg, sd, manifest_sha256=None, session=lambda: None, runner=runner)
    assert r["outcome"] == "refused" and "snapshot" in r["reason"]


# -------------------------------------------------------------------------------------------------------- units
def test_the_responder_has_its_own_unit(tmp_path: Path) -> None:
    argv = units.service_argv(tmp_path, "f" * 64, tmp_path / "c.json", tmp_path / "w.json", tmp_path, "respond")
    assert argv[-1] == "respond" and "--watchlist" not in argv
    plist = units.render_launchd(argv, "/usr/bin", 60, tmp_path, "respond")
    assert units.RESPOND_LABEL in plist and "<string>Standard</string>" in plist and "respond.out.log" in plist
    service, timer = units.render_systemd(argv, "/usr/bin", 60, "respond")
    assert "RuntimeMaxSec=7500" in service and "OnUnitActiveSec=60s" in timer
    assert "RuntimeMaxSec=2100" in units.render_systemd(argv, "/usr/bin", 60, "respond", 2100)[0]
    with pytest.raises(units.UnitError):
        units.render_launchd(argv, "/usr/bin", 60, tmp_path)   # the poll keeps its 300 s floor
    files = units.unit_files("darwin", {"HOME": str(tmp_path)}, "respond")
    assert files[0].name == f"{units.RESPOND_LABEL}.plist"


def test_the_responder_marker_is_an_agent_session_marker() -> None:
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    assert (rs.SESSION_MARKER, "collab-watch-respond") in INVOKER_ENV_MARKERS


# ------------------------------------------------------------------------------------------------ installer step
def _raw(tmp_path: Path, **respond) -> dict:
    from tests._collab_watch_fakes import raw_config

    ws = tmp_path / "ws"
    ws.mkdir(exist_ok=True)
    return raw_config(respond={"enabled": True, "workspace": str(ws), **respond})


def test_install_asks_for_the_agent_and_pins_it(tmp_path: Path) -> None:
    from agentteams.collab_watch import respond_install as ri

    agent, digest = _agent(tmp_path)
    answers = iter(["2", "YES"])
    lines: list[str] = []
    raw = ri.configure_respond(_raw(tmp_path, agent_path=agent), ask=lambda _q: next(answers), out=lines.append,
                               run=lambda argv, env: (0, b"", b""), env={})
    assert raw["respond"]["agent"] == "codex" and raw["respond"]["agent_sha256"] == digest
    assert raw["respond"]["agent_path"] == os.path.realpath(agent)


@pytest.mark.parametrize("answers, rc, why", [
    (["9"], 0, "no agent chosen"),
    (["1", "no"], 0, "not confirmed"),
    (["1", "YES"], 1, ".gitignore"),
])
def test_install_refuses_without_a_choice_a_confirmation_or_a_gitignore(tmp_path: Path, answers, rc, why) -> None:
    from agentteams.collab_watch import respond_install as ri
    from agentteams.collab_watch.pins import PinRefused

    agent, _ = _agent(tmp_path)
    it = iter(answers)
    with pytest.raises(PinRefused, match=why):
        ri.configure_respond(_raw(tmp_path, agent_path=agent), ask=lambda _q: next(it), out=lambda _l: None,
                             run=lambda argv, env: (rc, b"", b""), env={})


def test_install_refuses_a_changed_agent_without_repin(tmp_path: Path) -> None:
    from agentteams.collab_watch import respond_install as ri
    from agentteams.collab_watch.pins import PinRefused

    agent, _ = _agent(tmp_path)
    raw = _raw(tmp_path, agent="codex", agent_path=agent, agent_sha256="0" * 64)
    with pytest.raises(PinRefused, match="repin-agent"):
        ri.configure_respond(raw, ask=lambda _q: "YES", out=lambda _l: None, run=lambda a, e: (0, b"", b""), env={})
    assert ri.configure_respond(raw, ask=lambda _q: "YES", out=lambda _l: None, run=lambda a, e: (0, b"", b""),
                                env={}, repin=True)["respond"]["agent_sha256"] != "0" * 64


# ------------------------------------------------------------------------------- SEC-...-respond-impl C2, C5, C6, M4
def test_a_workspace_that_adds_a_credential_or_is_not_ignored_is_refused(tmp_path: Path) -> None:
    import subprocess

    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    ws = Path(cfg["respond"]["workspace"])
    subprocess.run(["git", "-C", str(ws), "config", "credential.helper", "osxkeychain"], check=True,
                   env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})
    _queue(cfg, sd)
    r = rs.run_respond(cfg, sd, session=lambda: None, runner=Runner())
    assert r["outcome"] == "refused" and "credential.helper" in r["reason"]
    for key, value in (("core.hooksPath", "hooks"), ("include.path", "x.cfg"),
                       ("remote.origin.url", "https://u:p@github.com/o/r")):
        subprocess.run(["git", "-C", str(ws), "config", key, value], check=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})
        assert rs.run_respond(cfg, sd, session=lambda: None, runner=Runner())["outcome"] == "refused"
        subprocess.run(["git", "-C", str(ws), "config", "--unset", key], check=True,
                       env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})
    subprocess.run(["git", "-C", str(ws), "config", "--unset", "credential.helper"], check=True,
                   env={"PATH": "/usr/bin:/bin", "HOME": str(ws)})
    (ws / ".gitignore").write_text("")
    r = rs.run_respond(cfg, sd, session=lambda: None, runner=Runner())
    assert r["outcome"] == "refused" and ".gitignore" in r["reason"]


def test_git_finds_no_credential_under_the_agents_environment(tmp_path: Path) -> None:
    import subprocess

    cfg = _ready(tmp_path)
    rdir = rs.respond_dir(_sd(tmp_path))
    env = rs.build_env(cfg, rdir, {"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"})
    p = subprocess.run(["git", "credential", "fill"], input=b"protocol=https\nhost=github.com\n\n",
                       cwd=cfg["respond"]["workspace"], env=env, capture_output=True, timeout=20)
    assert b"password=" not in p.stdout


def test_a_symlinked_batch_dir_is_refused(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    ws = Path(cfg["respond"]["workspace"])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (ws / ".agentteams").symlink_to(elsewhere)
    _queue(cfg, sd)
    r = rs.run_respond(cfg, sd, session=lambda: None, runner=Runner())
    assert r["outcome"] == "refused" and not list(elsewhere.iterdir())   # git's own check or the custody check
    (ws / ".gitignore").write_text(".agentteams/\n")
    with pytest.raises(rs.RespondError, match="symlink"):
        rs.workspace_dir(ws)


def test_copilot_is_refused_while_user_mcp_servers_are_configured(tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / ".copilot").mkdir(parents=True)
    rs.check_copilot_mcp(home)   # no file: fine
    (home / ".copilot" / "mcp-config.json").write_text(json.dumps({"mcpServers": {"x": {"command": "x"}}}))
    with pytest.raises(rs.RespondError, match="MCP"):
        rs.check_copilot_mcp(home)


def test_a_missing_governance_dir_is_refused_not_ungoverned(tmp_path: Path) -> None:
    cfg, sd = _ready(tmp_path), _sd(tmp_path)
    cfg["governance_dir"] = str(tmp_path / "typo")
    _queue(cfg, sd)
    runner = Runner()
    r = rs.run_respond(cfg, sd, session=lambda: None, runner=runner)
    assert r["outcome"] == "refused" and "does not exist" in r["reason"] and runner.calls == []


def test_respond_list_limits_match_schema() -> None:
    """allow_tools must be distinct and env is capped at 20 names, as the schema says."""
    import pytest
    from agentteams.collab_watch import config as c
    with pytest.raises(c.ConfigError):
        c._validate_respond({"enabled": False, "env": [f"X{i}" for i in range(21)]})
    tool = sorted(c.COPILOT_ALLOWED_TOOLS)[0]
    base = {"enabled": False, "allow_tools": [tool, tool]}
    with pytest.raises(c.ConfigError):
        c._validate_respond(base)
