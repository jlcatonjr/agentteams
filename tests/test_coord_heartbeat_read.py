"""coord_daemon.read_heartbeat: a malformed, symlinked or special heartbeat file reads as stopped."""
from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


def _bus(tmp_path: Path) -> Path:
    bus = tmp_path / "bus"
    bus.mkdir(mode=0o700)
    return bus


@pytest.mark.parametrize("content", [b"[]", b"1", b'"x"', b"{", b"\xff", b"{}" + b" " * (64 * 1024)])
def test_a_malformed_heartbeat_reads_as_stopped(tmp_path: Path, content: bytes) -> None:
    from agentteams import coord_daemon

    bus = _bus(tmp_path)
    (bus / coord_daemon.HEARTBEAT_FILENAME).write_bytes(content)
    assert coord_daemon.read_heartbeat(bus)["status"] == "stopped"


def test_a_symlinked_or_special_heartbeat_reads_as_stopped(tmp_path: Path) -> None:
    from agentteams import coord_daemon

    bus = _bus(tmp_path)
    real = tmp_path / "real.json"
    real.write_text(json.dumps({"ts": 9e12, "teams": ["team-a"], "idle_wakeup": True, "execute": True}))
    (bus / coord_daemon.HEARTBEAT_FILENAME).symlink_to(real)
    assert coord_daemon.read_heartbeat(bus)["status"] == "stopped"
    (bus / coord_daemon.HEARTBEAT_FILENAME).unlink()
    os.mkfifo(bus / coord_daemon.HEARTBEAT_FILENAME)
    assert coord_daemon.read_heartbeat(bus)["status"] == "stopped"   # a FIFO neither blocks nor counts
