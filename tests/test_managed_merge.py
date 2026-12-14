"""The actor-bound managed-repository merge authorization and ``agentteams --verify-managed-merge`` (#602, phase 1).

The design and its seven ``@security`` conditions are in ``tmp/by-week/2026-W47/managed-merge-602.plan.md``. The file
is really Ed25519-signed with a throwaway key; decision rows (the lineage parent, the managed team's PASS) verify
through the stub. ``gh`` is a fake answering from fields, so each condition is exercised on its own, and the
workflow environment and the checkout's ``HEAD`` are passed in. Negative control: a fully valid fixture exits 0.
"""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from tests._trust_root_helpers import commit_main

from agentteams.cli import decision_log as dl
from agentteams.cli import dev_merge as dm
from agentteams.cli import managed_merge as mm
from tests._sandbox_gate_helpers import _COLUMNS, _baseline_row, _keypair, _log, _retraction, _row, _stub_sig

pytest.importorskip("cryptography")

_REPO = "acme/managed"
_TEAM = "managed"
_MGMT = "infra"
_BRANCH = "dev"
_ROOT_ROW = "managed-merge-root"
_HEAD = "a" * 40
_BASE = "b" * 40
_TIP = "c" * 40
_DISPATCH = "im-dispatch[bot]"
_LOG_REL = ".github/agents/references/security-decisions.log.csv"


@pytest.fixture(autouse=True)
def _decisions_verify(stub_ed25519):
    """Decision rows verify by the stub; the authorization file itself is really Ed25519-signed."""


def _iso(delta: timedelta) -> str:
    return (datetime.now(UTC) + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def _project(tmp_path: Path, *, governed: bool = True, signed_log: bool = True) -> tuple[Path, Path, str]:
    root = tmp_path / "proj"
    team = root / ".github" / "agents"
    (team / "references" / "authorized-verify-keys").mkdir(parents=True)
    private, public = _keypair()
    (team / "references" / "authorized-verify-keys" / "op-2026.pub.pem").write_text(public)
    (team / "references" / "agent-privilege.json").write_text(json.dumps({"enforce_decision_signing": governed}))
    cols = [*_COLUMNS, "expires_at"] if signed_log else [c for c in _COLUMNS if c != "signature"] + ["expires_at"]
    log = team / "references" / "security-decisions.log.csv"
    log.write_text(",".join(cols) + "\n" + ",".join(_baseline_row().get(c, "") for c in cols) + "\n")
    _log(team, _row(_ROOT_ROW))
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root, team, private


def _doc(private: str, *, sequence: int = 1, derives_from: str = _ROOT_ROW, release_only: bool = False,
         branches=(_BRANCH,), **over) -> dict:
    from agentteams.cli import signed_ledger as sl

    doc = {"version": mm.FORMAT_VERSION, "scope": mm.SCOPE, "purpose": mm.PURPOSE,
           "actors": {"team": f"team:{_MGMT}", "tier1": "im-agent[bot]", "dispatch": _DISPATCH},
           "workspaces": [{"repo": f"repo:{_REPO}", "team": f"team:{_TEAM}"}],
           "branches": {f"repo:{_REPO}": list(branches)},
           "release_only": [f"repo:{_REPO}"] if release_only else [],
           "release_files": ["pyproject.toml", "CHANGELOG.md"] if release_only else [],
           "required_checks": ["test"],
           "post_merge_workflows": [{"path": ".github/workflows/ci.yml", "sha256": "d" * 64}],
           "sequence": sequence, "key_id": "op-2026", "derives_from": derives_from}
    doc.update(over)
    doc["signature"] = sl.ed25519_sign(private, mm.signed_values(doc))
    return doc


def _write(root: Path, doc: dict) -> Path:
    path = root / mm.AUTH_FILE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2))
    commit_main(root)
    return path


def _load(root: Path, team: Path, **kw) -> mm.ManagedAuth:
    return mm.load_authorization(root, team, team_id=_TEAM, origin=kw.pop("origin", _REPO), **kw)


def _pass(team: Path, *, base: str = _BASE, scope_team: str = _TEAM, author: str = "security",
          recorded: timedelta = -timedelta(hours=1), lifetime: timedelta = timedelta(hours=2),
          verdict: str = "PASS") -> dict:
    action = mm.merge_action_id(_REPO, 7, _HEAD, base)
    row = _row(action, scope=f"{action};team:{scope_team}", relaxes="", stamp=_iso(recorded), verdict=verdict)
    row.update(requesting_agent=author, expires_at=_iso(recorded + lifetime), conditions_verified="verified")
    row["signature"] = _stub_sig(dl._decision_signature_values(row))
    _log(team, row)
    return row


# --- the authorization file ---------------------------------------------------------------------------------------

def test_a_signed_file_verifies_for_its_workspace(tmp_path) -> None:
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    result = _load(root, team)
    assert (result.problem, result.repo, result.branches, result.dispatch) == (None, _REPO, [_BRANCH], _DISPATCH)


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(signature=("0" if d["signature"][0] != "0" else "1") + d["signature"][1:]),
    lambda d: d["actors"].update(dispatch="someone-else"),
    lambda d: d["branches"][f"repo:{_REPO}"].append("main"),
    lambda d: d["release_only"].append(f"repo:{_REPO}") or d["release_files"].append("VERSION"),
    lambda d: d.update(required_checks=["lint"]),
    lambda d: d["post_merge_workflows"][0].update(sha256="e" * 64),
    lambda d: d.update(sequence=2),
])
def test_a_tampered_file_does_not_verify(tmp_path, mutate) -> None:
    root, team, private = _project(tmp_path)
    doc = _doc(private)
    mutate(doc)
    _write(root, doc)
    assert "does not verify" in _load(root, team).problem


def test_an_unsigned_file_is_refused(tmp_path) -> None:
    root, team, private = _project(tmp_path)
    _write(root, {k: v for k, v in _doc(private).items() if k != "signature"})
    assert "not signed" in _load(root, team).problem


@pytest.mark.parametrize("over, why", [
    ({"actors": {"team": f"team:{_MGMT}", "tier1": "same", "dispatch": "SAME"}}, "distinct"),
    ({"workspaces": [{"repo": f"repo:{_REPO}", "team": f"team:{_MGMT}"}]}, "management team"),
    ({"branches": {f"repo:{_REPO}": ["release/1.0"]}}, "branches"),
    ({"branches": {f"repo:{_REPO}": ["HEAD"]}}, "branches"),
    ({"branches": {"repo:acme/other": [_BRANCH]}}, "branches must map"),
    ({"release_only": [f"repo:{_REPO}"], "release_files": []}, "release_files"),
    ({"release_files": ["../x"]}, "release_files"),
    ({"post_merge_workflows": [{"path": "ci.yml", "sha256": "d" * 64}]}, "post_merge_workflows"),
    ({"required_checks": []}, "required_checks"),
    ({"derives_from": "references/enforcement-integrity.json"}, "trust-root"),
    ({"extra": 1}, "unknown field"),
])
def test_malformed_files_are_refused(tmp_path, over, why) -> None:
    root, team, private = _project(tmp_path)
    with pytest.raises(mm.ManagedMergeError, match=why):
        mm.validate({**_doc(private), **over})


def test_decision_signing_off_refuses_load(tmp_path) -> None:
    root, team, private = _project(tmp_path, signed_log=False)
    _write(root, _doc(private))
    assert "decision signing is off" in _load(root, team).problem
    root, team, private = _project(tmp_path / "ungoverned", governed=False)
    _write(root, _doc(private))
    assert "decision signing is off" in _load(root, team).problem


def test_a_missing_lineage_is_refused(tmp_path) -> None:
    root, team, private = _project(tmp_path)
    _write(root, _doc(private, derives_from="never-recorded"))
    assert "derives_from" in _load(root, team).problem


@pytest.mark.parametrize("action", [mm.FAMILY, f"{mm.ACTION_FAMILY}:{_REPO}:pr-7-{_HEAD}-{_BASE}", dm.FAMILY])
@pytest.mark.parametrize("surface", [".github/agents", ".claude/agents"])
def test_a_halt_on_any_family_in_either_team_dir_ends_it(tmp_path, action, surface) -> None:
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    other = root / ".claude" / "agents"
    (other / "references").mkdir(parents=True, exist_ok=True)
    _log(root / surface, _row(action, verdict="HALT", stamp="2026-11-14"))
    assert "HALT" in _load(root, team, halt_dirs=(other,)).problem


def test_a_halt_on_the_family_can_be_retracted(tmp_path) -> None:
    """The family id is not a governance stem (the file is, as managed-merge-authorization-json), so it retracts."""
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    _log(team, _row(mm.FAMILY, verdict="HALT", stamp="2026-11-14"), _retraction(mm.FAMILY, stamp="2026-11-15"))
    assert _load(root, team).problem is None


def test_a_rolled_back_sequence_is_refused(tmp_path) -> None:
    from agentteams.cli import exception_registry as er

    root, team, private = _project(tmp_path)
    er.write_registry(team, {**er.load_registry(team), mm.HIGH_WATER_KEY: 3})
    _write(root, _doc(private, sequence=2))
    assert "rollback refused" in _load(root, team).problem
    _write(root, _doc(private, sequence=3))
    assert _load(root, team).problem is None
    assert er.load_registry(team)[mm.HIGH_WATER_KEY] == 3   # read-only: nothing recorded


def test_the_workspace_binding_is_by_signed_team_and_origin(tmp_path) -> None:
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    assert "not the signed repository" in _load(root, team, origin="acme/elsewhere").problem
    assert "not listed" in mm.load_authorization(root, team, team_id=_MGMT, origin=_REPO).problem


def test_the_file_is_a_trust_root_and_its_payload_is_domain_separated(tmp_path) -> None:
    from agentteams.carveouts import _ANCHOR_STEMS
    from agentteams.cli.action_ids import GATE_ACTIONS
    from agentteams.cli.governance_targets import target_is_governance_root

    assert target_is_governance_root(mm.AUTH_FILE_REL)
    assert not target_is_governance_root(mm.FAMILY)          # its HALT stays retractable
    assert not target_is_governance_root(mm.merge_action_id(_REPO, 3, _HEAD, _BASE))
    assert {"agentteams-managed-merge-authorization", "managed-merge-authorization-json"} <= set(_ANCHOR_STEMS)
    assert {mm.FAMILY, mm.ACTION_FAMILY} <= set(GATE_ACTIONS)
    root, team, private = _project(tmp_path)
    assert mm.signed_values(_doc(private))[0] == mm.PURPOSE not in (dm.PURPOSE, "agentteams-toolchain-group-v1")


def test_the_decision_minter_refuses_a_payload_in_the_managed_merge_domain(tmp_path, monkeypatch, capsys) -> None:
    from agentteams.cli import operator_signing as ops

    from tests._sandbox_gate_helpers import _team

    team = _team(tmp_path)
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"date": mm.PURPOSE, "action_reviewed": "cleanup-x", "verdict": "PASS",
                                "key_id": "op-2026", "author": "security"}))
    monkeypatch.setattr(ops, "_read_operator_private_key", lambda *_a: pytest.fail("the key was read"))
    assert ops.sign_decision(team, str(spec)) == 1
    assert "managed-merge-authorization purpose tag" in capsys.readouterr().err


def test_signing_refuses_inside_an_agent_session(tmp_path, monkeypatch, capsys) -> None:
    root, team, private = _project(tmp_path)
    path = _write(root, {k: v for k, v in _doc(private).items() if k != "signature"})
    monkeypatch.setenv("CLAUDECODE", "1")
    assert mm.sign_file(path, team) == 1
    assert "agent session" in capsys.readouterr().err


def test_the_operator_signs_the_file_in_place(tmp_path, monkeypatch) -> None:
    from agentteams.cli import operator_signing as ops
    from agentteams.update_lock import INVOKER_ENV_MARKERS

    for var, _who in INVOKER_ENV_MARKERS:
        monkeypatch.delenv(var, raising=False)
    root, team, private = _project(tmp_path)
    keyfile = tmp_path / "op.pem"
    keyfile.write_text(private)
    path = _write(root, {k: v for k, v in _doc(private).items() if k != "signature"})
    monkeypatch.setattr(ops, "_signing_preflight", lambda *_a, **_k: (str(keyfile), False))
    monkeypatch.setattr(ops, "_confirm", lambda *_a, **_k: True)
    assert mm.sign_file(path, team) == 0
    assert "differs from the default branch" in (_load(root, team).problem or "")  # signed, not yet merged
    commit_main(root)
    assert _load(root, team).problem is None


def test_the_file_verb_exits_1_without_a_file_that_verifies_here(tmp_path, monkeypatch) -> None:
    root, team, private = _project(tmp_path)
    assert mm.verify_command(root, team, _TEAM) == 1
    _write(root, _doc(private))
    monkeypatch.setattr(mm.tg, "workspace_repo", lambda _root: _REPO)
    assert mm.verify_command(root, team, _MGMT) == 1


def test_the_file_verb_exits_0_for_the_signed_workspace(tmp_path, monkeypatch) -> None:
    """NEGATIVE CONTROL for verify_command."""
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    monkeypatch.setattr(mm.tg, "workspace_repo", lambda _root: _REPO)
    assert mm.verify_command(root, team, _TEAM) == 0


# --- the per-merge PASS -------------------------------------------------------------------------------------------

_ACTION = mm.merge_action_id(_REPO, 7, _HEAD, _BASE)
_GOOD_ROW = {"action_reviewed": _ACTION, "verdict": "PASS", "requesting_agent": "security",
             "scope": f"{_ACTION};team:{_TEAM}", "timestamp": _iso(-timedelta(hours=1)),
             "expires_at": _iso(timedelta(hours=1))}


@pytest.mark.parametrize("row, why", [
    ({"verdict": "CONDITIONAL PASS"}, "not a PASS"),
    ({"requesting_agent": "orchestrator"}, "not the managed team"),
    ({"scope": f"{_ACTION};team:{_MGMT}"}, "managed team"),
    ({"scope": _ACTION}, "managed team"),
    ({"expires_at": ""}, "UTC offset"),
    ({"timestamp": "2026-12-01"}, "UTC offset"),
    ({"timestamp": _iso(timedelta(hours=3)), "expires_at": _iso(timedelta(hours=4))}, "future"),
    ({"timestamp": _iso(-timedelta(hours=1)), "expires_at": _iso(timedelta(hours=24))}, "within"),
    ({"timestamp": _iso(-timedelta(hours=1)), "expires_at": _iso(-timedelta(hours=2))}, "within"),
])
def test_pass_row_refusals(row, why) -> None:
    assert why in mm.check_pass_row({**_GOOD_ROW, **row}, action=_ACTION, team=_TEAM)


def test_a_good_pass_row_passes() -> None:
    """NEGATIVE CONTROL for check_pass_row."""
    assert mm.check_pass_row(dict(_GOOD_ROW), action=_ACTION, team=_TEAM) is None


# --- the verifier, end to end with a fake gh ----------------------------------------------------------------------

def _pull(**over) -> dict:
    pull = {"state": "open", "merged": False, "draft": False, "changed_files": 1,
            "base": {"ref": _BRANCH, "sha": _BASE, "repo": {"full_name": _REPO}},
            "head": {"ref": "feat/x", "sha": _HEAD, "repo": {"full_name": _REPO}}}
    pull.update(over)
    return pull


_VIEW = {"mergeStateStatus": "CLEAN", "reviewDecision": "APPROVED",
         "statusCheckRollup": [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED",
                                "conclusion": "SUCCESS"}]}
_ENV = {"GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch", "GITHUB_REPOSITORY": _REPO,
        "GITHUB_REF": "refs/heads/main", "GITHUB_ACTOR": _DISPATCH, "GITHUB_TRIGGERING_ACTOR": _DISPATCH}


class _FakeGh:
    def __init__(self, *, pull=None, files=None, tips=None, tags=(), compare=None):
        self.calls: list[list[str]] = []
        self.pull = pull or _pull()
        self.files = files if files is not None else ["src/app.py"]
        self.tips = {"main": _TIP, _BRANCH: _BASE, **(tips or {})}
        self.tags, self.compare = list(tags), compare

    def __call__(self, argv):
        self.calls.append(argv)

        def out(obj, code=0):
            return subprocess.CompletedProcess(argv, code, json.dumps(obj), "")

        if argv[:2] == ["api", f"repos/{_REPO}"]:
            return out({"default_branch": "main"})
        if argv[:2] == ["api", f"repos/{_REPO}/pulls/7"]:
            return out({**self.pull, "changed_files": len(self.files)})
        if argv[0] == "api" and argv[1].startswith(f"repos/{_REPO}/actions/runs?head_sha="):
            return out({"total_count": 1, "workflow_runs": [{"name": "CI", "status": "completed",
                                                             "conclusion": "success"}]})
        if argv[:3] == ["api", "--paginate", f"repos/{_REPO}/pulls/7/files"]:
            return subprocess.CompletedProcess(argv, 0, "\n".join(self.files) + "\n", "")
        if argv[:3] == ["api", "--paginate", f"repos/{_REPO}/tags?per_page=100"]:
            return subprocess.CompletedProcess(argv, 0, "\n".join(self.tags) + "\n", "")
        if argv[:2] == ["pr", "view"]:
            return out(_VIEW)
        if argv[:2] == ["pr", "checks"]:
            return subprocess.CompletedProcess(argv, 1, "", "no required checks reported on the 'x' branch")
        if argv[0] == "api" and argv[1].startswith(f"repos/{_REPO}/branches/"):
            return out({"commit": {"sha": self.tips[argv[1].rsplit("/", 1)[1]]}})
        if argv[0] == "api" and argv[1].startswith(f"repos/{_REPO}/compare/") and self.compare is not None:
            return out(self.compare)
        return subprocess.CompletedProcess(argv, 1, "", f"unexpected {argv}")


def _verify(root, team, gh, *, env=None, head=_TIP, halt_dirs=()) -> int:
    return mm.verify_merge(root, team, team_id=_TEAM, number=7, origin=_REPO, gh=gh,
                           env=_ENV if env is None else env, head_of=lambda _root: head, halt_dirs=halt_dirs)


def _ready(tmp_path, **doc_kw) -> tuple[Path, Path]:
    root, team, private = _project(tmp_path)
    _write(root, _doc(private, **doc_kw))
    return root, team


def test_a_fully_valid_merge_verifies_and_spends_nothing(tmp_path, capsys) -> None:
    """NEGATIVE CONTROL: every condition holds, exit 0; a retry on the same head and base verifies again."""
    root, team = _ready(tmp_path)
    _pass(team)
    log = team / "references" / "security-decisions.log.csv"
    before = log.read_bytes()
    gh = _FakeGh()
    assert _verify(root, team, gh) == 0
    assert capsys.readouterr().out.strip().splitlines()[-1] == f"head_sha={_HEAD}"
    assert log.read_bytes() == before
    assert _verify(root, team, gh) == 0
    assert not [c for c in gh.calls if c[:2] == ["pr", "merge"]]


def test_without_the_file_or_a_pass_nothing_verifies(tmp_path, capsys) -> None:
    root, team, _private = _project(tmp_path)
    assert _verify(root, team, _FakeGh()) == 2
    root, team = _ready(tmp_path / "b")
    assert _verify(root, team, _FakeGh()) == 2
    assert "no @security PASS" in capsys.readouterr().err


@pytest.mark.parametrize("pass_kw, why", [
    ({"scope_team": _MGMT}, "managed team"),
    ({"author": "orchestrator"}, "not the managed team"),
    ({"lifetime": timedelta(hours=25)}, "within"),
    ({"recorded": -timedelta(hours=3), "lifetime": timedelta(hours=1)}, "expire"),
])
def test_a_pass_the_managed_team_did_not_give_is_refused(tmp_path, capsys, pass_kw, why) -> None:
    root, team = _ready(tmp_path)
    _pass(team, **pass_kw)
    assert _verify(root, team, _FakeGh()) == 2
    assert why in capsys.readouterr().err


def test_a_pass_for_an_older_base_is_refused(tmp_path, capsys) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    assert _verify(root, team, _FakeGh(tips={_BRANCH: "f" * 40})) == 2
    assert "base branch moved" in capsys.readouterr().err


@pytest.mark.parametrize("env_over, why", [
    ({"GITHUB_ACTOR": "im-agent[bot]"}, "dispatch identity"),
    ({"GITHUB_TRIGGERING_ACTOR": "someone"}, "dispatch identity"),
    ({"GITHUB_EVENT_NAME": "push"}, "workflow_dispatch"),
    ({"GITHUB_REF": f"refs/heads/{_BRANCH}"}, "default branch"),
    ({"GITHUB_REPOSITORY": "acme/other"}, "belongs to"),
    ({"GITHUB_ACTIONS": ""}, "workflow_dispatch"),
])
def test_only_the_signed_dispatch_of_the_default_branch_verifies(tmp_path, capsys, env_over, why) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    assert _verify(root, team, _FakeGh(), env={**_ENV, **env_over}) == 2
    assert why in capsys.readouterr().err


def test_the_checkout_must_be_the_live_default_branch_tip(tmp_path, capsys) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    assert _verify(root, team, _FakeGh(), head=_HEAD) == 2
    assert "live tip" in capsys.readouterr().err


def test_an_unsigned_base_branch_is_refused(tmp_path, capsys) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    gh = _FakeGh(pull=_pull(base={"ref": "staging", "sha": _BASE, "repo": {"full_name": _REPO}}))
    assert _verify(root, team, gh) == 2
    assert "not a signed branch" in capsys.readouterr().err


@pytest.mark.parametrize("files", [[".github/workflows/ci.yml"], [mm.AUTH_FILE_REL], [_LOG_REL]])
def test_governance_paths_are_refused(tmp_path, files) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    assert _verify(root, team, _FakeGh(files=["src/a.py", *files])) == 2


@pytest.mark.parametrize("surface", [".github/agents", ".claude/agents"])
def test_a_halt_on_the_merge_in_either_team_dir_refuses_the_verifier(tmp_path, surface) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    other = root / ".claude" / "agents"
    (other / "references").mkdir(parents=True, exist_ok=True)
    _log(root / surface, _row(_ACTION, verdict="HALT", stamp="2026-11-14"))
    assert _verify(root, team, _FakeGh(), halt_dirs=(other,)) == 2


# --- the default branch of a release-only repository (W47 condition 6) ----------------------------------------------

def _to_main(**over) -> dict:
    return _pull(base={"ref": "main", "sha": _TIP, "repo": {"full_name": _REPO}}, **over)


def test_the_default_branch_needs_a_signed_release_only_repository(tmp_path, capsys) -> None:
    root, team = _ready(tmp_path, branches=(_BRANCH, "main"))
    _pass(team, base=_TIP)
    assert _verify(root, team, _FakeGh(pull=_to_main())) == 2
    assert "not signed as release-only" in capsys.readouterr().err


def test_a_release_only_default_branch_merge_verifies(tmp_path) -> None:
    """NEGATIVE CONTROL for condition 6, including a PASS whose base is behind the tip by the log row alone."""
    root, team = _ready(tmp_path, branches=(_BRANCH, "main"), release_only=True)
    _pass(team, base=_TIP)
    assert _verify(root, team, _FakeGh(pull=_to_main())) == 0
    _pass(team, base=_BASE)
    log_only = {"status": "ahead", "behind_by": 0, "files": [{"filename": _LOG_REL}]}
    assert _verify(root, team, _FakeGh(pull=_to_main(), compare=log_only)) == 0
    other = {"status": "ahead", "behind_by": 0, "files": [{"filename": _LOG_REL}, {"filename": "src/x.py"}]}
    assert _verify(root, team, _FakeGh(pull=_to_main(), compare=other)) == 2


@pytest.mark.parametrize("gh_kw, why", [
    ({"pull": _to_main(head={"ref": "release/1.4", "sha": _HEAD, "repo": {"full_name": _REPO}})}, "release branch"),
    ({"pull": _to_main(head={"ref": "chore/release-1.4", "sha": _HEAD, "repo": {"full_name": _REPO}})},
     "release branch"),
    ({"pull": _to_main(), "files": ["src/a.py", "CHANGELOG.md"]}, "release file"),
    ({"pull": _to_main(), "files": ["./pyproject.toml"]}, "release file"),
    ({"pull": _to_main(), "tags": ["9" * 40, _HEAD]}, "tagged"),
])
def test_release_mechanics_never_merge_into_a_release_only_default_branch(tmp_path, capsys, gh_kw, why) -> None:
    root, team = _ready(tmp_path, branches=(_BRANCH, "main"), release_only=True)
    _pass(team, base=_TIP)
    assert _verify(root, team, _FakeGh(**gh_kw)) == 2
    assert why in capsys.readouterr().err


# --- the CLI ------------------------------------------------------------------------------------------------------

def test_the_flags_parse_and_pr_must_be_an_integer() -> None:
    from agentteams.cli.parser import _build_parser

    parser = _build_parser()
    args = parser.parse_args(["--verify-managed-merge", "--pr", "7"])
    assert (args.verify_managed_merge, args.pr) == (True, 7)
    with pytest.raises(SystemExit):
        parser.parse_args(["--verify-managed-merge", "--pr", "7; echo pwned"])
    assert parser.parse_args(["--sign-managed-merge-authorization", "f.json"]).sign_managed_merge_authorization
    assert parser.parse_args(["--verify-managed-merge-authorization"]).verify_managed_merge_authorization


def test_the_new_modules_are_integrity_pinned() -> None:
    from agentteams.cli import operator_signing as ops
    from agentteams.integrity import ENFORCEMENT_MODULES

    for name in ("managed_merge", "managed_merge_commands", "merge_authorization_switch", "signed_authorization"):
        assert f"agentteams/cli/{name}.py" in ENFORCEMENT_MODULES
    for name in ("managed_merge", "signed_authorization"):   # imported by --sign-decision before the key read
        assert f"agentteams/cli/{name}.py" in ops.SIGNING_CLOSURE


# --- review fixes: governance spellings (S1) ------------------------------------------------------------------------

@pytest.mark.parametrize("target", [".agentteams/managed-merge-authorization*", ".agentteams/managed-merge-authorization",
                                    ".agentteams/managed-merge-authorization.json",
                                    ".AgentTeams/Managed-Merge-Authorization*", ".agentteams/MANAGED_MERGE_AUTHORIZATION",
                                    "elsewhere/managed-merge-authorization.json"])
def test_every_spelling_of_the_file_is_a_governance_root(target) -> None:
    from agentteams.carveouts import _ANCHOR_STEMS
    from agentteams.cli.governance_targets import GOVERNANCE_TARGET_STEMS, canon_path, target_is_governance_root

    assert target_is_governance_root(target)
    assert set(_ANCHOR_STEMS) >= {s for s in GOVERNANCE_TARGET_STEMS if "managed-merge" in s}
    assert any(stem in canon_path(target) for stem in _ANCHOR_STEMS)


@pytest.mark.parametrize("halt_id", [mm.FAMILY, f"{mm.FAMILY}:x"])
def test_a_halt_family_id_is_not_a_root_and_its_halt_can_be_retracted(tmp_path, halt_id) -> None:
    from agentteams.cli.governance_targets import target_is_governance_root

    assert not target_is_governance_root(halt_id)
    root, team, private = _project(tmp_path)
    _write(root, _doc(private))
    _log(team, _row(halt_id, verdict="HALT", stamp="2026-11-14"))
    assert "HALT" in _load(root, team).problem
    _log(team, _retraction(halt_id, stamp="2026-11-15"))
    assert _load(root, team).problem is None


# --- review fixes: the base check (S2) ------------------------------------------------------------------------------

def _cmp(**over) -> dict:
    return {"status": "ahead", "behind_by": 0, "files": [{"filename": _LOG_REL}], **over}


@pytest.mark.parametrize("compare", [
    _cmp(files=[{"filename": _LOG_REL, "previous_filename": "src/x.py"}]),      # a rename into the log
    _cmp(files=[{"filename": "src/x.py", "previous_filename": _LOG_REL}]),      # a rename out of the log
    _cmp(behind_by=1),
    _cmp(status="diverged"),
    _cmp(files=[{"filename": _LOG_REL}] * 300),
    {"status": "ahead", "behind_by": 0},                                         # no files key
    _cmp(files=[]),
    _cmp(files="nope"),
])
def test_check_base_refuses_anything_but_a_log_only_advance(compare) -> None:
    gh = _FakeGh(compare=compare)
    assert mm._check_base(gh, _REPO, _BASE, _TIP, default=True, log_rel=_LOG_REL)


def test_check_base_refuses_any_move_of_a_non_default_base() -> None:
    gh = _FakeGh(compare=_cmp())
    assert mm._check_base(gh, _REPO, _BASE, _TIP, default=False, log_rel=_LOG_REL)


def test_check_base_accepts_the_tip_or_a_log_only_advance() -> None:
    """NEGATIVE CONTROL for _check_base."""
    assert mm._check_base(_FakeGh(), _REPO, _TIP, _TIP, default=False, log_rel=_LOG_REL) is None
    assert mm._check_base(_FakeGh(compare=_cmp()), _REPO, _BASE, _TIP, default=True, log_rel=_LOG_REL) is None


def test_check_release_passes_an_ordinary_head() -> None:
    """NEGATIVE CONTROL for _check_release."""
    assert mm._check_release(_FakeGh(tags=["9" * 40]), _REPO, _to_main(), ["src/a.py"], ["CHANGELOG.md"]) is None


def test_check_actions_env_accepts_the_signed_dispatch() -> None:
    """NEGATIVE CONTROL for check_actions_env."""
    assert mm.check_actions_env(_ENV, repo=_REPO, default_branch="main", dispatch=_DISPATCH) is None


# --- review fixes: the other refusals (M4, L1, L4) ------------------------------------------------------------------

def test_a_retracted_halt_voids_an_older_pass(tmp_path, capsys) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    _log(team, _row(mm.FAMILY, verdict="HALT", stamp="2026-11-14"), _retraction(mm.FAMILY, stamp="2026-11-15"))
    assert _verify(root, team, _FakeGh()) == 2
    assert "#616" in capsys.readouterr().err
    # negative control: a PASS recorded after the retraction verifies (a later timestamp: an identical row would be a
    # repeated decision row, which the gate refuses)
    _pass(team, recorded=-timedelta(minutes=30))
    assert _verify(root, team, _FakeGh()) == 0


class _Failing(_FakeGh):
    def __init__(self, fail: str, **kw):
        super().__init__(**kw)
        self.fail = fail

    def __call__(self, argv):
        if any(self.fail in a for a in argv):
            self.calls.append(argv)
            return subprocess.CompletedProcess(argv, 1, "", "HTTP 502")
        return super().__call__(argv)


@pytest.mark.parametrize("fail, doc_kw, pull", [
    ("/branches/main", {}, None),
    ("/branches/dev", {}, None),
    ("/tags", {"branches": (_BRANCH, "main"), "release_only": True}, _to_main()),
    ("/compare/", {"branches": (_BRANCH, "main"), "release_only": True}, _to_main()),
])
def test_a_gh_failure_is_an_error_not_a_pass(tmp_path, fail, doc_kw, pull) -> None:
    root, team = _ready(tmp_path, **doc_kw)
    _pass(team, base=_BASE)
    assert _verify(root, team, _Failing(fail, pull=pull, compare=_cmp())) == 1


@pytest.mark.parametrize("number", [0, -1, True])
def test_a_bad_pull_request_number_is_an_error(tmp_path, number) -> None:
    root, team = _ready(tmp_path)
    assert mm.verify_merge(root, team, team_id=_TEAM, number=number, origin=_REPO, gh=_FakeGh(), env=_ENV,
                           head_of=lambda _r: _TIP) == 1


@pytest.mark.parametrize("ns", [{"verify_managed_merge": True, "pr": None}, {"verify_managed_merge": False, "pr": 7}])
def test_pr_and_the_verify_verb_go_together(ns, capsys) -> None:
    import argparse

    from agentteams.cli.managed_merge_commands import run_managed_merge

    assert run_managed_merge(argparse.Namespace(**ns)) == 1
    assert "go together" in capsys.readouterr().err


def test_pr_alone_is_refused_by_the_cli(capsys) -> None:
    from agentteams.cli.app import main

    assert main(["--pr", "7"]) == 1
    assert "go together" in capsys.readouterr().err


def test_a_missing_ed25519_backend_is_an_error(tmp_path, monkeypatch) -> None:
    root, team = _ready(tmp_path)
    _pass(team)
    monkeypatch.setattr(mm.tg, "backend_available", lambda: False)
    assert _load(root, team).env is True
    assert _verify(root, team, _FakeGh()) == 1


@pytest.mark.parametrize("over, why", [
    ({"actors": {"team": f"team:{_MGMT}", "tier1": "bad login!", "dispatch": _DISPATCH}}, "actors"),
    ({"workspaces": [{"repo": f"repo:{_REPO}", "team": f"team:{_TEAM}"},
                     {"repo": f"repo:{_REPO.upper()}", "team": "team:other"}]}, "listed once"),
    ({"post_merge_workflows": [{"path": ".github/workflows/ci.yml", "sha256": "d" * 64},
                               {"path": ".github/workflows/ci.yml", "sha256": "e" * 64}]}, "twice"),
    ({"sequence": 0}, "sequence"),
    ({"sequence": True}, "sequence"),
    ({"key_id": "../op"}, "key_id"),
    ({"version": 2}, "version"),
    ({"scope": "integration-pr-merge"}, "version"),
    ({"purpose": dm.PURPOSE}, "version"),
    ({"release_only": ["repo:acme/other"], "release_files": ["VERSION"]}, "release_only"),
])
def test_each_validate_refusal(tmp_path, over, why) -> None:
    root, team, private = _project(tmp_path)
    with pytest.raises(mm.ManagedMergeError, match=why):
        mm.validate({**_doc(private), **over})


def test_the_errors_share_a_neutral_base_not_dev_merges() -> None:
    from agentteams.cli.signed_authorization import SignedAuthorizationError

    assert issubclass(mm.ManagedMergeError, SignedAuthorizationError)
    assert issubclass(dm.DevMergeError, SignedAuthorizationError)
    assert not issubclass(mm.ManagedMergeError, dm.DevMergeError)
