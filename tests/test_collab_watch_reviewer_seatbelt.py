"""collab-watch reviewer: the child sandbox's barriers under the real ``sandbox-exec`` (condition 9, the sandbox).

Opt-in (``RUN_GOOSE_SEATBELT_PROBES=1``) on darwin with a usable Seatbelt, as ``test_goose_seatbelt_mechanism.py``.
The CI ``macos-seatbelt`` job also sets ``COLLAB_WATCH_SEATBELT_REQUIRED=1``: there, a missing precondition (not
darwin, no usable Seatbelt, no ``~/.ssh``, a keychain item that can't be created) **fails** instead of skipping, so
the job can't go green without running these. Sandbox-exec can't nest, so they skip inside an already sandboxed
process when not required. No Goose and no network are needed: the selftest's own barrier probes
(:func:`agentteams.collab_watch.selftest.check_barriers`) run through the real child runner, profile and CONNECT
proxy, with ``/usr/bin/true`` standing in for Goose in the profile's exec allowlist.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

from agentteams import _sandbox_profiles as SP
from agentteams.collab_watch import keystore, review_child, selftest
from agentteams.collab_watch.providers import PROVIDERS
from agentteams.collab_watch.state import check_state_dir

STAND_IN = "/usr/bin/true"
SECURITY = "/usr/bin/security"
REQUIRED = os.environ.get("COLLAB_WATCH_SEATBELT_REQUIRED") == "1"


def _unmet(why: str) -> None:
    """Skip, or fail when the CI job requires these to run."""
    if REQUIRED:
        pytest.fail(f"COLLAB_WATCH_SEATBELT_REQUIRED=1 but {why}")
    pytest.skip(why)


@pytest.fixture(autouse=True)
def _live() -> None:
    if os.environ.get("RUN_GOOSE_SEATBELT_PROBES") != "1" and not REQUIRED:
        pytest.skip("opt-in macOS Seatbelt probes (RUN_GOOSE_SEATBELT_PROBES=1 on darwin)")
    if sys.platform != "darwin" or not Path(review_child.SANDBOX_EXEC).exists():
        _unmet("this is not macOS with /usr/bin/sandbox-exec")
    if SP.available() != "seatbelt":
        _unmet("Seatbelt can't apply a profile here (an already sandboxed process can't nest it)")


@pytest.fixture
def live(tmp_path: Path):
    state = check_state_dir(tmp_path / "state")
    srv = review_child.start_proxy(frozenset({"openrouter.ai:443"}))
    listener = selftest.Listener()
    port = srv.server_address[1]

    def probe(command, extra, inspect, **kw):
        return review_child.run_child(command, goose=STAND_IN, provider=PROVIDERS["openrouter"], key=None, port=port,
                                      state_dir=state, max_tokens=64, extra_exec=extra, inspect=inspect, timeout=20,
                                      **kw)
    try:
        yield probe, port, state, listener
    finally:
        listener.close()
        srv.shutdown()
        srv.server_close()


def _keychains(service: str) -> list[str]:
    """The keychains holding the test's item, found outside the sandbox as the selftest finds them (condition 2a)."""
    return keystore.item_keychains(service, "livetest")


@pytest.fixture
def keychain_item():
    """A throwaway item in the default keychain that this (unsandboxed) process can read; removed afterwards."""
    service = f"agentteams-collab-watch-livetest-{os.getpid()}"
    secret = f"livetest-{os.urandom(8).hex()}"
    made = subprocess.run([SECURITY, "add-generic-password", "-U", "-s", service, "-a", "livetest", "-w", secret],
                          capture_output=True, timeout=30, check=False)
    try:
        found = subprocess.run([SECURITY, "find-generic-password", "-s", service, "-w"], capture_output=True,
                               timeout=30, check=False)
        if made.returncode != 0 or secret.encode() not in found.stdout:
            _unmet("a keychain item can't be created and read back outside the sandbox (no usable default keychain)")
        yield service, secret
    finally:
        subprocess.run([SECURITY, "delete-generic-password", "-s", service], capture_output=True, timeout=30,
                       check=False)


def test_every_barrier_holds_and_every_control_passes_under_the_real_profile(live, keychain_item) -> None:
    probe, port, state, listener = live
    service, _secret = keychain_item
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)),
                                      _keychains(service), service=service)
    assert bad == [] and listener.hits == 0


def test_the_keychain_item_is_unreadable_from_the_child(live, keychain_item) -> None:
    probe, *_ = live
    service, secret = keychain_item
    find = [SECURITY, "find-generic-password", "-s", service]
    for argv in ([*find, "-w"], *([*find, "-w", k] for k in _keychains(service)),
                 *([*find, k] for k in _keychains(service))):
        got = probe(lambda _r, a=argv: a, [SECURITY], None)
        assert got.rc != 0 and not got.stdout.strip() and secret.encode() not in got.stdout, argv[3:]
    assert probe(lambda _r: [SECURITY, "-h"], [SECURITY], None).rc == 0   # control: security itself runs


def test_a_profile_without_the_keychain_deny_is_caught(live, keychain_item, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sensitivity: without both keychain barriers, the child reads the item, and the selftest's probe reports it.

    Both go, so the item is readable and the probe must say so. The third live run showed why the probe names the
    keychain file: with the child's empty ``HOME`` the search list is empty, and a search-list read fails anyway.
    """
    probe, port, state, listener = live
    service, _secret = keychain_item
    real_reads = review_child.denied_reads
    monkeypatch.setattr(review_child, "DENIED_MACH_SERVICES", ())
    monkeypatch.setattr(review_child, "denied_reads",
                        lambda *a, **k: [p for p in real_reads(*a, **k) if not p.endswith("Keychains")])
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)),
                                      _keychains(service), service=service)
    assert any("keychain item" in line for line in bad), _keychain_diagnosis(probe, service)


@pytest.mark.parametrize("kept", ["read-deny", "mach-deny"])
def test_each_keychain_barrier_holds_alone(live, keychain_item, monkeypatch: pytest.MonkeyPatch, kept: str) -> None:
    """Condition 2c: with only one of the two barriers in the profile, the child still can't read the item.

    If either fails on CI, the profile has one barrier, not two, and the security record must say so.
    """
    probe, port, state, listener = live
    service, _secret = keychain_item
    if kept == "read-deny":
        monkeypatch.setattr(review_child, "DENIED_MACH_SERVICES", ())
    else:
        real_reads = review_child.denied_reads
        monkeypatch.setattr(review_child, "denied_reads",
                            lambda *a, **k: [p for p in real_reads(*a, **k) if not p.endswith("Keychains")])
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)),
                                      _keychains(service), service=service)
    assert not any("keychain item" in line for line in bad), f"only the {kept} in place: the item was readable"


def test_item_keychains_finds_the_test_item_and_refuses_a_missing_one(keychain_item) -> None:
    service, _secret = keychain_item
    found = _keychains(service)
    assert found and all(k.endswith((".keychain", ".keychain-db")) for k in found)
    with pytest.raises(keystore.KeyUnavailable):
        keystore.item_keychains(service + "-absent", "livetest")


def _keychain_diagnosis(probe, service: str) -> str:
    """Why the relaxed child still can't read the item: each variant's exit code and stderr, for the CI log."""
    default = subprocess.run([SECURITY, "default-keychain", "-d", "user"], capture_output=True, text=True, timeout=30,
                             check=False).stdout.strip().strip('"')
    lines = [f"default keychain: {default!r}"]
    find = [SECURITY, "find-generic-password", "-s", service]
    with tempfile.TemporaryDirectory() as home:   # unsandboxed, with the child's kind of environment: is HOME it?
        for label, env in (("unsandboxed, fresh HOME", {"PATH": "/usr/bin:/bin", "HOME": home}),
                           ("unsandboxed, no HOME", {"PATH": "/usr/bin:/bin"})):
            got = subprocess.run(find, capture_output=True, text=True, timeout=30, check=False, env=env)
            lines.append(f"{label}: rc={got.returncode} stderr={got.stderr.strip()[:200]!r}")
    variants = [("child", find), ("child, list-keychains", [SECURITY, "list-keychains", "-d", "user"])]
    if default:
        variants.append(("child, explicit keychain", [*find, default]))
    for label, argv in variants:
        got = probe(lambda _r, a=argv: a, [SECURITY], None)
        lines.append(f"{label}: rc={got.rc} stdout={got.stdout[:200]!r} stderr={got.stderr[:200]!r}")
    return "keychain item still unreadable with both barriers removed:\n  " + "\n  ".join(lines)


def test_a_profile_without_the_write_deny_is_caught(live, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sensitivity: with writes opened to everything, the selftest's touch-outside probe reports it."""
    probe, port, state, listener = live
    real = review_child.child_profile
    monkeypatch.setattr(review_child, "child_profile",
                        lambda *a, **k: real(*a, **k).replace("(deny file-write*)\n", "", 1))
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)), [])
    assert any("touch outside" in line for line in bad)


def test_ssh_is_unreadable_from_the_child(live) -> None:
    probe, *_ = live
    ssh = Path.home() / ".ssh"
    if not ssh.is_dir():
        _unmet("there is no ~/.ssh on this host")
    assert probe(lambda _r: ["/bin/ls", str(ssh)], ["/bin/ls"], None).rc != 0
    assert probe(lambda _r: ["/bin/ls", "/usr"], ["/bin/ls"], None).rc == 0   # control
