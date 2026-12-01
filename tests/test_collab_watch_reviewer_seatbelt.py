"""collab-watch reviewer: the child sandbox's barriers under the real ``sandbox-exec`` (condition 9, the sandbox).

Opt-in (``RUN_GOOSE_SEATBELT_PROBES=1``) on darwin with ``/usr/bin/sandbox-exec``, as
``test_goose_seatbelt_mechanism.py``: the CI ``macos-seatbelt`` job sets it. Sandbox-exec can't nest, so these
skip inside an already sandboxed process. No Goose and no network are needed: the selftest's own barrier probes
(:func:`agentteams.collab_watch.selftest.check_barriers`) run through the real child runner, profile and CONNECT
proxy, with ``/usr/bin/true`` standing in for Goose in the profile's exec allowlist.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

from agentteams.collab_watch import review_child, selftest
from agentteams.collab_watch.providers import PROVIDERS
from agentteams.collab_watch.state import check_state_dir

pytestmark = pytest.mark.skipif(
    not (os.environ.get("RUN_GOOSE_SEATBELT_PROBES") == "1" and sys.platform == "darwin"
         and Path(review_child.SANDBOX_EXEC).exists()),
    reason="opt-in macOS Seatbelt probes (RUN_GOOSE_SEATBELT_PROBES=1 on darwin)",
)
STAND_IN = "/usr/bin/true"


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


def test_every_barrier_holds_and_every_control_passes_under_the_real_profile(live) -> None:
    probe, port, state, listener = live
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)))
    assert bad == [] and listener.hits == 0


def test_a_profile_without_the_write_deny_is_caught(live, monkeypatch: pytest.MonkeyPatch) -> None:
    """Sensitivity: with writes opened to everything, the selftest's touch-outside probe reports it."""
    probe, port, state, listener = live
    real = review_child.child_profile
    monkeypatch.setattr(review_child, "child_profile",
                        lambda *a, **k: real(*a, **k).replace("(deny file-write*)\n", "", 1))
    with tempfile.TemporaryDirectory() as scratch:
        bad = selftest.check_barriers(probe, port, state, listener, Path(os.path.realpath(scratch)))
    assert any("touch outside" in line for line in bad)


def test_ssh_is_unreadable_from_the_child(live) -> None:
    probe, *_ = live
    ssh = Path.home() / ".ssh"
    if not ssh.is_dir():
        pytest.skip("no ~/.ssh on this host")
    assert probe(lambda _r: ["/bin/ls", str(ssh)], ["/bin/ls"], None).rc != 0
    assert probe(lambda _r: ["/bin/ls", "/usr"], ["/bin/ls"], None).rc == 0   # control
