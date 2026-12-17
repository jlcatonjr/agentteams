"""Phase 2 PR-5b: processes racing on a ``bus-db`` primary store (as if PR-5c had made it selectable).

Maildir peers deliver to ``new/`` while ``bus-db`` senders enqueue straight into ``bus.db``, two
drainers move the Maildir deliveries across, and two consumers claim and ack. Every message must be
stored once and acked once, no process may die (a SIGBUS shows as return code -10), and the
watermark ``seq`` must never go down.
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agentteams import _coord_backend, _coord_notify

REPO = Path(__file__).resolve().parents[1]
PER_PRODUCER = 50

_PRODUCER = """
import json, sys, time
from pathlib import Path
from agentteams import _coord_backend, _coord_bus
_coord_backend._NOT_ENABLED.clear()  # test only: stands in for PR-5c
bus, go, kind, name, n = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4], int(sys.argv[5])
while not go.exists():
    time.sleep(0.001)
ids = []
for i in range(n):
    if kind == "maildir":
        ids.append(_coord_bus.enqueue_message(bus, recipient="alpha", sender=name, subject=f"m{i}", body="b").stem)
    else:
        ids.append(_coord_backend.get_backend(bus, name).enqueue(recipient="alpha", subject=f"d{i}", body="b")["id"])
print(json.dumps(ids))
"""

_DRAINER = """
import sys, time
from pathlib import Path
from agentteams import _bus_db, _coord_backend, _coord_notify
_coord_backend._NOT_ENABLED.clear()  # test only: stands in for PR-5c
bus, go, stop = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
while not go.exists():
    time.sleep(0.001)
moved = 0
while not stop.exists():
    moved += _bus_db.drain_maildir_to_bus_db(bus, bus.parent / "bus.db", team="alpha",
                                             notify_dir=_coord_notify.notify_dir_for(bus))["drained"]
    time.sleep(0.002)
print(moved)
"""

_CONSUMER = """
import json, sys, time
from pathlib import Path
from agentteams import _coord_backend
_coord_backend._NOT_ENABLED.clear()  # test only: stands in for PR-5c
bus, go, stop, inst = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
while not go.exists():
    time.sleep(0.001)
acked = []
while True:
    backend = _coord_backend.get_backend(bus, "alpha")
    claimed = backend.claim(lease_seconds=300, instance_id=inst)
    if claimed is None:
        if stop.exists():
            break
        time.sleep(0.003)
        continue
    backend.ack(msg_id=claimed["id"], instance_id=inst, notify_sender=False)
    acked.append(claimed["id"])
print(json.dumps(acked))
"""


def _pending(bus: Path) -> int:
    new = _coord_backend.MaildirBackend.list_envelope_paths(bus / "alpha" / "new")
    return len(new) + len(_coord_backend.get_backend(bus, "alpha").inbox())


def test_enqueue_drain_claim_and_ack_race_without_loss_or_duplicates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("AGENTTEAMS_COORD_EXCLUSIVE", raising=False)
    monkeypatch.setenv("AGENTTEAMS_COORD_BACKEND", "bus-db")
    monkeypatch.setattr(_coord_backend, "_NOT_ENABLED", {})  # test only: stands in for PR-5c
    store = Path(os.path.realpath(tmp_path)) / "store"
    store.mkdir(mode=0o700)
    bus, go, stop = store / "bus", store / "go", store / "stop"
    _coord_backend.get_backend(bus, "warmup").enqueue(recipient="beta", subject="s", body="b")  # create bus.db once
    env = {**os.environ, "PYTHONPATH": str(REPO)}

    def spawn(code: str, *args: str) -> subprocess.Popen[str]:
        return subprocess.Popen([sys.executable, "-c", code, str(bus), str(go), *args], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    producers = [spawn(_PRODUCER, kind, f"{kind[:4]}-{i}", str(PER_PRODUCER))
                 for kind in ("maildir", "bus-db") for i in range(2)]
    drainers = [spawn(_DRAINER, str(stop)) for _ in range(2)]
    consumers = [spawn(_CONSUMER, str(stop), f"c-{i}") for i in range(2)]
    go.touch()
    seqs: list[int] = []
    deadline = time.monotonic() + 18
    while time.monotonic() < deadline:
        mark = _coord_notify.read_watermark(bus, "alpha")
        if mark is not None:
            seqs.append(mark["seq"])
        if all(p.poll() is not None for p in producers) and _pending(bus) == 0:
            break
        time.sleep(0.002)
    stop.touch()
    procs = producers + drainers + consumers
    outputs = [p.communicate(timeout=20) for p in procs]
    assert [p.returncode for p in procs] == [0] * len(procs), [err[-1500:] for _, err in outputs]  # -10 is SIGBUS

    produced = [i for out, _ in outputs[:4] for i in json.loads(out)]
    acked = [i for out, _ in outputs[6:] for i in json.loads(out)]
    assert len(produced) == len(set(produced)) == 4 * PER_PRODUCER
    assert len(acked) == len(set(acked)), "a message was acked twice"
    assert set(acked) == set(produced), "a message was lost"
    assert sum(int(out) for out, _ in outputs[4:6]) == 2 * PER_PRODUCER  # each delivery drained once
    assert seqs and seqs == sorted(seqs), "the watermark seq went down"

    conn = sqlite3.connect(store / "bus.db")
    try:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        rows = conn.execute("SELECT id, state FROM bus_messages WHERE recipient = 'alpha'").fetchall()
    finally:
        conn.close()
    assert sorted(r[0] for r in rows) == sorted(produced) and {r[1] for r in rows} == {"done"}
    assert _coord_backend.MaildirBackend.list_envelope_paths(bus / "alpha" / "new") == []
    assert _coord_notify.read_watermark(bus, "alpha")["pending"] == 0
