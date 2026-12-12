"""collab-watch's operator-only send: refusals, the clearance and HALT checks, the target grant, and send.sh.

The clearance tests run the real decision-log machinery (``security_gate``, ``decision_log``, the effect classifier
and the exception registry) on a governed team dir whose decisions log is signed; Ed25519 verification is the suite's
``stub_ed25519`` payload-hash stub. gh is a fake script that records its argv, environment and the body it read from
stdin; nothing reaches GitHub.
"""

from __future__ import annotations

import csv
import json
import os
import pty
import re
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agentteams.cli import collab_send_gate as gate
from agentteams.cli import decision_log as dl
from agentteams.cli import security_gate
from agentteams.cli.exception_registry import entries_for, load_registry, write_registry
from agentteams.collab_watch import cli as cwcli
from agentteams.collab_watch import config as cwc
from agentteams.collab_watch import drafts
from agentteams.collab_watch import send as cws
from agentteams.update_lock import INVOKER_ENV_MARKERS
from tests._collab_watch_fakes import COAUTHOR, TEAM, UP, raw_config, write_exe
from tests._sandbox_gate_helpers import _COLUMNS, _baseline_row, _log, _retraction, _row, _stub_sig, _team

TEMPLATE = Path(__file__).resolve().parents[1] / "agentteams" / "data" / "collab_watch" / "send.sh.template"
OWN = {"repo": TEAM, "kind": "issue", "number": 7}          # the team's own repository: it needs a grant too
OUTSIDE = {"repo": UP, "kind": "pull", "number": 19}        # a repository whose grant the tests record or withhold
TODAY = datetime.now(UTC).date().isoformat()              # a grant's 90-day sunset counts from its signed date
OTHER = "octo-other"
BODY = f"Hi @{COAUTHOR}: {TEAM}#7 is ready."
MARKER_NAMES = [var for var, _who in INVOKER_ENV_MARKERS]


def pass_row(action: str, **kw) -> dict[str, str]:
    """A stub-Ed25519-signed, non-relaxing PASS for a per-send clearance."""
    return _row(action, relaxes="", **kw)


def halt(action: str) -> dict[str, str]:
    return _row(action, verdict="HALT", relaxes="")


def grant_row(repo: str, *, scheme: str = "ed25519", **over: str) -> dict[str, str]:
    """The operator's per-repository target grant, signed after the cross-repo effect is set."""
    action = gate.target_action(repo)
    row = _row(action, relaxes="", scheme=scheme, stamp=TODAY) | {"effect_cross_repo": "yes"} | over
    row["signature"] = _stub_sig(dl._decision_signature_values(row)) if scheme == "ed25519" else "ab" * 32
    return row


class Rig:
    """A config, a fake pinned gh, a governed signed team dir, and a written draft."""

    def __init__(self, tmp_path: Path, *, target: dict | None = None, gh_rc: int = 0, recipients=(COAUTHOR,),
                 body: str = BODY, grant: bool = True) -> None:
        self.tmp = tmp_path
        self.record = tmp_path / "gh-record.json"
        self.gh = tmp_path / "bin" / "gh"
        self.gh.parent.mkdir(exist_ok=True)
        pin = write_exe(self.gh, "import json, os, sys\n"
                                 "body = sys.stdin.read()\n"
                                 f"rec = {str(self.record)!r}\n"
                                 "calls = json.load(open(rec)) if os.path.exists(rec) else []\n"
                                 "calls.append({'argv': sys.argv, 'env': dict(os.environ), 'body': body})\n"
                                 "json.dump(calls, open(rec, 'w'))\n"
                                 f"sys.exit({gh_rc})")
        self.gov = _team(tmp_path)
        self.raw = raw_config(backends={"gh": {"path": str(self.gh), "sha256": pin}},
                              allowed_targets=[OWN, OUTSIDE], allowed_recipients=[COAUTHOR, OTHER],
                              drafts_dir=str(tmp_path / "drafts"), governance_dir=str(self.gov))
        self.config_path = tmp_path / "config.json"
        self.config_path.write_text(json.dumps(self.raw))
        os.chmod(self.config_path, 0o600)
        self.cfg = cwc.validate_config(self.raw)
        self.meta = drafts.write_draft(self.cfg, target or OWN, list(recipients), body)
        self.action = json.loads(self.meta.read_text())["clearance_id"]
        self.log = self.gov / "references" / "security-decisions.log.csv"
        if grant:   # the operator's grant for the target repository (every repository needs one)
            self.add(grant_row((target or OWN)["repo"]))

    def add(self, *rows: dict[str, str]) -> None:
        _log(self.gov, *rows)

    def send(self, **kw) -> int:
        out: list[str] = []
        kw = {"session": lambda: None, "isatty": lambda: True, "ask": lambda _p: "SEND", "out": out.append} | kw
        return cws.send_draft(self.cfg, self.config_path, self.meta, **kw)

    def calls(self) -> list[dict]:
        return json.loads(self.record.read_text()) if self.record.exists() else []

    def log_bytes(self) -> bytes:
        return self.log.read_bytes() if self.log.exists() else b""

    def consumed(self) -> list[str]:
        with self.log.open(newline="") as fh:
            return [r["action_reviewed"] for r in csv.DictReader(fh) if (r.get("consumed") or "") == "yes"]


@pytest.fixture
def rig(tmp_path: Path, stub_ed25519) -> Rig:
    return Rig(tmp_path)


def _refused_untouched(rig: Rig, before: bytes, code: int, *, asked: bool = False, **kw) -> None:
    """Refused, nothing posted, the log unchanged, and (unless *asked*) refused before the operator was asked."""
    prompts: list[str] = []
    kw.setdefault("ask", lambda p: prompts.append(p) or "SEND")
    assert rig.send(**kw) == code == cws.REFUSED
    assert rig.calls() == [] and rig.log_bytes() == before
    assert asked or not prompts


# --------------------------------------------------------------------------------------------------------- the send
def test_a_cleared_send_posts_once_through_the_pinned_gh(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    """C3 and send-impl 3: gh by absolute path, the body on stdin, GH_PROMPT_DISABLED=1, no GH_DEBUG."""
    monkeypatch.setenv("GH_DEBUG", "api")
    monkeypatch.setenv("SOME_SECRET", "x")
    rig.add(pass_row(rig.action))
    assert rig.send() == cws.SENT
    [call] = rig.calls()
    assert call["argv"][0] == str(rig.gh.resolve())
    assert call["argv"][1:] == ["issue", "comment", "7", "--repo", TEAM, "--body-file", "-"]
    assert call["body"] == BODY
    assert call["env"]["GH_PROMPT_DISABLED"] == "1"
    assert "GH_DEBUG" not in call["env"] and "SOME_SECRET" not in call["env"]


def test_the_clearance_is_single_use(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    assert rig.send() == cws.SENT
    assert rig.send() == cws.REFUSED
    assert len(rig.calls()) == 1


def test_the_clearance_is_spent_before_gh_runs(tmp_path: Path, stub_ed25519) -> None:
    """A gh failure after the spend can't be replayed (exit 1: the comment may exist)."""
    rig = Rig(tmp_path, gh_rc=1)
    rig.add(pass_row(rig.action))
    assert rig.send() == cws.GH_FAILED
    assert len(rig.calls()) == 1
    assert rig.action in rig.consumed()


def test_a_refusal_after_the_spend_exits_3(rig: Rig) -> None:
    """H5: gh swapped after the operator confirmed: the clearance is spent, nothing is posted, exit 3."""
    rig.add(pass_row(rig.action))

    def ask(_prompt: str) -> str:
        os.chmod(rig.gh, 0o755)
        rig.gh.write_text(rig.gh.read_text() + "\n# changed\n")
        return "SEND"
    assert rig.send(ask=ask) == cws.REFUSED_SPENT
    assert rig.calls() == [] and rig.action in rig.consumed()


def test_send_refuses_inside_an_agent_session(rig: Rig) -> None:
    """C2."""
    rig.add(pass_row(rig.action))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED, session=lambda: "claude-code")


def test_the_send_command_refuses_inside_an_agent_session(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    before = rig.log_bytes()
    assert cwcli.main(["--config", str(rig.config_path), "send", str(rig.meta)], session=lambda: "goose") == 2
    assert rig.calls() == [] and rig.log_bytes() == before


def test_send_refuses_without_a_terminal(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED, isatty=lambda: False)


def test_send_refuses_unless_the_operator_types_send(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED, asked=True, ask=lambda _p: "send")


def test_send_refuses_without_a_pass(rig: Rig) -> None:
    rig.add()
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def test_send_refuses_a_pass_for_another_draft(rig: Rig) -> None:
    rig.add(pass_row("collab-send:" + "0" * 64))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_send_refuses_a_pass_that_names_a_suffixed_id(rig: Rig) -> None:
    """The PASS must name exactly ``collab-send:<digest>``."""
    rig.add(pass_row(f"{rig.action}-extra", scope=rig.action))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is True   # the gate's family match
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def test_send_refuses_an_unsigned_decisions_log(rig: Rig) -> None:
    """Send-impl 5: the governance dir comes from the unsigned config, so its log must be signed.

    The dir is ungoverned, where the shared gate alone would honour an unsigned PASS from an approved author.
    """
    (rig.gov / "references" / "agent-privilege.json").write_text('{"enforce_decision_signing": false}')
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False   # no row yet
    rig.log.parent.mkdir(parents=True, exist_ok=True)
    rig.log.write_text("timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified\n"
                       f"2026-11-30,security,{rig.action},PASS,,verified\n")
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is True   # the shared gate would allow it
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def test_send_refuses_an_edited_body(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    body = rig.meta.with_suffix(".body")
    os.chmod(body, 0o600)
    body.write_text(BODY + " edited")
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def _reissue(rig: Rig, **edit) -> None:
    """Rewrite the draft as an attacker who can edit drafts_dir would: consistent digests, a new clearance id."""
    meta = json.loads(rig.meta.read_text()) | edit
    data = rig.meta.with_suffix(".body").read_bytes()
    digest = drafts.clearance_digest(meta["target"], meta["recipients"], data)
    meta |= {"clearance_sha256": digest, "clearance_id": f"collab-send:{digest}", "body_file": f"{digest}.body"}
    (rig.meta.parent / f"{digest}.body").write_bytes(data)
    rig.meta = rig.meta.parent / f"{digest}.json"
    rig.meta.write_text(json.dumps(meta))


@pytest.mark.parametrize("edit", [{"target": {"repo": TEAM, "kind": "issue", "number": 8}},
                                  {"recipients": [OTHER]}, {"recipients": [COAUTHOR, OTHER]}])
def test_an_edited_target_or_recipient_is_refused_under_the_old_pass(tmp_path: Path, stub_ed25519, edit: dict,
                                                                     capsys: pytest.CaptureFixture[str]) -> None:
    """Send-impl 2: the clearance id covers the target and recipients, so the old PASS no longer matches.

    The edited draft passes every policy check (a plain body, allowed targets and recipients); only the clearance
    refuses it.
    """
    rig = Rig(tmp_path, body="A plain note.")
    rig.cfg["allowed_targets"].append({"repo": TEAM, "kind": "issue", "number": 8})
    rig.add(pass_row(rig.action))
    before = rig.log_bytes()
    _reissue(rig, **edit)
    assert rig.send() == cws.REFUSED
    assert "no unconsumed" in capsys.readouterr().err
    assert rig.calls() == [] and rig.log_bytes() == before


def test_a_naively_edited_target_is_refused(rig: Rig) -> None:
    """Only the target is edited (the clearance id kept), to another allowed issue in the team repository."""
    rig.cfg["allowed_targets"].append({"repo": TEAM, "kind": "issue", "number": 8})
    rig.add(pass_row(rig.action))
    meta = json.loads(rig.meta.read_text())
    os.chmod(rig.meta, 0o600)
    rig.meta.write_text(json.dumps(meta | {"target": {"repo": TEAM, "kind": "issue", "number": 8}}))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def test_send_refuses_a_gh_that_fails_its_pin_before_spending(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    rig.cfg["backends"]["gh"]["sha256"] = "0" * 64
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


def test_send_refuses_a_writable_config_file(rig: Rig) -> None:
    rig.add(pass_row(rig.action))
    os.chmod(rig.config_path, 0o666)
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)


@pytest.mark.parametrize("late", [
    ["halt:{action}"],
    # Only the send's own exact-id check catches this one: the shared gate lets the exact retraction of the send's id
    # clear the suffixed HALT (#596), and the newer PASS survives its void check.
    ["halt:{action}:followup", "retract:{action}", "pass:{action}"],
])
def test_a_halt_recorded_while_the_operator_reads_refuses_the_spend(rig: Rig, late: list[str]) -> None:
    rig.add(pass_row(rig.action))
    make = {"halt": halt, "retract": _retraction, "pass": lambda a: pass_row(a, stamp="2026-11-01")}

    def ask(_prompt: str) -> str:
        rig.add(*(make[k](a.format(action=rig.action)) for k, a in (item.split(":", 1) for item in late)))
        return "SEND"
    assert rig.send(ask=ask) == cws.REFUSED
    assert rig.calls() == [] and rig.action not in rig.consumed()


# ----------------------------------------------------------------------------------------- HALT (C5, IM open item 1)
def test_a_halt_on_bare_collab_send_blocks_every_send(rig: Rig) -> None:
    """C5: a HALT on the family blocks every send, and retracting ``collab-send:<digest>`` doesn't clear it."""
    rig.add(pass_row(rig.action), halt("collab-send"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False
    assert security_gate.check_clearance(rig.gov, action="collab-send:" + "f" * 64)[0] is False
    assert rig.send() == cws.REFUSED
    rig.add(_retraction(rig.action, stamp="2026-11-01"), pass_row(rig.action, stamp="2026-11-02"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is False
    with pytest.raises(gate.CollabGateError):
        gate.check_send(rig.gov, rig.action)
    assert rig.send() == cws.REFUSED
    assert rig.calls() == []


def test_retracting_the_family_halt_by_its_own_id_clears_it(rig: Rig) -> None:
    """Negative control for the test above: the exact retraction, then a new PASS, sends."""
    rig.add(halt("collab-send"), _retraction("collab-send", stamp="2026-11-01"),
            pass_row(rig.action, stamp="2026-11-02"))
    gate.check_send(rig.gov, rig.action)
    assert rig.send() == cws.SENT


def test_a_retraction_clears_only_its_own_exact_id_never_a_suffixed_one(rig: Rig) -> None:
    """IM open item 1: a HALT on a suffixed id is not cleared by retracting the send's own id."""
    suffixed = f"{rig.action}:followup"
    rig.add(halt(suffixed), _retraction(rig.action, stamp="2026-11-01"), pass_row(rig.action, stamp="2026-11-02"))
    assert security_gate.check_clearance(rig.gov, action=rig.action)[0] is True   # the shared gate clears it (#596)
    with pytest.raises(gate.CollabGateError, match="only a HALT-RETRACTED of exactly"):
        gate.check_send(rig.gov, rig.action)
    assert rig.send() == cws.REFUSED
    rig.add(_retraction(suffixed, stamp="2026-11-03"), pass_row(rig.action, stamp="2026-11-04"))   # its own id
    gate.check_send(rig.gov, rig.action)


def test_a_suffixed_retraction_does_not_clear_the_sends_halt(rig: Rig) -> None:
    """IM open item 1, the other way: retracting ``collab-send:<digest>-x`` leaves a HALT on the send's id."""
    rig.add(halt(rig.action), _retraction(f"{rig.action}-x", stamp="2026-11-01"),
            pass_row(rig.action, stamp="2026-11-02"))
    with pytest.raises(gate.CollabGateError):
        gate.check_send(rig.gov, rig.action)
    rig.add(_retraction(rig.action, stamp="2026-11-03"), pass_row(rig.action, stamp="2026-11-04"))
    gate.check_send(rig.gov, rig.action)


def test_a_halt_on_another_draft_does_not_block_this_one(rig: Rig) -> None:
    rig.add(halt("collab-send:" + "e" * 64), pass_row(rig.action))
    gate.check_send(rig.gov, rig.action)


# ---------------------------------------------------------------------------------- target grant (operator ruling)
@pytest.fixture
def outside(tmp_path: Path, stub_ed25519) -> Rig:
    return Rig(tmp_path, target=OUTSIDE, grant=False)


def test_a_target_is_refused_without_a_grant(outside: Rig) -> None:
    outside.add(pass_row(outside.action))
    _refused_untouched(outside, outside.log_bytes(), cws.REFUSED)


def test_a_symmetric_only_target_grant_is_refused(outside: Rig) -> None:
    """Rule 15(b): a valid HMAC grant is valid but insufficient for a cross-repository effect."""
    outside.add(grant_row(UP, scheme="hmac"), pass_row(outside.action))
    with pytest.raises(gate.CollabGateError, match="ed25519"):
        gate.authorize_target(outside.gov, UP, consume=False)
    assert outside.send() == cws.REFUSED and outside.calls() == []


def test_an_ed25519_target_grant_allows_sends_to_that_repo_and_is_signed_once(outside: Rig) -> None:
    outside.add(grant_row(UP), pass_row(outside.action))
    assert outside.send() == cws.SENT
    assert sorted(outside.consumed()) == sorted([gate.target_action(UP), outside.action])
    # A second draft to the same repository needs only its own PASS: the registered grant carries over.
    outside.meta = drafts.write_draft(outside.cfg, OUTSIDE, [COAUTHOR], "a second note")
    outside.action = json.loads(outside.meta.read_text())["clearance_id"]
    outside.add(pass_row(outside.action, stamp="2026-11-05"))
    assert outside.send() == cws.SENT
    assert len(outside.calls()) == 2


@pytest.mark.parametrize("over", [{"effect_cross_repo": ""},
                                  {"effect_cross_repo": "", "effect_relaxes": "collab-send-target:octo-org/example"},
                                  {"scope": "collab-send-target"},
                                  {"effect_grants": "collab-send-target:octo-org/example"}])
def test_a_target_grant_of_the_wrong_shape_is_refused(outside: Rig, over: dict) -> None:
    outside.add(grant_row(UP, **over))
    with pytest.raises(gate.CollabGateError):
        gate.authorize_target(outside.gov, UP, consume=False)


def test_a_halt_on_the_target_family_ends_a_grant(outside: Rig) -> None:
    outside.add(grant_row(UP), halt("collab-send-target"))
    with pytest.raises(gate.CollabGateError):
        gate.authorize_target(outside.gov, UP, consume=False)


def test_the_team_repo_needs_its_own_grant(tmp_path: Path, stub_ed25519) -> None:
    """Operator ruling 2026-11-30: no exemption for team_repo, which comes from the unsigned config."""
    rig = Rig(tmp_path, target=OWN, grant=False)
    rig.add(pass_row(rig.action))
    _refused_untouched(rig, rig.log_bytes(), cws.REFUSED)
    rig.add(grant_row(TEAM))   # with the operator's grant it sends
    assert rig.send() == cws.SENT


def test_setting_team_repo_to_the_target_does_not_skip_the_grant(outside: Rig) -> None:
    """Anything running as the operator can edit the config; pointing team_repo at the target changes nothing."""
    outside.raw["team_repo"] = UP
    outside.config_path.write_text(json.dumps(outside.raw))
    outside.cfg = cwc.validate_config(outside.raw)
    assert outside.cfg["team_repo"] == UP
    outside.add(pass_row(outside.action))
    _refused_untouched(outside, outside.log_bytes(), cws.REFUSED)


def _with_expiry_column(rig: Rig) -> Rig:
    """Start the rig's decisions log with an ``expires_at`` column, so a row's signed expiry is kept when it's added."""
    path = rig.gov / "references" / "security-decisions.log.csv"
    assert not path.exists()
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=[*_COLUMNS, "expires_at"], extrasaction="ignore")
        writer.writeheader()
        writer.writerow({c: "" for c in _COLUMNS} | _baseline_row())
    return rig


@pytest.mark.parametrize("days, expect", [(10, 10), (None, gate.TARGET_TTL_DAYS), (400, gate.TARGET_TTL_DAYS)])
def test_a_target_grant_is_registered_until_the_earlier_of_its_expiry_and_the_sunset(outside: Rig, days, expect) -> None:
    """IM-3a follow-up: a grant stands until min(the row's signed ``expires_at``, its signed date + 90 days)."""
    signed = datetime.fromisoformat(TODAY).replace(tzinfo=UTC)
    over = {} if days is None else {"expires_at": (signed + timedelta(days=days)).isoformat()}
    _with_expiry_column(outside).add(grant_row(UP, **over))
    gate.authorize_target(outside.gov, UP, consume=True, now=signed + timedelta(hours=1))
    [entry] = entries_for(outside.gov, gate.target_action(UP))
    assert datetime.fromisoformat(entry["expires"]) == signed + timedelta(days=expect)


def test_a_registered_target_grant_does_not_carry_over_past_its_rows_expiry(outside: Rig) -> None:
    """The registry's ``expires`` is unsigned, so carry-over re-reads the bound row's own ``expires_at``."""
    signed = datetime.fromisoformat(TODAY).replace(tzinfo=UTC)
    _with_expiry_column(outside).add(grant_row(UP, expires_at=(signed + timedelta(days=10)).isoformat()))
    gate.authorize_target(outside.gov, UP, consume=True, now=signed + timedelta(hours=1))
    gate.authorize_target(outside.gov, UP, consume=False, now=signed + timedelta(days=9))   # carries over
    # Stretch the unsigned registry entry past the row's expiry: only the re-read of the signed row can refuse now.
    registry = load_registry(outside.gov)
    [entry] = registry["exceptions"]
    entry["expires"] = (signed + timedelta(days=60)).isoformat()
    write_registry(outside.gov, registry)
    with pytest.raises(gate.CollabGateError, match=r"did not carry over: it is bound to a decision row that"):
        gate.authorize_target(outside.gov, UP, consume=False, now=signed + timedelta(days=11))


def test_a_target_grant_needs_a_governed_governance_dir(tmp_path: Path, stub_ed25519) -> None:
    rig = Rig(tmp_path, target=OUTSIDE)
    (rig.gov / "references" / "agent-privilege.json").write_text('{"enforce_decision_signing": false}')
    rig.add(grant_row(UP))
    with pytest.raises(gate.CollabGateError, match="not governed"):
        gate.authorize_target(rig.gov, UP, consume=False)


# ------------------------------------------------------------------------------------------------------------ send.sh
def _clean_env(**extra: str) -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in MARKER_NAMES} | extra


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


def test_send_sh_lists_exactly_the_agent_markers() -> None:
    m = re.search(r'^AGENT_MARKERS="([^"]*)"$', TEMPLATE.read_text(), re.MULTILINE)
    assert m and m.group(1).split() == MARKER_NAMES


@pytest.mark.parametrize("marker", MARKER_NAMES)
def test_send_sh_refuses_inside_an_agent_session(tmp_path: Path, marker: str) -> None:
    """Send-impl 1: env -i would strip the markers, so the wrapper refuses first (before the tty check)."""
    script, record = _wrapper(tmp_path)
    proc = subprocess.run([str(script), "/opt/example/d.json"], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env=_clean_env(**{marker: "1"}), check=False)
    assert proc.returncode == 2 and "agent session" in proc.stderr
    assert not record.exists()


def test_send_sh_refuses_without_a_terminal(tmp_path: Path) -> None:
    script, record = _wrapper(tmp_path)
    proc = subprocess.run([str(script), "/opt/example/d.json"], stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, env=_clean_env(), check=False)
    assert proc.returncode == 2 and "terminal" in proc.stderr
    assert not record.exists()


def test_send_sh_execs_the_pinned_verb_with_a_clean_environment(tmp_path: Path) -> None:
    script, record = _wrapper(tmp_path)
    try:
        master, slave = pty.openpty()
    except OSError as exc:   # a sandbox without pty devices; CI has them
        pytest.skip(f"no pty: {exc}")
    try:
        env = _clean_env(SOME_SECRET="x", PYTHONPATH="/opt/example/evil", GH_DEBUG="api")
        proc = subprocess.run([str(script), "/opt/example/d.json"], stdin=slave, stdout=slave,
                              stderr=subprocess.PIPE, env=env, check=False, timeout=30)
    finally:
        os.close(slave)
        os.close(master)
    assert proc.returncode == 0, proc.stderr
    text = record.read_text()
    assert "ARGS -I -m agentteams.collab_watch --config /opt/example/collab-watch/config.json send " \
           "/opt/example/d.json" in text
    for leaked in ("SOME_SECRET", "PYTHONPATH", "GH_DEBUG"):
        assert f"{leaked}=" not in text
    assert "PATH=/usr/bin:/bin" in text


# ------------------------------------------------------------------------------- the responder's grant (collab-respond)
RESPOND_SHA = "c" * 64


def respond_grant_row(sha: str = RESPOND_SHA) -> dict[str, str]:
    action = gate.grant_action(gate.RESPOND_KIND, f"{TEAM}:{sha}")
    row = _row(action, relaxes="", scheme="ed25519", stamp=TODAY) | {"effect_cross_repo": "yes"}
    row["signature"] = _stub_sig(dl._decision_signature_values(row))
    return row


def test_a_respond_halt_on_the_family_or_the_team_blocks_the_responder(rig: Rig) -> None:
    gate.check_respond_halts(rig.gov, TEAM)   # negative control: no HALT
    for halted in ("collab-respond", f"collab-respond:{TEAM.lower()}"):
        g = _team(rig.tmp / halted.replace("/", "_").replace(":", "_"))
        _log(g, halt(halted))
        with pytest.raises(gate.CollabGateError, match="halted"):
            gate.check_respond_halts(g, TEAM)


def test_the_responder_runs_under_its_signed_grant_and_not_another_snapshots(rig: Rig) -> None:
    rig.add(respond_grant_row())
    gate.authorize_respond(rig.gov, TEAM, RESPOND_SHA, consume=False)
    with pytest.raises(gate.CollabGateError, match="not granted"):
        gate.authorize_respond(rig.gov, TEAM, "d" * 64, consume=False)   # a reinstall needs a new grant
    with pytest.raises(gate.CollabGateError):
        gate.authorize_respond(rig.gov, TEAM, "not-a-digest", consume=False)
