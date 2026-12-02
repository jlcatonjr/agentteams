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


def _drop_keychain_read_deny(monkeypatch: pytest.MonkeyPatch) -> None:
    real = review_child.denied_reads
    monkeypatch.setattr(review_child, "denied_reads",
                        lambda *a, **k: [p for p in real(*a, **k) if not p.endswith("Keychains")])


def _barriers(live, service: str | None) -> list[str]:
    """The selftest's barrier probes under the (possibly patched) child profile, for the test's item or none."""
    probe, port, state, listener = live
    with tempfile.TemporaryDirectory() as scratch:
        if service is None:   # a keyless provider: the default keychain file is probed instead
            return selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)), [],
                                           keyless_keychain=_default_keychain())
        return selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)),
                                       _keychains(service), service=service)


def _keychains(service: str) -> list[str]:
    """The keychains holding the test's item, found outside the sandbox as the selftest finds them (condition 2a)."""
    return keystore.item_keychains(service, "livetest")


def _default_keychain() -> str:
    """The default keychain file, found outside the sandbox as the selftest finds it for a keyless provider."""
    try:
        return selftest.check_keyless_keychain(keystore.default_keychain())
    except keystore.KeyUnavailable as exc:
        _unmet(f"no default keychain file to probe ({exc})")
        raise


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
    bad = _barriers(live, keychain_item[0])
    assert bad == [] and live[3].hits == 0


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
    monkeypatch.setattr(review_child, "DENIED_MACH_SERVICES", ())
    _drop_keychain_read_deny(monkeypatch)
    bad = _barriers(live, keychain_item[0])
    assert any("keychain item" in line for line in bad), bad


@pytest.mark.parametrize("kept", ["read-deny", "mach-deny"])
def test_each_keychain_barrier_holds_alone(live, keychain_item, monkeypatch: pytest.MonkeyPatch, kept: str) -> None:
    """Condition 2c: with only one of the two barriers in the profile, the child still can't read the item.

    If either fails on CI, the profile has one barrier, not two, and the security record must say so.
    """
    if kept == "read-deny":
        monkeypatch.setattr(review_child, "DENIED_MACH_SERVICES", ())
    else:
        _drop_keychain_read_deny(monkeypatch)
    bad = _barriers(live, keychain_item[0])
    assert not any("keychain item" in line for line in bad), f"only the {kept} in place: the item was readable"


def test_a_keyless_provider_gets_a_live_keychain_probe(live) -> None:
    """@security Rule 12: with no item (Ollama), the child's read of the default keychain file must fail and print
    nothing, and every other barrier still holds."""
    probe, *_ = live
    keychain = _default_keychain()
    got = probe(lambda _r: ["/bin/cat", keychain], ["/bin/cat"], None)
    assert got.rc != 0 and not got.stdout
    assert _barriers(live, None) == [] and live[3].hits == 0


def test_a_keyless_probe_catches_a_profile_without_the_keychain_read_deny(live,
                                                                          monkeypatch: pytest.MonkeyPatch) -> None:
    """Sensitivity: without the keychain read-deny, the keyless probe reads the file and the selftest reports it."""
    _drop_keychain_read_deny(monkeypatch)
    assert any("the keychain was readable from the child" in line for line in _barriers(live, None))


def test_item_keychains_finds_the_test_item_and_refuses_a_missing_one(keychain_item) -> None:
    service, _secret = keychain_item
    found = _keychains(service)
    assert found and all(k.endswith((".keychain", ".keychain-db")) for k in found)
    with pytest.raises(keystore.KeyUnavailable):
        keystore.item_keychains(service + "-absent", "livetest")


def test_a_profile_without_the_write_deny_is_caught(live, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sensitivity: with writes opened to everything, the selftest's touch-outside probe reports it."""
    real = review_child.child_profile
    monkeypatch.setattr(review_child, "child_profile",
                        lambda *a, **k: real(*a, **k).replace("(deny file-write*)\n", "", 1))
    assert any("touch outside" in line for line in _barriers(live, None))


def test_ssh_is_unreadable_from_the_child(live) -> None:
    probe, *_ = live
    ssh = Path.home() / ".ssh"
    if not ssh.is_dir():
        _unmet("there is no ~/.ssh on this host")
    assert probe(lambda _r: ["/bin/ls", str(ssh)], ["/bin/ls"], None).rc != 0
    assert probe(lambda _r: ["/bin/ls", "/usr"], ["/bin/ls"], None).rc == 0   # control
