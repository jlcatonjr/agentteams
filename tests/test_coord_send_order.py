"""Messages sent within one second are claimed in the order they were sent."""

from __future__ import annotations

from pathlib import Path

from agentteams._coord_backend import MaildirBackend


def test_maildir_keeps_send_order_within_a_second(tmp_path: Path) -> None:
    beta, alpha = MaildirBackend(tmp_path, "beta"), MaildirBackend(tmp_path, "alpha")
    sent = [beta.enqueue(recipient="alpha", subject=str(n), body="b")["id"] for n in range(20)]
    assert sorted(sent) == sent
    claimed = [alpha.claim(lease_seconds=60) for _ in sent]
    assert [m["id"] for m in claimed if m is not None] == sent
