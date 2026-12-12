"""collab-watch's operator-run installer: the sealed snapshot, its manifest check at poll start, the units, send.sh.

No network, and no real launchctl or systemctl: every subprocess the installer would run goes through a fake, except
the end-to-end snapshot tests, which run the snapshot's own interpreter on a config whose repositories are disabled.
@security SEC-2026-11-30-collab-watch-design, conditions 3, 7, 8, 10 and 11.
"""

from __future__ import annotations

import json
import os
import plistlib
import stat
import subprocess
import sys
from collections.abc import Iterator, Mapping
from pathlib import Path

import pytest

from agentteams.collab_watch import install as cwi
from agentteams.collab_watch import pins as cwp
from agentteams.collab_watch import snapshot as cws
from agentteams.collab_watch import units as cwu
from agentteams.collab_watch import wheel_record as cwr
from agentteams.collab_watch.cli import main as cli_main
from agentteams.collab_watch.budget import FetchError
from agentteams.collab_watch.config import validate_config
from agentteams.collab_watch.terminal import OperatorRefused, check_operator_terminal
from agentteams.update_lock import INVOKER_ENV_MARKERS
from tests._collab_watch_fakes import raw_config

REPO_ROOT = Path(__file__).resolve().parents[1]
MARKERS = [v for v, _ in INVOKER_ENV_MARKERS]
VERSION_OUT = b"gh version 2.63.0 (2026-01-01)\nhttps://github.com/cli/cli/releases/tag/v2.63.0\n"
AUTH_OUT = (b"github.com\n  Logged in to github.com account octo-operator (keyring)\n"
            b"  - Active account: true\n  - Token: gho_************************************\n"
            b"  - Token scopes: 'read:org', 'repo'\n")


def _unseal(root: Path) -> None:
    for dirpath, dirnames, _files in os.walk(root):
        for d in [dirpath, *(os.path.join(dirpath, n) for n in dirnames)]:
            if not os.path.islink(d):
                os.chmod(d, 0o700)


class FakeRun:
    """Answers gh, the linters and the snapshot interpreter; records every argv and environment."""

    def __init__(self, validate_rc: int = 0, poll_rc: int = 0) -> None:
        self.calls: list[tuple[list[str], dict[str, str]]] = []
        self.rcs = {"validate": validate_rc, "poll": poll_rc}

    def __call__(self, argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
        self.calls.append((list(argv), dict(env)))
        if argv[-1] == "--version":
            return 0, VERSION_OUT, b""
        if argv[-2:] == ["auth", "status"]:
            return 0, b"", AUTH_OUT
        if argv[-1] in self.rcs:
            return self.rcs[argv[-1]], f"{argv[-1]} ran".encode(), b""
        return 0, b"", b""   # plutil / systemd-analyze


def _fake_venv(path: Path) -> None:
    site = cws.site_packages(path)
    site.mkdir(parents=True)
    (path / "bin").mkdir()
    (path / "bin" / "python").symlink_to(sys.executable)
    (path / "pyvenv.cfg").write_text(f"home = {os.path.dirname(sys.executable)}\n")


def _package(tmp_path: Path) -> Path:
    pkg = tmp_path / "src" / "agentteams"
    (pkg / "collab_watch").mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""A stand-in package."""\n')
    (pkg / "collab_watch" / "cli.py").write_text("X = 1\n")
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "x.cpython-311.pyc").write_bytes(b"\0")
    return pkg


@pytest.fixture
def setup(tmp_path: Path) -> Iterator[dict]:
    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/bin/sh\nexit 0\n")
    os.chmod(gh, 0o700)
    cfg = raw_config(backends={"gh": {"path": str(gh)}})
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(json.dumps(cfg))
    os.chmod(cfg_path, 0o600)
    home = tmp_path / "home"
    home.mkdir()
    state = tmp_path / "state"
    d = {"tmp": tmp_path, "gh": gh, "config": cfg_path, "home": home, "state": state, "pkg": _package(tmp_path),
         "run": FakeRun(), "answers": ["INSTALL"], "out": []}
    yield d
    if (state / cwi.SNAPSHOTS).exists():
        _unseal(state / cwi.SNAPSHOTS)


def _install(d: dict, platform: str = "darwin", env: dict | None = None, **kw) -> int:
    answers = d["answers"]
    env = {"HOME": str(d["home"])} if env is None else env
    return cwi.run_install(d["config"], kw.pop("watchlist", None), kw.pop("state_dir", d["state"]),
                           platform=platform, env=env, isatty=kw.pop("isatty", lambda: True),
                           ask=lambda _p: answers.pop(0), out=d["out"].append, run=d["run"], package_dir=d["pkg"],
                           source_check=lambda _p: None, make_venv=_fake_venv, **kw)


def _snapshot(d: dict) -> Path:
    (snap,) = (d["state"] / cwi.SNAPSHOTS).iterdir()
    return snap


# ------------------------------------------------------------------------------------------------ operator only
@pytest.mark.parametrize("marker", MARKERS)
def test_install_refuses_inside_an_agent_session(setup: dict, marker: str,
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    rc = _install(setup, env={"HOME": str(setup["home"]), marker: "1"})
    assert rc == 2 and "agent session" in capsys.readouterr().err
    assert not setup["state"].exists() and not setup["run"].calls


def test_install_refuses_without_a_terminal(setup: dict, capsys: pytest.CaptureFixture[str]) -> None:
    assert _install(setup, isatty=lambda: False) == 2
    assert "terminal" in capsys.readouterr().err
    assert not setup["state"].exists() and not setup["run"].calls


def test_check_operator_terminal_accepts_a_plain_terminal() -> None:
    """Negative control. CLAUDE_CODE_SSE_PORT alone is not a marker: an IDE's own terminal sets it (H1)."""
    check_operator_terminal(lambda: None, lambda: True)
    assert cwi.session_from({"HOME": "/srv/example", "CLAUDE_CODE_SSE_PORT": "1"}) is None
    with pytest.raises(OperatorRefused, match="agent session"):
        check_operator_terminal(lambda: "goose", lambda: True)


def test_install_refuses_an_interval_under_five_minutes_even_zero(setup: dict,
                                                                  capsys: pytest.CaptureFixture[str]) -> None:
    assert _install(setup, interval=0) == 2
    assert "at least 300" in capsys.readouterr().err and not setup["state"].exists()


def test_install_refuses_a_state_dir_inside_a_git_worktree(setup: dict, capsys: pytest.CaptureFixture[str]) -> None:
    """Condition 8: the snapshot and the inbox live under the state root, never in a checkout."""
    repo = setup["tmp"] / "checkout"
    (repo / ".git").mkdir(parents=True)
    assert _install(setup, state_dir=repo / "state") == 2
    assert "git worktree" in capsys.readouterr().err
    assert not (repo / "state").exists()


# ------------------------------------------------------------------------------------------------ the full flow
def test_install_on_macos_writes_a_sealed_snapshot_and_a_linted_plist(setup: dict) -> None:
    assert _install(setup) == 0
    snap = _snapshot(setup)
    plist_path = setup["home"] / "Library" / "LaunchAgents" / f"{cwu.LABEL}.plist"
    plist = plistlib.loads(plist_path.read_bytes())
    args = plist["ProgramArguments"]
    assert args[:4] == [str(snap / "venv" / "bin" / "python"), "-I", "-m", "agentteams.collab_watch"]
    digest = args[args.index("--snapshot-sha256") + 1]
    assert args[args.index("--snapshot") + 1] == str(snap) and args[-1] == "poll"
    assert args[args.index("--config") + 1] == str(snap / "config.json")
    assert plist["EnvironmentVariables"]["PATH"].split(":")[0] == str(setup["gh"].parent)
    assert plist["StartInterval"] == 300 and plist["Umask"] == 0o077
    cws.verify_snapshot(snap, digest)
    assert stat.S_IMODE(os.lstat(snap).st_mode) == 0o500
    assert stat.S_IMODE(os.lstat(snap / "config.json").st_mode) == 0o400
    assert not list(snap.rglob("__pycache__"))
    calls = [c for c, _ in setup["run"].calls]
    assert ["/usr/bin/plutil", "-lint"] == calls[2][:2] or not os.path.exists("/usr/bin/plutil")
    assert calls[-2] == args[:-1] + ["validate"] and calls[-1] == args
    assert setup["run"].calls[-1][1] == {"HOME": str(setup["home"]), "LANG": "C.UTF-8",
                                         "PATH": plist["EnvironmentVariables"]["PATH"]}
    text = "\n".join(setup["out"])
    assert f"launchctl bootstrap gui/{os.getuid()} " in text and "launchctl bootout" in text


def test_install_writes_no_unit_until_the_operator_types_install(setup: dict) -> None:
    setup["answers"][:] = ["yes"]
    assert _install(setup) == 2
    assert not (setup["home"] / "Library").exists()
    assert not [c for c, _ in setup["run"].calls if c[-1] in ("validate", "poll")]


def test_install_reports_a_refused_validate_and_prints_no_load_command(setup: dict) -> None:
    setup["run"] = FakeRun(validate_rc=2)
    assert _install(setup) == 1
    text = "\n".join(setup["out"])
    assert f"launchctl bootstrap gui/{os.getuid()} " not in text and "launchctl bootout" in text


def test_install_on_linux_writes_a_user_service_and_timer(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    """Condition 11 too: notify-send is recorded by its absolute path."""
    tool = setup["tmp"] / "tools" / "notify-send"
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\n")
    os.chmod(tool, 0o700)
    monkeypatch.setattr(cwp.shutil, "which", lambda name, path=None: str(tool) if name == "notify-send" else None)
    xdg = setup["tmp"] / "xdg"
    assert _install(setup, platform="linux", env={"HOME": str(setup["home"]), "XDG_CONFIG_HOME": str(xdg)}) == 0
    service = (xdg / "systemd" / "user" / f"{cwu.UNIT_NAME}.service").read_text()
    timer = (xdg / "systemd" / "user" / f"{cwu.UNIT_NAME}.timer").read_text()
    snap = _snapshot(setup)
    assert f'ExecStart="{snap}/venv/bin/python" "-I" "-m" "agentteams.collab_watch" "--snapshot"' in service
    assert "OnUnitActiveSec=300s" in timer and f"Unit={cwu.UNIT_NAME}.service" in timer
    pinned = json.loads((snap / "config.json").read_text())
    assert pinned["notify"]["notify_send"] == os.path.realpath(tool)
    assert "systemctl --user enable --now" in "\n".join(setup["out"])


# ------------------------------------------------------------------------------------------------ C3: gh pin
def test_install_pins_gh_path_version_and_sha256_and_never_prints_a_token(setup: dict) -> None:
    assert _install(setup) == 0
    pinned = json.loads((_snapshot(setup) / "config.json").read_text())["backends"]["gh"]
    assert pinned == {"path": str(setup["gh"]), "sha256": cws.file_sha256(setup["gh"]), "version": "2.63.0"}
    assert validate_config(json.loads((_snapshot(setup) / "config.json").read_text()))["backends"]["gh"]["version"]
    text = "\n".join(setup["out"])
    assert "gho_" not in text and "[a token line withheld]" in text
    assert "Token scopes: 'read:org', 'repo'" in text and "write scopes" in text and "fine-grained" in text
    gh_env = next(env for argv, env in setup["run"].calls if argv[-1] == "--version")
    assert gh_env["GH_PROMPT_DISABLED"] == "1" and "GH_DEBUG" not in gh_env


def test_a_changed_gh_is_refused_unless_repin_gh(setup: dict, capsys: pytest.CaptureFixture[str]) -> None:
    """IM-3a nit: a config pinning another sha256 is never re-pinned silently."""
    with pytest.raises(cwp.PinRefused, match="--repin-gh"):
        cwp.pin_gh({"path": str(setup["gh"]), "sha256": "0" * 64}, setup["run"])
    setup["config"].write_text(json.dumps(raw_config(backends={"gh": {"path": str(setup["gh"]), "sha256": "0" * 64}})))
    assert _install(setup) == 2
    assert "--repin-gh" in capsys.readouterr().err and not setup["state"].exists()
    pinned, lines = cwp.pin_gh({"path": str(setup["gh"]), "sha256": "0" * 64}, setup["run"], repin=True)
    assert pinned["sha256"] == cws.file_sha256(setup["gh"]) and any("RE-PINNED" in line for line in lines)
    assert _install(setup, repin_gh=True) == 0


def test_an_unchanged_gh_pin_needs_no_repin(setup: dict) -> None:
    sha = cws.file_sha256(setup["gh"])
    pinned, _lines = cwp.pin_gh({"path": str(setup["gh"]), "sha256": sha}, setup["run"])
    assert pinned["sha256"] == sha


def test_pin_gh_refuses_a_group_writable_gh(setup: dict) -> None:
    os.chmod(setup["gh"], 0o770)
    with pytest.raises(FetchError, match="not safely owned"):
        cwp.pin_gh({"path": str(setup["gh"])}, setup["run"])


def test_find_tool_refuses_a_group_writable_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """H10: git and notify-send get the backend custody check (no pin); a writable binary is refused."""
    tool = tmp_path / "git"
    tool.write_text("#!/bin/sh\n")
    os.chmod(tool, 0o700)
    monkeypatch.setattr(cwp.shutil, "which", lambda name, path=None: str(tool))
    assert cwp.find_tool("git") == os.path.realpath(tool)
    os.chmod(tool, 0o770)
    with pytest.raises(FetchError, match="not safely owned"):
        cwp.find_tool("git")
    with pytest.raises(cws.SnapshotError, match="not safely owned"):
        cwi._git_runner(FakeRun())(["status"], tmp_path)


def test_install_refuses_a_group_writable_notify_send(setup: dict, monkeypatch: pytest.MonkeyPatch,
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    tool = setup["tmp"] / "notify-send"
    tool.write_text("#!/bin/sh\n")
    os.chmod(tool, 0o772)
    monkeypatch.setattr(cwp.shutil, "which", lambda name, path=None: str(tool))
    assert _install(setup, platform="linux") == 2
    assert "not safely owned" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ rendering
def test_launchd_render_escapes_values_and_parses() -> None:
    text = cwu.render_launchd(["/opt/a&b/python", "-I"], "/usr/bin:/bin", 600, Path("/srv/s <x>"))
    plist = plistlib.loads(text.encode())
    assert plist["ProgramArguments"] == ["/opt/a&b/python", "-I"]
    assert plist["StandardErrorPath"] == "/srv/s <x>/service.err.log" and plist["StartInterval"] == 600


def test_units_refuse_an_interval_under_five_minutes() -> None:
    with pytest.raises(cwu.UnitError, match="300"):
        cwu.render_launchd(["/x"], "/usr/bin", 299, Path("/s"))
    with pytest.raises(cwu.UnitError, match="300"):
        cwu.render_systemd(["/x"], "/usr/bin", 60)


def test_systemd_quoting_doubles_percent_and_dollar_and_refuses_quotes() -> None:
    assert cwu.systemd_quote("/srv/100%/$HOME") == '"/srv/100%%/$$HOME"'
    for bad in ('/x"y', "/x\\y", "/x\ny", ""):
        with pytest.raises(cwu.UnitError):
            cwu.systemd_quote(bad)


def test_lint_skips_with_a_notice_when_the_tool_is_missing_and_raises_on_a_rejection() -> None:
    assert "skipped" in cwu.lint_units([Path("/x.plist")], "darwin", lambda a: (0, b"", b""), lambda _p: False)
    with pytest.raises(cwu.UnitError, match="rejected"):
        cwu.lint_units([Path("/x.service")], "linux", lambda a: (1, b"bad key", b""), lambda _p: True)


def test_send_sh_is_rendered_into_the_snapshot_with_its_interpreter_and_config(setup: dict) -> None:
    assert _install(setup) == 0
    snap = _snapshot(setup)
    script = (snap / "send.sh").read_text()
    assert "@@" not in script
    assert f'exec /usr/bin/env -i HOME="${{HOME:?}}" LANG=C.UTF-8 PATH=/usr/bin:/bin \\\n  ' \
           f'"{snap}/venv/bin/python" -I -m agentteams.collab_watch --config "{snap}/config.json" send "$1"' in script
    assert stat.S_IMODE(os.lstat(snap / "send.sh").st_mode) == 0o500


def test_systemd_path_refuses_dollar_and_gh_dir_colon() -> None:
    with pytest.raises(cwu.UnitError, match=r"\$"):
        cwu.render_systemd(["/x"], "/opt/$HOME/bin:/usr/bin", 300)
    with pytest.raises(cwu.UnitError, match="split PATH"):
        cwu.service_path("/opt/a:b/gh")
    assert cwu.service_path("/opt/gh/bin/gh") == "/opt/gh/bin:" + cwu.BASE_PATH


def test_install_reports_a_path_that_isnt_utf8_as_a_refusal(setup: dict, monkeypatch: pytest.MonkeyPatch,
                                                            capsys: pytest.CaptureFixture[str]) -> None:
    """A lone surrogate (a non-UTF-8 byte from the file system) is refused, never a traceback."""
    real = cwu.service_argv
    monkeypatch.setattr(cwu, "service_argv", lambda *a: [*real(*a), "/srv/\udcff"])
    assert _install(setup) == 2
    assert "UTF-8" in capsys.readouterr().err


def test_an_encoding_error_past_the_unit_check_is_still_a_refusal(setup: dict, monkeypatch: pytest.MonkeyPatch,
                                                                  capsys: pytest.CaptureFixture[str]) -> None:
    """@security install-impl 3: a UnicodeEncodeError anywhere in the install path is caught as a ValueError."""
    monkeypatch.setattr(cwu, "render_launchd", lambda *a: "<plist>\udcff</plist>\n")
    assert _install(setup) == 2
    assert "encode" in capsys.readouterr().err


def test_a_unit_write_failing_after_another_is_exit_3(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = []

    def write(path: Path, text: str) -> None:
        calls.append(path)
        if path.suffix == ".timer":
            raise OSError("disk full")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    monkeypatch.setattr(cwi, "_write_unit", write)
    assert _install(setup, platform="linux") == cwi.PARTIAL
    assert [p.suffix for p in calls] == [".service", ".timer"]
    assert "systemctl --user disable --now" in "\n".join(setup["out"])


@pytest.mark.parametrize(("poll_rc", "want"), [(1, 0), (2, 1)])
def test_the_first_poll_exit_codes(setup: dict, poll_rc: int, want: int) -> None:
    """Exit 1 (a source failed) still installs, with a warning; exit 2 (refused) is a failed install."""
    setup["run"] = FakeRun(poll_rc=poll_rc)
    assert _install(setup) == want
    text = "\n".join(setup["out"])
    assert ("launchctl bootstrap gui/" in text) == (want == 0)
    assert ("unhealthy" in text) == (poll_rc == 1)


def test_uninstall_prints_commands_and_deletes_nothing(setup: dict) -> None:
    assert _install(setup) == 0
    snap = _snapshot(setup)
    lines: list[str] = []
    assert cwi.run_uninstall(setup["state"], platform="darwin", env={"HOME": str(setup["home"])},
                             out=lines.append) == 0
    text = "\n".join(lines)
    assert f"launchctl bootout gui/{os.getuid()}/{cwu.LABEL}" in text and f"rm -rf {snap}" in text
    assert snap.is_dir() and (setup["home"] / "Library" / "LaunchAgents" / f"{cwu.LABEL}.plist").exists()


def test_send_sh_refuses_a_path_its_quotes_cant_hold() -> None:
    with pytest.raises(cwi.InstallRefused):
        cwi.render_send_sh(Path("/srv/$(x)/python"), Path("/srv/config.json"))


# ------------------------------------------------------------------------------------------------ the manifest
@pytest.fixture
def sealed(tmp_path: Path) -> Iterator[tuple[Path, str]]:
    parent = tmp_path / "snapshots"
    parent.mkdir(mode=0o700)
    raw = raw_config()
    snap, digest = cwi.build_snapshot(parent, raw, _package(tmp_path), {"source_commit": None}, _fake_venv)
    yield snap, digest
    _unseal(parent)


def _poke(path: Path, data: bytes | None = b"# x\n") -> None:
    os.chmod(path.parent, 0o700)
    if path.exists() and not path.is_symlink():
        os.chmod(path, 0o600)
    if data is not None:
        with open(path, "ab") as fh:
            fh.write(data)
        os.chmod(path, 0o400)
    os.chmod(path.parent, 0o500)


def test_verify_snapshot_accepts_the_sealed_snapshot_symlink_included(sealed: tuple[Path, str]) -> None:
    """Negative control: the venv's interpreter is a symlink (0777 on Linux) and is checked by target only."""
    snap, digest = sealed
    assert (snap / "venv" / "bin" / "python").is_symlink()
    manifest = cws.verify_snapshot(snap, digest)
    assert manifest["files"]["venv/bin/python"] == "link:" + sys.executable


def test_verify_snapshot_refuses_a_tampered_file(sealed: tuple[Path, str]) -> None:
    snap, digest = sealed
    _poke(cws.site_packages(snap / "venv") / "agentteams" / "collab_watch" / "cli.py")
    with pytest.raises(cws.SnapshotError, match="does not match"):
        cws.verify_snapshot(snap, digest)


@pytest.mark.parametrize("case", ["added", "writable", "digest", "link", "missing"])
def test_verify_snapshot_refuses_every_other_drift(sealed: tuple[Path, str], case: str) -> None:
    snap, digest = sealed
    bin_dir = snap / "venv" / "bin"
    if case == "added":
        _poke(bin_dir / "extra")
    elif case == "writable":
        os.chmod(snap / "config.json", 0o600)
    elif case == "digest":
        digest = "0" * 64
    elif case == "link":
        os.chmod(bin_dir, 0o700)
        (bin_dir / "python").unlink()
        (bin_dir / "python").symlink_to("/bin/sh")
        os.chmod(bin_dir, 0o500)
    else:
        os.chmod(snap, 0o700)
        (snap / "send.sh").unlink()
        os.chmod(snap, 0o500)
    with pytest.raises(cws.SnapshotError):
        cws.verify_snapshot(snap, digest)


def test_copy_package_refuses_a_symlink_inside_the_package(tmp_path: Path) -> None:
    pkg = _package(tmp_path)
    (pkg / "link.py").symlink_to(pkg / "__init__.py")
    with pytest.raises(cws.SnapshotError, match="only real files"):
        cws.copy_package(pkg, tmp_path / "copy")


def test_cli_refuses_a_snapshot_it_is_not_running_from(sealed: tuple[Path, str], tmp_path: Path,
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    """The in-process interpreter's agentteams is not the snapshot's, so --snapshot refuses before the config."""
    snap, digest = sealed
    rc = cli_main(["--snapshot", str(snap), "--snapshot-sha256", digest, "--config", str(tmp_path / "none.json"),
                   "poll"])
    assert rc == 2
    assert "agentteams is not running from that snapshot" in capsys.readouterr().err


# ------------------------------------------------------------------------------------------------ source check
def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                    "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)


def _git_runner(args: list[str], cwd: Path) -> tuple[int, bytes]:
    p = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, check=False)
    return p.returncode, p.stdout


def test_check_package_source_refuses_an_uncommitted_checkout(tmp_path: Path) -> None:
    repo = tmp_path / "checkout"
    pkg = repo / "agentteams"
    pkg.mkdir(parents=True)
    (pkg / "a.py").write_text("A = 1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "x")
    (pkg / "__pycache__").mkdir()
    (pkg / "__pycache__" / "a.cpython-311.pyc").write_bytes(b"\0")
    source = cws.check_package_source(pkg, git=_git_runner)   # bytecode alone is fine
    assert source is not None and len(source.commit) in (40, 64) and set(source.blobs) == {"a.py"}
    (pkg / "a.py").write_text("A = 2\n")
    with pytest.raises(cws.SnapshotError, match="uncommitted"):
        cws.check_package_source(pkg, git=_git_runner)


def _committed(tmp_path: Path) -> Path:
    repo = tmp_path / "checkout"
    pkg = repo / "agentteams"
    pkg.mkdir(parents=True)
    (pkg / "a.py").write_text("A = 1\n")
    (pkg / "b.py").write_text("B = 1\n")
    _git(repo, "init", "-q")
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "x")
    return pkg


@pytest.mark.parametrize("extra", ["untracked.py", "ignored.dat"])
def test_check_package_source_refuses_untracked_and_ignored_files(tmp_path: Path, extra: str) -> None:
    pkg = _committed(tmp_path)
    (pkg.parent / ".gitignore").write_text("*.dat\n")
    _git(pkg.parent, "add", ".gitignore")
    _git(pkg.parent, "commit", "-q", "-m", "ignore")
    (pkg / extra).write_text("x\n")
    with pytest.raises(cws.SnapshotError, match="untracked or ignored"):
        cws.check_package_source(pkg, git=_git_runner)


def test_the_copy_refuses_an_edit_hidden_by_skip_worktree(tmp_path: Path) -> None:
    """@security install-impl 1: git status is clean, but the bytes copied are not the commit's."""
    pkg = _committed(tmp_path)
    source = cws.check_package_source(pkg, git=_git_runner)
    assert source is not None and set(source.blobs) == {"a.py", "b.py"}
    assert cws.copy_package(pkg, tmp_path / "ok", source) == 2   # negative control: the clean copy
    _git(pkg.parent, "update-index", "--skip-worktree", "agentteams/a.py")
    (pkg / "a.py").write_text("A = 666\n")
    hidden = cws.check_package_source(pkg, git=_git_runner)
    assert hidden == source   # git status shows nothing
    with pytest.raises(cws.SnapshotError, match="not the file recorded in the commit"):
        cws.copy_package(pkg, tmp_path / "copy", hidden)


def test_the_copy_refuses_a_committed_file_missing_on_disk(tmp_path: Path) -> None:
    pkg = _committed(tmp_path)
    source = cws.check_package_source(pkg, git=_git_runner)
    (pkg / "b.py").unlink()
    with pytest.raises(cws.SnapshotError, match="missing files"):
        cws.copy_package(pkg, tmp_path / "copy", source)


def test_check_package_source_passes_a_package_outside_any_checkout(tmp_path: Path) -> None:
    assert cws.check_package_source(_package(tmp_path), git=_git_runner) is None


# ------------------------------------------------------------------------------------------------ wheel RECORD
def _wheel_site(tmp_path: Path, record_rows: list[str] | None = None) -> Path:
    """A fake site-packages holding agentteams and its dist-info, as pip would leave it."""
    import base64
    import hashlib

    site = tmp_path / "site"
    pkg = site / "agentteams"
    (pkg / "__pycache__").mkdir(parents=True)
    (pkg / "__init__.py").write_text('"""x"""\n')
    (pkg / "x.py").write_text("X = 1\n")
    (pkg / "__pycache__" / "x.cpython-311.pyc").write_bytes(b"\0")
    info = site / "agentteams-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: agentteams\nVersion: 1.0\n")

    def row(rel: str) -> str:
        data = (site / rel).read_bytes()
        return f"{rel},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},{len(data)}"
    rows = record_rows if record_rows is not None else [
        row("agentteams/__init__.py"), row("agentteams/x.py"), "agentteams/__pycache__/x.cpython-311.pyc,,",
        "agentteams-1.0.dist-info/RECORD,,"]
    (info / "RECORD").write_text("\n".join(rows) + "\n")
    return pkg


def test_a_wheel_install_copy_matches_its_record(tmp_path: Path) -> None:
    """Negative control: the default source for a package outside any checkout is its RECORD, and it matches."""
    pkg = _wheel_site(tmp_path)
    source = cwi._default_source(pkg, FakeRun())
    assert source.kind == "record" and set(source.blobs) == {"__init__.py", "x.py"}
    assert cws.copy_package(pkg, tmp_path / "copy", source) == 2


@pytest.mark.parametrize("case", ["edited", "extra", "missing-on-disk"])
def test_a_wheel_install_copy_refuses_drift_from_its_record(tmp_path: Path, case: str) -> None:
    pkg = _wheel_site(tmp_path)
    source = cwr.check_package_record(pkg)
    if case == "edited":
        (pkg / "x.py").write_text("X = 666\n")
        match = "different hash"
    elif case == "extra":
        (pkg / "planted.py").write_text("P = 1\n")
        match = "not listed"
    else:
        (pkg / "x.py").unlink()
        match = "missing files"
    with pytest.raises(cws.SnapshotError, match=match):
        cws.copy_package(pkg, tmp_path / "copy", source)


def test_a_wheel_install_without_a_record_is_refused(tmp_path: Path) -> None:
    pkg = _wheel_site(tmp_path)
    (pkg.parent / "agentteams-1.0.dist-info" / "RECORD").unlink()
    with pytest.raises(cws.SnapshotError, match="need exactly one"):
        cwr.check_package_record(pkg)


def test_other_distributions_beside_the_package_do_not_count_as_owners(tmp_path: Path) -> None:
    """@security cbd52af9 condition 1: a shared site-packages holds other packages (pip, say); only a RECORD that lists
    agentteams/__init__.py owns the package, and a dist-info with no RECORD is ignored."""
    pkg = _wheel_site(tmp_path)
    site = pkg.parent
    (site / "pip").mkdir()
    (site / "pip" / "__init__.py").write_text("")
    other = site / "pip-24.0.dist-info"
    other.mkdir()
    (other / "METADATA").write_text("Metadata-Version: 2.1\nName: pip\nVersion: 24.0\n")
    (other / "RECORD").write_text("pip/__init__.py,sha256=47DEQpj8HBSa-_TImW-5JCeuQeRkm5NMpJWZG3hSuFU,0\n")
    bare = site / "norecord-1.0.dist-info"
    bare.mkdir()
    (bare / "METADATA").write_text("Metadata-Version: 2.1\nName: norecord\nVersion: 1.0\n")
    source = cwr.check_package_record(pkg)
    assert set(source.blobs) == {"__init__.py", "x.py"}


def test_a_record_entry_without_a_hash_is_refused(tmp_path: Path) -> None:
    pkg = _wheel_site(tmp_path, ["agentteams/__init__.py,,", "agentteams/x.py,,"])
    with pytest.raises(cws.SnapshotError, match="no sha256 hash"):
        cwr.check_package_record(pkg)


def test_a_package_no_distribution_owns_is_refused(tmp_path: Path) -> None:
    with pytest.raises(cws.SnapshotError, match="need exactly one"):
        cwr.check_package_record(_package(tmp_path))


# ------------------------------------------------------------------------------------------------ end to end
@pytest.fixture(scope="module")
def real_snapshot(tmp_path_factory: pytest.TempPathFactory) -> Iterator[tuple[Path, str, Path]]:
    """A snapshot of the real package, in a real venv, with every repository disabled (so poll reads nothing)."""
    tmp = tmp_path_factory.mktemp("e2e")
    parent = tmp / "snapshots"
    parent.mkdir(mode=0o700)
    raw = raw_config(repos=[{"slug": "octo-org/example-team", "backend": "anonymous", "public": True,
                             "enabled": False}], backends={})
    snap, digest = cwi.build_snapshot(parent, raw, REPO_ROOT / "agentteams", {"source_commit": None})
    yield snap, digest, tmp / "state"
    _unseal(parent)


def _run_snapshot(snap: Path, digest: str, state: Path) -> subprocess.CompletedProcess[str]:
    argv = cwu.service_argv(snap, digest, snap / "config.json", None, state)
    env = {"HOME": os.environ.get("HOME", "/"), "LANG": "C.UTF-8", "PATH": cwu.BASE_PATH}
    return subprocess.run([*argv[:-1], "poll", "--no-notify"], capture_output=True, text=True, env=env, cwd="/",
                          check=False, timeout=120)


def test_the_service_polls_from_an_untouched_snapshot(real_snapshot: tuple[Path, str, Path]) -> None:
    """Negative control: the snapshot's own interpreter, with -I, imports the snapshot's agentteams and polls."""
    proc = _run_snapshot(*real_snapshot)
    assert proc.returncode == 0, proc.stderr
    assert "blockers_cleared" in proc.stdout


def test_the_service_refuses_a_tampered_snapshot_at_poll_start(real_snapshot: tuple[Path, str, Path]) -> None:
    snap, digest, state = real_snapshot
    target = cws.site_packages(snap / "venv") / "agentteams" / "collab_watch" / "fetch.py"
    original = target.read_bytes()
    try:
        _poke(target)
        proc = _run_snapshot(snap, digest, state)
    finally:
        os.chmod(target.parent, 0o700)
        os.chmod(target, 0o600)
        target.write_bytes(original)
        os.chmod(target, 0o400)
        os.chmod(target.parent, 0o500)
    assert proc.returncode == 2
    assert "collab_watch/fetch.py does not match the snapshot's manifest" in proc.stderr
    assert "blockers_cleared" not in proc.stdout


# ------------------------------------------------------------------------------------------------ wake responder
def _wake_setup(d: dict, **wake: object) -> None:
    raw = json.loads(d["config"].read_text())
    raw["wake"] = {"enabled": True, "bus_dir": str(d["tmp"]), "team": "team-a", **wake}
    d["config"].write_text(json.dumps(raw))


def _sealed_wake(d: dict) -> dict:
    return json.loads((_snapshot(d) / "config.json").read_text())["wake"]


@pytest.mark.parametrize("answer,expected", [("2", "antigravity"), ("antigravity", "antigravity"), ("1", "none"),
                                             ("", "none")])
def test_install_asks_which_responder_and_seals_the_answer(setup: dict, answer: str, expected: str) -> None:
    _wake_setup(setup)
    setup["answers"][:0] = [answer]
    assert _install(setup) == cwi.INSTALLED
    assert _sealed_wake(setup)["responder"] == expected
    assert f"Wake responder: {expected}" in setup["out"]
    assert ("--idle-wakeup --execute" in "\n".join(setup["out"])) == (expected == "antigravity")


def test_an_empty_answer_keeps_the_configs_own_responder(setup: dict) -> None:
    _wake_setup(setup, responder="antigravity")
    setup["answers"][:0] = [""]
    assert _install(setup) == cwi.INSTALLED and _sealed_wake(setup)["responder"] == "antigravity"


@pytest.mark.parametrize("answer", ["3", "claude-code", "openrouter", "yes"])
def test_any_other_answer_installs_nothing(setup: dict, answer: str, capsys: pytest.CaptureFixture[str]) -> None:
    _wake_setup(setup)
    setup["answers"][:0] = [answer]
    assert _install(setup) == 2 and "not a responder choice" in capsys.readouterr().err
    assert not (setup["state"] / cwi.SNAPSHOTS).exists() or not any((setup["state"] / cwi.SNAPSHOTS).iterdir())


def test_no_question_when_the_wake_is_off(setup: dict) -> None:
    assert _install(setup) == cwi.INSTALLED
    assert not any("Wake responder" in line for line in setup["out"])
