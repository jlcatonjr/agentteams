"""collab-watch's operator-only send: refusals, the clearance and HALT checks, spend-before-gh, and send.sh.

The clearance tests run against the real decision-log machinery (``security_gate`` and ``decision_log``) on a
decisions log in a temporary governance dir. gh is a fake script that records its argv, environment and the body it
was given; nothing reaches GitHub.
"""

from __future__ import annotations

import csv
import json
import os
import pty
import subprocess
from pathlib import Path

import pytest

from agentteams.cli import security_gate
from agentteams.collab_watch import cli as cwcli
from agentteams.collab_watch import config as cwc
from agentteams.collab_watch import drafts
from agentteams.collab_watch import send as cws
from tests._collab_watch_fakes import COAUTHOR, UP, raw_config, write_exe

TEMPLATE = Path(__file__).resolve().parents[1] / "agentteams" / "data" / "collab_watch" / "send.sh.template"
COLUMNS = ["timestamp", "requesting_agent", "action_reviewed", "verdict", "conditions", "conditions_verified"]
TARGET = {"repo": UP, "kind": "pull", "number": 19}
BODY = f"Hi @{COAUTHOR}: {UP}#19 is merged."


def row(action: str, verdict: str) -> dict[str, str]:
    """One decisions-log row by the security agent."""
    r = {"timestamp": "2026-11-30T12:00:00Z", "requesting_agent": "security", "action_reviewed": action,
         "verdict": verdict, "conditions_verified": "verified"}
    if verdict == "HALT-RETRACTED":
        r["conditions"] = "the HALT no longer applies"
    return r


class Rig:
    """A config, a fake pinned gh, a written draft and an empty decisions log, all under one tmp dir."""

    def __init__(self, tmp_path: Path, gh_rc: int = 0) -> None:
        self.tmp = tmp_path
        self.record = tmp_path / "gh-record.json"
        self.gh = tmp_path / "bin" / "gh"
        self.gh.parent.mkdir()
        pin = write_exe(self.gh, "import json, os, sys\n"
                                 "body = open(sys.argv[-1]).read()\n"
                                 f"calls = json.load(open({str(self.record)!r})) if os.path.exists("
                                 f"{str(self.record)!r}) else []\n"
                                 "calls.append({'argv': sys.argv, 'env': dict(os.environ), 'body': body})\n"
                                 f"json.dump(calls, open({str(self.record)!r}, 'w'))\n"
                                 f"sys.exit({gh_rc})")
        self.gov = tmp_path / "gov"
        raw = raw_config(backends={"gh": {"path": str(self.gh), "sha256": pin}},
                         allowed_targets=[{"repo": UP, "kind": "pull", "number": 19}],
                         allowed_recipients=[COAUTHOR], drafts_dir=str(tmp_path / "drafts"),
                         governance_dir=str(self.gov))
        self.config_path = tmp_path / "config.json"
        self.config_path.write_text(json.dumps(raw))
        os.chmod(self.config_path, 0o600)
        self.cfg = cwc.validate_config(raw)
        self.meta = drafts.write_draft(self.cfg, TARGET, [COAUTHOR], BODY)
        self.action = json.loads(self.meta.read_text())["clearance_id"]
        self.log = self.gov / "references" / "security-decisions.log.csv"
        self.log.parent.mkdir(parents=True)
        self.write_log()

    def write_log(self, *rows: dict[str, str]) -> None:
        with self.log.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)

    def append(self, *rows: dict[str, str]) -> None:
        with self.log.open("a", encoding="utf-8", newline="") as fh:
            csv.DictWriter(fh, fieldnames=COLUMNS, extrasaction="ignore").writerows(rows)

    def send(self, **kw) -> int:
        out: list[str] = []
        kw = {"session": lambda: None, "isatty": lambda: True, "ask": lambda _p: "SEND", "out": out.append} | kw
        return cws.send_draft(self.cfg, self.config_path, self.meta, **kw)

    def calls(self) -> list[dict]:
        return json.loads(self.record.read_text()) if self.record.exists() else []


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


# --------------------------------------------------------------------------------------------------------- the send
def test_a_cleared_send_posts_once_through_the_pinned_gh(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3 and the order: gh by absolute path, GH_PROMPT_DISABLED=1, no GH_DEBUG, the checked body."""
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("SOME_SECRET", "x")
    rig.write_log(row(rig.action, "PASS"))
    assert rig.send() == 0
    [call] = rig.calls()
    assert call["argv"][0] == str(rig.gh.resolve())
    assert call["argv"][1:7] == ["pr", "comment", "19", "--repo", UP, "--body-file"]
    assert call["body"] == BODY
    assert call["env"]["GH_PROMPT_DISABLED"] == "1"
    assert "GH_DEBUG" not in call["env"] and "SOME_SECRET" not in call["env"]


def test_the_clearance_is_single_use(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    assert rig.send() == 0
    assert rig.send() == 2
    assert len(rig.calls()) == 1


def test_the_clearance_is_spent_before_gh_runs(tmp_path: Path) -> None:
    """A gh failure after the spend can't be replayed."""
    rig = Rig(tmp_path, gh_rc=1)
    rig.write_log(row(rig.action, "PASS"))
    assert rig.send() == 1
    assert len(rig.calls()) == 1
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False


def test_send_refuses_inside_an_agent_session(rig: Rig) -> None:
    """C2."""
    rig.write_log(row(rig.action, "PASS"))
    before = rig.log.read_bytes()
    assert rig.send(session=lambda: "claude-code") == 2
    assert rig.calls() == [] and rig.log.read_bytes() == before


def test_the_send_command_refuses_inside_an_agent_session(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    assert cwcli.main(["--config", str(rig.config_path), "send", str(rig.meta)], session=lambda: "goose") == 2
    assert rig.calls() == []


def test_send_refuses_without_a_terminal(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    assert rig.send(isatty=lambda: False) == 2
    assert rig.calls() == []


def test_send_refuses_unless_the_operator_types_send(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    before = rig.log.read_bytes()
    assert rig.send(ask=lambda _p: "send") == 2
    assert rig.calls() == [] and rig.log.read_bytes() == before   # the clearance is unspent


def test_send_refuses_without_a_pass(rig: Rig) -> None:
    assert rig.send() == 2
    assert rig.calls() == []


def test_send_refuses_a_pass_for_another_body(rig: Rig) -> None:
    rig.write_log(row("collab-send:" + "0" * 64, "PASS"))
    assert rig.send() == 2


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_send_refuses_a_pass_that_names_a_suffixed_id(rig: Rig) -> None:
    """The PASS must name exactly ``collab-send:<sha256>``."""
    rig.write_log(row(f"{rig.action}-extra", "PASS"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is True   # the gate's family match
    before = rig.log.read_bytes()
    assert rig.send() == 2
    assert rig.calls() == [] and rig.log.read_bytes() == before


def test_send_refuses_an_edited_body(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    body = rig.meta.with_suffix(".body")
    os.chmod(body, 0o600)
    body.write_text(BODY + " edited")
    assert rig.send() == 2
    assert rig.calls() == []


def test_send_refuses_a_gh_that_fails_its_pin_before_spending(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    rig.cfg["backends"]["gh"]["sha256"] = "0" * 64
    assert rig.send() == 2
    assert rig.calls() == []
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is True   # unspent


def test_send_refuses_a_writable_config_file(rig: Rig) -> None:
    rig.write_log(row(rig.action, "PASS"))
    os.chmod(rig.config_path, 0o666)
    assert rig.send() == 2


@pytest.mark.parametrize("late", [
    [row("{action}", "HALT")],
    # Only the send's own exact-id check catches this one: the shared gate lets the exact retraction of the send's id
    # clear the suffixed HALT (#596), and the newer PASS survives its void check.
    [row("{action}:followup", "HALT"), row("{action}", "HALT-RETRACTED"), row("{action}", "PASS")],
])
def test_a_halt_recorded_while_the_operator_reads_refuses_the_spend(rig: Rig, late: list[dict[str, str]]) -> None:
    rig.write_log(row(rig.action, "PASS"))

    def ask(_prompt: str) -> str:
        rig.append(*({k: v.format(action=rig.action) for k, v in r.items()} for r in late))
        return "SEND"
    assert rig.send(ask=ask) == 2
    assert rig.calls() == []


# ----------------------------------------------------------------------------------------- HALT (C5, IM open item 1)
def test_a_halt_on_bare_collab_send_blocks_every_send(rig: Rig) -> None:
    """C5: a HALT on the family blocks every send, and retracting ``collab-send:<sha>`` doesn't clear it."""
    rig.write_log(row(rig.action, "PASS"), row("collab-send", "HALT"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False
    assert security_gate.check_clearance(rig.gov, action="collab-send:" + "f" * 64)[0] is False
    assert rig.send() == 2
    rig.append(row(rig.action, "HALT-RETRACTED"), row(rig.action, "PASS"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False
    with pytest.raises(cws.SendRefused):
        cws.check_send_clearance(rig.gov, rig.action)
    assert rig.send() == 2
    assert rig.calls() == []


def test_retracting_the_family_halt_by_its_own_id_clears_it(rig: Rig) -> None:
    """Negative control for the test above: the exact retraction, then a new PASS, sends."""
    rig.write_log(row("collab-send", "HALT"), row("collab-send", "HALT-RETRACTED"), row(rig.action, "PASS"))
    cws.check_send_clearance(rig.gov, rig.action)
    assert rig.send() == 0


def test_a_retraction_clears_only_its_own_exact_id_never_a_suffixed_one(rig: Rig) -> None:
    """IM open item 1: a HALT on a suffixed id is not cleared by retracting the send's own id.

    The shared gate lets an exact retraction of the gate action clear its suffixed family (#596), so this is the
    send's own stricter check, made with ``decision_log._open_halt_for`` under the HALT's id.
    """
    suffixed = f"{rig.action}:followup"
    rig.write_log(row(suffixed, "HALT"), row(rig.action, "HALT-RETRACTED"), row(rig.action, "PASS"))
    with pytest.raises(cws.SendRefused, match="only a HALT-RETRACTED of exactly"):
        cws.check_send_clearance(rig.gov, rig.action)
    assert rig.send() == 2
    rig.append(row(suffixed, "HALT-RETRACTED"), row(rig.action, "PASS"))   # its own id clears it
    cws.check_send_clearance(rig.gov, rig.action)


def test_a_suffixed_retraction_does_not_clear_the_sends_halt(rig: Rig) -> None:
    """IM open item 1, the other way: retracting ``collab-send:<sha>-x`` leaves a HALT on ``collab-send:<sha>``."""
    rig.write_log(row(rig.action, "HALT"), row(f"{rig.action}-x", "HALT-RETRACTED"), row(rig.action, "PASS"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False
    with pytest.raises(cws.SendRefused):
        cws.check_send_clearance(rig.gov, rig.action)
    rig.append(row(rig.action, "HALT-RETRACTED"), row(rig.action, "PASS"))
    cws.check_send_clearance(rig.gov, rig.action)


def test_a_halt_on_another_body_does_not_block_this_one(rig: Rig) -> None:
    rig.write_log(row("collab-send:" + "e" * 64, "HALT"), row(rig.action, "PASS"))
    cws.check_send_clearance(rig.gov, rig.action)


# ------------------------------------------------------------------------------------------------------------ send.sh
def _wrapper(tmp_path: Path) -> tuple[Path, Path]:
    record = tmp_path / "py-record.txt"
    fake_python = tmp_path / "fake-python"
    fake_python.write_text(f"#!/bin/sh\n{{ env; echo ARGS \"$@\"; }} > '{record}'\n")
    os.chmod(fake_python, 0o755)
    script = tmp_path / "send.sh"
    script.write_text(TEMPLATE.read_text().replace("@@PYTHON@@", str(fake_python))
                      .replace("@@CONFIG@@", "/opt/example/collab-watch/config.json"))
    os.chmod(script, 0o755)
    return script, record


def test_send_sh_refuses_without_a_terminal(tmp_path: Path) -> None:
    script, record = _wrapper(tmp_path)
    proc = subprocess.run([str(script), "/opt/example/d.json"], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, check=False)
    assert proc.returncode == 2 and "terminal" in proc.stderr
    assert not record.exists()


def test_send_sh_execs_the_pinned_verb_with_a_clean_environment(tmp_path: Path) -> None:
    script, record = _wrapper(tmp_path)
    try:
        master, slave = pty.openpty()
    except OSError as exc:   # a sandbox without pty devices; CI has them
        pytest.skip(f"no pty: {exc}")
    try:
        env = dict(os.environ, SOME_SECRET="x", PYTHONPATH="/opt/example/evil", GH_DEBUG="api")
        proc = subprocess.run([str(script), "/opt/example/d.json"], stdin=slave, stdout=slave,
                              stderr=subprocess.PIPE, env=env, check=False, timeout=30)
    finally:
        os.close(slave)
        os.close(master)
    assert proc.returncode == 0, proc.stderr
    text = record.read_text()
    assert "ARGS -I -m agentteams.collab_watch --config /opt/example/collab-watch/config.json send " \
           "/opt/example/d.json" in text
    for leaked in ("SOME_SECRET", "PYTHONPATH", "GH_DEBUG", "CLAUDECODE"):
        assert f"{leaked}=" not in text
    assert "PATH=/usr/bin:/bin" in text
