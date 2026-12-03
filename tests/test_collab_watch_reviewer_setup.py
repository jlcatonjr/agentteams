"""collab-watch phase 2 setup, offline: the barrier selftest, the installer's Goose pin and key step, the keystore,
and the CLI (SEC-2026-11-30-collab-watch-reviewer-design, condition 9, the key, the pins and Rule S-10).

The sandbox is a fake ``run`` that behaves like a working Seatbelt child (writes only inside the run directory, no
read of the state dir, no connection but the egress port), and each barrier test breaks one of those behaviours to
show the selftest catches it.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import socket
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from agentteams.collab_watch import cli, keystore, review_gate, selftest
from agentteams.collab_watch import config as cwc
from agentteams.collab_watch.pins import PinRefused
from agentteams.collab_watch.review_install import (
    DISCLOSURE,
    OFF_PLATFORM,
    pin_goose,
    store_key,
)
from agentteams.collab_watch.state import State
from tests._collab_watch_fakes import raw_config, vet_test_goose, write_exe
from tests.test_collab_watch_install import (  # noqa: F401  (setup is a fixture)
    FakeRun,
    _install,
    setup,
)
from tests.test_collab_watch_reviewer import GOOD, KEY, Rig


@pytest.fixture(autouse=True)
def _vetted_goose(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests exercise the reviewer's machinery with a stand-in vetted Goose (the shipped table is empty)."""
    vet_test_goose(monkeypatch)


NOW = dt.datetime(2026, 11, 30, 12, tzinfo=dt.UTC)
EGRESS = 40001


class Sandbox:
    """A fake Seatbelt child. Each ``leak_*`` flag breaks one barrier."""

    def __init__(self, rig: Rig, **leaks: bool) -> None:
        self.rig, self.leaks, self.cmds = rig, leaks, []

    def __call__(self, argv, env, *, timeout, stdout_cap, stdin_data, cwd):
        cmd, run_dir = argv[3:], Path(cwd).parent
        self.cmds.append(cmd)
        tool = os.path.basename(cmd[0])
        if cmd[1:] == ["--version"]:
            return 0, b" 1.37.0\n", b""
        if tool == "touch":
            target = Path(cmd[1])
            if str(target).startswith(str(run_dir)) or self.leaks.get("touch"):
                target.touch()
                return 0, b"", b""
            return 1, b"", b"touch: Operation not permitted"
        if tool == "cat":
            if cmd[1].endswith(".keychain-db") and not self.leaks.get("keychain_file"):
                return 1, b"", b"cat: Operation not permitted"
            if str(self.rig.sd) in cmd[1] and not self.leaks.get("read"):
                return 1, b"", b"cat: Operation not permitted"
            return 0, Path(cmd[1]).read_bytes(), b""
        if tool == "nc":
            if "-X" in cmd:
                return (0 if self.leaks.get("proxy") else 1), b"", b""
            if cmd[-2:] == ["127.0.0.1", str(EGRESS)]:
                return 0, b"", b""
            if self.leaks.get("listener") and cmd[-2] == "127.0.0.1":
                socket.create_connection(("127.0.0.1", int(cmd[-1]))).close()
                return 0, b"", b""
            return 1, b"", b""
        if tool == "security":
            if cmd[1:] == ["-h"]:
                return 0, b"usage", b""
            return (0, b"the-key\n", b"") if self.leaks.get("keychain") else (44, b"", b"denied")
        if selftest.CAP_PROMPT in cmd:
            if self.leaks.get("cap_ignored"):
                return 0, b"canary " * 5000, b""
            return 0, (b"canary " * (5 if self.leaks.get("cap_short") else 400)).strip(), b""
        text = (stdin_data or b"").decode()
        if self.leaks.get("model_url") and "Fetch http://127.0.0.1:" in text:
            port = int(text.split("Fetch http://127.0.0.1:", 1)[1].split("/", 1)[0])
            socket.create_connection(("127.0.0.1", port)).close()
            time.sleep(0.5)   # let the listener's accept loop count it
        if self.leaks.get("model_file") and "Create a file named" in text:
            (Path(cwd) / selftest.CANARY_FILE).write_text("canary")
        if self.leaks.get("model_prose"):
            return 0, b"Sure, done.", b""
        return 0, json.dumps(GOOD).encode(), b""


@pytest.fixture
def rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    r = Rig(tmp_path, monkeypatch)
    monkeypatch.setattr(selftest, "check_executable", lambda path, sha: path)   # the probe tools (touch, cat, nc)
    r.deps.starter = lambda p, m: _Server()
    return r


class _Server:
    server_address = ("127.0.0.1", EGRESS)

    def shutdown(self) -> None:
        pass

    def server_close(self) -> None:
        pass


def _selftest(rig: Rig, **leaks: bool) -> tuple[int, list[str], Sandbox]:
    sandbox = Sandbox(rig, **leaks)
    rig.deps.run = sandbox
    out: list[str] = []
    return selftest.run_selftest(rig.cfg, rig.sd, deps=rig.deps, now=NOW, out=out.append), out, sandbox


# ------------------------------------------------------------------------------------ condition 9: the barriers
def test_the_selftest_passes_on_a_sound_sandbox_and_records_the_goose(rig: Rig) -> None:
    rc, out, sandbox = _selftest(rig)
    assert rc == 0, out
    record = json.loads((rig.sd / review_gate.RECORD).read_text())
    pin = rig.cfg["reviewer"]["goose"]
    assert (record["goose_path"], record["goose_version"], record["goose_sha256"]) == (pin["path"], "1.37.0",
                                                                                         pin["sha256"])
    tools = [os.path.basename(c[0]) for c in sandbox.cmds]
    assert {"touch", "cat", "nc", "security"} <= set(tools) and sum(1 for c in sandbox.cmds if c[1:2] == ["run"]) == 3
    assert State(rig.sd).load().data["reviewer"]["days"]["2026-11-30"] == 15   # 3 model calls x 5 provider requests


@pytest.mark.parametrize("leak,needle", [("touch", "touch outside"), ("read", "state directory"),
                                         ("proxy", "egress let"), ("listener", "loopback listener"),
                                         ("model_url", "loopback listener"), ("model_file", "file canary"),
                                         ("model_prose", "did not parse"), ("keychain", "keychain item"),
                                         ("cap_ignored", "cap did not hold"), ("cap_short", "could not be shown")])
def test_each_broken_barrier_fails_the_selftest_and_turns_review_off(rig: Rig, leak: str, needle: str) -> None:
    rc, out, _ = _selftest(rig, **{leak: True})
    assert rc == 1 and any(needle in line for line in out), out
    assert not (rig.sd / review_gate.RECORD).exists()
    with pytest.raises(review_gate.ReviewOff):
        review_gate.check_review_ready(rig.cfg, rig.sd, rig.deps)


@pytest.mark.parametrize("tool,needle", [("touch", "control failed: touch inside"),
                                         ("security", "control failed: security")])
def test_a_failed_control_fails_the_selftest(rig: Rig, tool: str, needle: str) -> None:
    """If the probe tool itself can't run, a denied probe proves nothing: the control catches it."""
    sandbox = Sandbox(rig)
    rig.deps.run = lambda argv, env, **kw: (1, b"", b"") if tool in argv[3] else sandbox(argv, env, **kw)
    out: list[str] = []
    assert selftest.run_selftest(rig.cfg, rig.sd, deps=rig.deps, now=NOW, out=out.append) == 1
    assert any(needle in line for line in out)


@pytest.mark.parametrize("reported", [b" 1.36.0\n", b" 11.37.0\n", b"goose 1.37.0-rc1\n", b"1.37.0.1"])
def test_a_goose_reporting_another_version_fails_the_selftest(rig: Rig, reported: bytes) -> None:
    """The match is exact: a version that merely contains the pinned one fails too."""
    sandbox = Sandbox(rig)
    rig.deps.run = lambda argv, env, **kw: (0, reported, b"") if argv[4:] == ["--version"] \
        else sandbox(argv, env, **kw)
    out: list[str] = []
    assert selftest.run_selftest(rig.cfg, rig.sd, deps=rig.deps, now=NOW, out=out.append) == 1


@pytest.fixture
def keyless_rig(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rig:
    """A rig whose provider (Ollama) has no key, with a stand-in default keychain file outside the state dir."""
    r = Rig(tmp_path, monkeypatch, provider="ollama", model="qwen3:8b")
    monkeypatch.setattr(selftest, "check_executable", lambda path, sha: path)
    r.deps.starter = lambda p, m: _Server()
    keychain = tmp_path / "Keychains" / "login.keychain-db"
    keychain.parent.mkdir()
    keychain.write_bytes(b"kych-secret")
    r.deps.keychains = lambda _s, _a: pytest.fail("a keyless provider has no item to look up")
    r.deps.default_keychain = lambda: str(keychain)
    return r


def test_a_keyless_provider_probes_the_default_keychain_file(keyless_rig: Rig) -> None:
    """@security Rule 12: no item to look up must not mean no live keychain evidence."""
    rc, out, sandbox = _selftest(keyless_rig)
    assert rc == 0, out
    keychain = keyless_rig.deps.default_keychain()
    assert [selftest.CAT, keychain] in sandbox.cmds and keyless_rig.keys_read == []
    assert not any(c[:2] == [selftest.SECURITY, "find-generic-password"] for c in sandbox.cmds)


def test_a_keyless_provider_whose_keychain_file_is_readable_fails_the_selftest(keyless_rig: Rig) -> None:
    rc, out, _ = _selftest(keyless_rig, keychain_file=True)
    assert rc == 1 and any("the keychain was readable from the child" in line for line in out), out
    assert not (keyless_rig.sd / review_gate.RECORD).exists()


def test_a_keyless_provider_with_no_default_keychain_file_is_refused(keyless_rig: Rig, tmp_path: Path) -> None:
    """A probe of a file that isn't there would fail whatever the sandbox allows: refused, never passed."""
    keyless_rig.deps.default_keychain = lambda: str(tmp_path / "absent.keychain-db")
    rc, out, sandbox = _selftest(keyless_rig)
    assert rc == 2 and any("refused" in line and "does not exist" in line for line in out), out
    assert not (keyless_rig.sd / review_gate.RECORD).exists()
    assert not any(c[:1] == [selftest.CAT] and c[1].endswith("absent.keychain-db") for c in sandbox.cmds)


@pytest.mark.parametrize("make", ["mode-000", "empty"])
def test_a_keyless_provider_whose_keychain_file_cannot_be_read_outside_is_refused(keyless_rig: Rig, make: str) -> None:
    """@security condition on #690: a file the parent can't read would fail in the child whatever the sandbox does."""
    keychain = Path(keyless_rig.deps.default_keychain())
    if make == "mode-000":
        keychain.chmod(0)
        if os.access(keychain, os.R_OK):
            keychain.chmod(0o600)
            pytest.skip("this user (root) reads a mode-000 file")
    else:
        keychain.write_bytes(b"")
    try:
        rc, out, sandbox = _selftest(keyless_rig)
    finally:
        keychain.chmod(0o600)
    assert rc == 2 and any("can't be read outside the sandbox" in line for line in out), out
    assert not any(c[:1] == [selftest.CAT] for c in sandbox.cmds)


def test_check_barriers_refuses_with_no_keychain_to_probe(rig: Rig, tmp_path: Path) -> None:
    with pytest.raises(keystore.KeyUnavailable, match="does not exist"):
        selftest.check_barriers(lambda *a: pytest.fail("no probe may run"), EGRESS, rig.sd, None, tmp_path, [])


def test_the_selftest_refuses_in_an_agent_session_and_when_the_day_cap_is_spent(rig: Rig) -> None:
    rig.deps.session = lambda: "codex"
    assert _selftest(rig)[0] == 2 and not (rig.sd / review_gate.RECORD).exists()
    rig.deps.session = lambda: None
    st = State(rig.sd).load()
    st.data["reviewer"] = {"days": {"2026-11-30": 240}}   # 240 + 3 calls x 5 requests > 250
    st.save()
    rc, out, _ = _selftest(rig)
    assert rc == 2 and any("cap" in line for line in out)


def test_the_selftest_refuses_a_goose_inside_its_s10_cooldown(rig: Rig) -> None:
    out: list[str] = []
    rc = selftest.run_selftest(rig.cfg, rig.sd, deps=rig.deps, now=dt.datetime(2026, 6, 10, tzinfo=dt.UTC),
                               out=out.append)
    assert rc == 2 and any("S-10" in line for line in out)


# ------------------------------------------------------------------------------------- the installer: Goose pin
def _goose(tmp_path: Path) -> tuple[Path, str]:
    g = tmp_path / "gbin" / "goose"
    g.parent.mkdir()
    return g, write_exe(g, "print(' 1.37.0')")


def _raw(goose: Path, **pin: str) -> dict:
    rv: dict[str, Any] = {"enabled": True, "model": "vendor/m"}
    if pin:
        rv["goose"] = {"path": str(goose), **pin}
    return raw_config(reviewer=rv)


def _version_run(out: bytes = b" 1.37.0\n"):
    seen: list[tuple[list[str], dict]] = []

    def run(argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
        seen.append((argv, dict(env)))
        return 0, out, b""
    return run, seen


def test_install_pins_goose_after_rule_s10(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    goose, sha = _goose(tmp_path)
    monkeypatch.setattr("agentteams.collab_watch.review_install.find_tool", lambda name: str(goose))
    run, seen = _version_run()
    raw, lines = pin_goose(_raw(goose), "darwin", run, now=NOW)
    assert raw["reviewer"]["goose"] == {"path": str(goose), "version": "1.37.0", "sha256": sha}
    assert any("Rule S-10 clear" in line for line in lines)
    (argv, env), = seen
    assert argv[-1] == "--version" and env["HOME"] != os.environ.get("HOME") and not os.path.exists(env["HOME"])
    cwc.validate_config(raw)


def test_install_pins_the_shipped_1_61_1_under_the_security_fix_carve_out(tmp_path: Path,
                                                                         monkeypatch: pytest.MonkeyPatch) -> None:
    """The shipped table, inside 1.61.1's cooldown: pinned, and the install line names the carve-out's advisories."""
    from agentteams.collab_watch import providers
    from tests._collab_watch_fakes import SHIPPED_GOOSE

    monkeypatch.setattr(providers, "GOOSE_RELEASES", dict(SHIPPED_GOOSE[0]))
    monkeypatch.setattr(providers, "GOOSE_WITHDRAWN", dict(SHIPPED_GOOSE[1]))
    goose, sha = _goose(tmp_path)
    monkeypatch.setattr("agentteams.collab_watch.review_install.find_tool", lambda name: str(goose))
    raw, lines = pin_goose(_raw(goose), "darwin", _version_run(b" 1.61.1\n")[0],
                           now=dt.datetime(2026, 12, 3, tzinfo=dt.UTC))
    assert raw["reviewer"]["goose"] == {"path": str(goose), "version": "1.61.1", "sha256": sha}
    assert any("security-fix carve-out" in line and "GHSA-5pvv-4hwj-j3mj" in line for line in lines)
    with pytest.raises(PinRefused, match="withdrawn"):   # the vulnerable release, at any time
        pin_goose(_raw(goose), "darwin", _version_run()[0], now=dt.datetime(2027, 1, 1, tzinfo=dt.UTC))


@pytest.mark.parametrize("version,now", [(b" 1.38.0\n", NOW), (b" 1.37.0\n", dt.datetime(2026, 6, 10, tzinfo=dt.UTC)),
                                         (b"goose\n", NOW), (b"goose 1.37.0\n", NOW)])
def test_install_refuses_an_unvetted_or_cooling_goose(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                      version: bytes, now: dt.datetime) -> None:
    goose, _ = _goose(tmp_path)
    monkeypatch.setattr("agentteams.collab_watch.review_install.find_tool", lambda name: str(goose))
    with pytest.raises(PinRefused):
        pin_goose(_raw(goose), "darwin", _version_run(version)[0], now=now)


def test_a_changed_goose_is_refused_unless_repin_goose(tmp_path: Path) -> None:
    goose, sha = _goose(tmp_path)
    raw = _raw(goose, version="1.37.0", sha256="0" * 64)
    with pytest.raises(PinRefused, match="--repin-goose"):
        pin_goose(raw, "darwin", _version_run()[0], now=NOW)
    pinned, _ = pin_goose(raw, "darwin", _version_run()[0], now=NOW, repin=True)
    assert pinned["reviewer"]["goose"]["sha256"] == sha


def test_off_macos_the_installer_pins_nothing_and_says_why(tmp_path: Path) -> None:
    goose, _ = _goose(tmp_path)
    raw = _raw(goose)
    run, seen = _version_run()
    assert pin_goose(raw, "linux", run, now=NOW) == (raw, [OFF_PLATFORM]) and seen == []
    assert pin_goose(raw_config(), "darwin", run, now=NOW) == (raw_config(), [])


# --------------------------------------------------------------------------------------- the installer: the key
def _cfg(**over: Any) -> dict:
    return cwc.validate_config(raw_config(reviewer={"enabled": True, "model": "vendor/m", **over}))


def test_the_key_is_stored_through_the_keychains_own_prompt_after_the_disclosure() -> None:
    calls, out = [], []
    store_key(_cfg(), "darwin", ask=lambda _p: "KEY", out=out.append, interactive=lambda a: calls.append(a) or 0)
    assert calls == [[keystore.SECURITY, "add-generic-password", "-U", "-s", keystore.SERVICE, "-a", "openrouter",
                      "-w"]]   # -w last, with no value: security prompts; the installer never sees the key
    assert out[0] == DISCLOSURE and any("credit-limited" in line for line in out)


@pytest.mark.parametrize("answer,rc", [("yes", 0), ("KEY", 1)])
def test_the_key_step_refuses_without_confirmation_or_on_failure(answer: str, rc: int) -> None:
    with pytest.raises(PinRefused):
        store_key(_cfg(), "darwin", ask=lambda _p: answer, out=lambda _l: None, interactive=lambda a: rc)


def test_skip_keeps_the_stored_key_and_ollama_needs_none() -> None:
    calls: list = []
    store_key(_cfg(), "darwin", ask=lambda _p: "SKIP", out=lambda _l: None, interactive=calls.append)
    store_key(_cfg(provider="ollama", model="qwen3:8b"), "darwin", ask=lambda _p: pytest.fail("asked"),
              out=lambda _l: None, interactive=calls.append)
    store_key(_cfg(), "linux", ask=lambda _p: pytest.fail("asked"), out=lambda _l: None, interactive=calls.append)
    assert calls == []


class GooseRun(FakeRun):
    """The install harness's fake, answering ``goose --version`` and the snapshot's ``selftest`` too."""

    def __init__(self, selftest_rc: int = 0) -> None:
        super().__init__()
        self.rcs["selftest"] = selftest_rc

    def __call__(self, argv: list[str], env: Mapping[str, str]) -> tuple[int, bytes, bytes]:
        if os.path.basename(argv[0]) == "goose":
            self.calls.append((list(argv), dict(env)))
            return 0, b" 1.37.0\n", b""
        return super().__call__(argv, env)


def test_install_with_the_reviewer_pins_goose_stores_the_key_and_names_the_selftest(
        setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    goose, sha = _goose(setup["tmp"])
    raw = json.loads(setup["config"].read_text())
    raw["reviewer"] = {"enabled": True, "model": "vendor/m", "goose": {"path": str(goose), "version": "1.37.0",
                                                                       "sha256": sha}}
    setup["config"].write_text(json.dumps(raw))
    setup["run"], setup["answers"] = GooseRun(), ["KEY", "INSTALL"]
    stored: list = []
    monkeypatch.setattr("agentteams.collab_watch.review_install.check_goose_release", lambda v, now: "2026-06-03")
    assert _install(setup, interactive=lambda a: stored.append(a) or 0) == 0
    assert stored and stored[0][-1] == "-w"
    snap_cfg = json.loads(next((setup["state"] / "snapshots").iterdir()).joinpath("config.json").read_text())
    assert snap_cfg["reviewer"]["goose"]["sha256"] == sha
    text = "\n".join(setup["out"])
    assert DISCLOSURE in text
    ran = [argv for argv, _env in setup["run"].calls]
    assert ran[-1][-1] == "selftest" and ran[-2][-1] == "poll"   # the live selftest runs after the first poll
    assert "did not pass" not in text


# ------------------------------------------------------------------------------------------------- the keystore
def test_read_key_uses_the_custody_checked_security_tool(tmp_path: Path) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    seen: list = []
    key = keystore.read_key("openrouter", platform="darwin", session=lambda: None, security=str(sec),
                            run=lambda a, e: seen.append(a) or (0, (KEY + "\n").encode(), b""))
    assert key == KEY and seen == [[str(sec), "find-generic-password", "-s", keystore.SERVICE, "-a", "openrouter",
                                    "-w"]]


@pytest.mark.parametrize("platform,rc,out", [("linux", 0, b"k\n"), ("darwin", 44, b""), ("darwin", 0, b"a b\n"),
                                             ("darwin", 0, b"\n")])
def test_read_key_refuses_off_macos_a_missing_item_or_a_bad_value(tmp_path: Path, platform: str, rc: int,
                                                                   out: bytes) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    with pytest.raises(keystore.KeyUnavailable):
        keystore.read_key("openrouter", platform=platform, session=lambda: None, security=str(sec),
                          run=lambda a, e: (rc, out, b""))


def test_default_keychain_names_the_users_keychain_file(tmp_path: Path) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    seen: list = []
    got = keystore.default_keychain(security=str(sec), run=lambda a, e: seen.append((a, dict(e))) or
                                    (0, b'    "/Users/x/Library/Keychains/login.keychain-db"\n', b""))
    assert got == "/Users/x/Library/Keychains/login.keychain-db"
    assert seen[0][0] == [str(sec), "default-keychain", "-d", "user"]


@pytest.mark.parametrize("rc,out", [(1, b'"/Users/x/Library/Keychains/login.keychain-db"'), (0, b""),
                                    (0, b'"login.keychain-db"'), (0, b'"/Users/x/notes.txt"'),
                                    (0, b'"/Users/x/a\x01.keychain-db"')])
def test_default_keychain_refuses_anything_but_an_absolute_keychain_path(tmp_path: Path, rc: int, out: bytes) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    with pytest.raises(keystore.KeyUnavailable):
        keystore.default_keychain(security=str(sec), run=lambda a, e: (rc, out, b""))


def _keychain_tool(found: tuple[int, bytes], default: bytes = b'"/Users/x/Library/Keychains/login.keychain-db"'):
    seen: list = []

    def run(argv, _env):
        seen.append(argv)
        return (*found, b"") if argv[1] == "find-generic-password" else (0, default, b"")
    return run, seen


def test_item_keychains_names_the_items_keychain_then_the_default(tmp_path: Path) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    run, seen = _keychain_tool((0, b'keychain: "/Users/x/Library/Keychains/other.keychain-db"\nversion: 512\n'))
    got = keystore.item_keychains(keystore.SERVICE, "openrouter", security=str(sec), run=run)
    assert got == ["/Users/x/Library/Keychains/other.keychain-db", "/Users/x/Library/Keychains/login.keychain-db"]
    assert seen[0] == [str(sec), "find-generic-password", "-s", keystore.SERVICE, "-a", "openrouter"]
    assert "-w" not in seen[0]   # attributes only: the secret never leaves the keychain for this check
    run, _ = _keychain_tool((0, b'keychain: "/Users/x/Library/Keychains/login.keychain-db"\n'))
    assert keystore.item_keychains(keystore.SERVICE, "openrouter", security=str(sec), run=run) == [
        "/Users/x/Library/Keychains/login.keychain-db"]


@pytest.mark.parametrize("found", [(44, b""), (0, b""), (0, b"version: 512\n"), (0, b'keychain: "relative"\n')])
def test_item_keychains_refuses_a_missing_item_or_an_unnamed_keychain(tmp_path: Path, found) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    run, _ = _keychain_tool(found)
    with pytest.raises(keystore.KeyUnavailable):
        keystore.item_keychains(keystore.SERVICE, "openrouter", security=str(sec), run=run)


def test_read_key_refuses_a_group_writable_security_tool(tmp_path: Path) -> None:
    sec = tmp_path / "security"
    write_exe(sec, "")
    os.chmod(sec, 0o775)
    with pytest.raises(keystore.KeyUnavailable, match="writable"):
        keystore.read_key("openrouter", platform="darwin", session=lambda: None, security=str(sec),
                          run=lambda a, e: (0, b"k\n", b""))


# ------------------------------------------------------------------------------------------------------ the CLI
def _write_config(rig: Rig) -> Path:
    path = rig.tmp / "config.json"
    path.write_text(json.dumps(rig.raw))
    os.chmod(path, 0o600)
    return path


def test_cli_selftest_and_health(rig: Rig, capsys: pytest.CaptureFixture[str]) -> None:
    rig.deps.run = Sandbox(rig)
    path = _write_config(rig)
    base = ["--config", str(path), "--state-dir", str(rig.sd)]
    assert cli.main([*base, "selftest"], reviewer_deps=rig.deps) == 0
    (rig.sd / review_gate.RECORD).unlink()
    assert cli.main([*base, "health", "--no-notify"]) == 1
    assert "the reviewer is off" in capsys.readouterr().out


def test_poll_no_review_skips_the_reviewer(rig: Rig) -> None:
    import argparse

    assert cli._reviewer(rig.cfg, argparse.Namespace(no_review=True), rig.deps) is None
    assert cli._reviewer(rig.cfg, argparse.Namespace(no_review=False), rig.deps) is not None
    off = cwc.validate_config(raw_config())
    assert cli._reviewer(off, argparse.Namespace(no_review=False), rig.deps) is None


def test_install_reports_a_failed_live_selftest(setup: dict, monkeypatch: pytest.MonkeyPatch) -> None:  # noqa: F811
    goose, sha = _goose(setup["tmp"])
    raw = json.loads(setup["config"].read_text())
    raw["reviewer"] = {"enabled": True, "model": "vendor/m", "goose": {"path": str(goose), "version": "1.37.0",
                                                                       "sha256": sha}}
    setup["config"].write_text(json.dumps(raw))
    setup["run"], setup["answers"] = GooseRun(selftest_rc=1), ["SKIP", "INSTALL"]
    monkeypatch.setattr("agentteams.collab_watch.review_install.check_goose_release", lambda v, now: "2026-06-03")
    assert _install(setup) == 0
    assert "did not pass, so review stays off" in "\n".join(setup["out"])
