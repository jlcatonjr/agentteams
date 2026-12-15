"""``--migrate-decision-log``: a legacy team decisions log gains the signing columns and padded rows.

Pins plan ``decision-log-migration`` Revision 1: the header becomes a superset (legacy columns in
place, the missing ``SIGNED_DECISION_COLUMNS`` appended, never ``prev_digest``) that still classifies;
each data line keeps its bytes as a prefix (short rows padded with empty cells,
signed payloads unchanged); the run is backed up, idempotent and refuses malformed headers and
laundering rows; the revocation of live unsigned authorizing rows is listed and needs ``--yes``; and
afterwards a signed row appends while the gate reads the legacy rows as unsigned.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import build_team
from agentteams.cli import decision_log_migrate as dlm
from agentteams.cli.decision_log import (
    SIGNED_DECISION_COLUMNS,
    _read_decision_rows,
    _security_decision_schema_kind,
    append_signed_decision_row,
    sign_decision_row,
)
from agentteams.cli.parser import _build_parser
from agentteams.cli.parser_validate import _validate_option_combinations
from agentteams.cli.security_gate import check_clearance

_KEY = "decision-log-migrate-test-key-0123"
_LEGACY = "timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,consumed"
_ROWS = [
    "2026-05-21T00:00:00Z,security,prune,PASS,,verified,no",                          # line 2: revoked
    '2026-05-22T00:00:00Z,security,overwrite,PASS,"a, quoted ""cond""",verified,yes',  # line 3: consumed
    "2026-05-23T00:00:00Z,security,restore-backup,HALT,,,",                            # line 4: restrictive
    "2026-05-24T00:00:00Z,security,restore-backup,HALT-RETRACTED,why,verified,yes",    # line 5: revoked
    "2026-05-25T00:00:00Z ,security,stale-remediate,CONDITIONAL PASS,x,pending,",      # line 6: revoked
]


def _legacy_bytes(ending: str = "\n") -> bytes:
    return (ending.join([_LEGACY, *_ROWS]) + ending).encode("utf-8")


def _team(tmp_path: Path, data: bytes) -> Path:
    """A Claude team dir whose decisions log holds exactly *data*."""
    out = tmp_path / "proj" / ".claude" / "agents"
    (out / "references").mkdir(parents=True)
    (out / dlm.DECISION_LOG_REL).write_bytes(data)
    return out


def _run(out: Path, *extra: str) -> int:
    return build_team.main(["--migrate-decision-log", "--framework", "claude", "--output", str(out), *extra])


def _log(out: Path) -> bytes:
    return (out / dlm.DECISION_LOG_REL).read_bytes()


def _backups(out: Path) -> list[Path]:
    root = out / ".agentteams-backups"
    return sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []  # not the root's .gitignore


@pytest.fixture(autouse=True)
def _no_signing_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AGENTTEAMS_DECISION_SIGNING_KEY", raising=False)


# --- the header ----------------------------------------------------------------------------------


def test_header_is_a_superset_that_still_classifies(tmp_path: Path) -> None:
    out = _team(tmp_path, _legacy_bytes())
    assert _run(out, "--yes") == 0
    header = _log(out).split(b"\n", 1)[0].decode()
    columns = header.split(",")
    legacy = _LEGACY.split(",")
    assert columns[: len(legacy)] == legacy                       # legacy columns kept in place
    assert columns[len(legacy):] == dlm.missing_signing_columns(legacy)
    assert set(SIGNED_DECISION_COLUMNS) - {"prev_digest"} <= set(columns)
    assert "prev_digest" not in columns                           # chaining stays opt-in
    assert {"signature", "sig_scheme", "key_id", "derives_from"} <= set(columns)
    assert _security_decision_schema_kind(columns) == "legacy"
    read = _read_decision_rows(out)
    assert read is not None and len(read[0]) == len(_ROWS)
    assert all(row[c] == "" for row in read[0] for c in dlm.missing_signing_columns(legacy))


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_data_lines_keep_their_bytes_as_a_prefix(tmp_path: Path, ending: str) -> None:
    before = _legacy_bytes(ending)
    out = _team(tmp_path, before)
    assert _run(out, "--yes") == 0
    after = _log(out)
    old_header, old_rest = before.split(ending.encode(), 1)
    new_header, new_rest = after.split(ending.encode(), 1)
    # Each data line keeps its bytes as a prefix; padding appends only empty cells (399/406).
    old_lines, new_lines = old_rest.split(ending.encode()), new_rest.split(ending.encode())
    assert len(old_lines) == len(new_lines)
    for old, new in zip(old_lines, new_lines):
        assert new.startswith(old) and set(new[len(old):]) <= {ord(",")}
    assert new_header.startswith(old_header + b",")
    assert b"\r" not in new_header


def test_second_run_is_a_no_op(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _team(tmp_path, _legacy_bytes())
    assert _run(out, "--yes") == 0
    once, backups = _log(out), _backups(out)
    capsys.readouterr()
    assert _run(out, "--yes") == 0
    assert _log(out) == once and _backups(out) == backups
    assert "already current" in capsys.readouterr().out


def test_backup_holds_the_original_log(tmp_path: Path) -> None:
    before = _legacy_bytes()
    out = _team(tmp_path, before)
    assert _run(out, "--yes") == 0
    [backup] = _backups(out)
    assert (backup / dlm.DECISION_LOG_REL).read_bytes() == before


# --- the revocation ------------------------------------------------------------------------------


def test_dry_run_lists_revoked_rows_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _legacy_bytes()
    out = _team(tmp_path, before)
    assert _run(out, "--dry-run") == 0
    text = capsys.readouterr().out
    assert "line 2: PASS prune" in text
    assert "line 5: HALT-RETRACTED restore-backup" in text
    assert "line 6: CONDITIONAL PASS stale-remediate" in text
    assert "overwrite" not in text            # consumed
    assert "line 4" not in text               # a HALT restricts; it is not revoked
    assert _log(out) == before and _backups(out) == []


def test_dry_run_json_report(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = _team(tmp_path, _legacy_bytes())
    capsys.readouterr()
    assert _run(out, "--dry-run", "--json") == 0
    report = json.loads(capsys.readouterr().out)
    assert report["mode"] == "migrate-decision-log" and report["current"] is False
    assert [(r["line"], r["action"]) for r in report["revoked"]] == [
        (2, "prune"), (5, "restore-backup"), (6, "stale-remediate")]
    assert report["header_after"] == _LEGACY.split(",") + report["added_columns"]


def test_real_run_requires_yes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    before = _legacy_bytes()
    out = _team(tmp_path, before)
    assert _run(out) == 1
    captured = capsys.readouterr()
    assert "line 2: PASS prune" in captured.out and "--yes" in captured.err
    assert _log(out) == before and _backups(out) == []


# --- refusals ------------------------------------------------------------------------------------


@pytest.mark.parametrize("data", [
    b"",                                                    # no header
    b"foo,bar\n1,2\n",                                      # unknown schema
    b"\xef\xbb\xbf" + _legacy_bytes(),                      # byte-order mark
    (_LEGACY + ",verdict\n").encode(),                      # duplicate column
    (_LEGACY + ",\n").encode(),                             # empty column name
], ids=["empty", "unknown", "bom", "duplicate", "empty-name"])
def test_malformed_or_unknown_header_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                data: bytes) -> None:
    out = _team(tmp_path, data)
    assert _run(out, "--yes") == 1
    assert "[MIGRATE-DECISION-LOG] refused" in capsys.readouterr().err
    assert _log(out) == data and _backups(out) == []


def test_missing_log_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "proj" / ".claude" / "agents"
    out.mkdir(parents=True)
    assert _run(out, "--yes") == 1
    assert "no regular decisions log" in capsys.readouterr().err


def test_a_value_past_the_old_header_is_refused(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = (_LEGACY + "\n2026-05-21T00:00:00Z,security,prune,PASS,,verified,no,forged-sig\n").encode()
    out = _team(tmp_path, data)
    assert _run(out, "--yes") == 1
    assert "no laundering" in capsys.readouterr().err
    assert _log(out) == data and _backups(out) == []


def test_flag_exclusivity(capsys: pytest.CaptureFixture[str]) -> None:
    parser = _build_parser()
    for flag in ("--update", "--no-backup", "--adopt-orphans"):
        argv = ["--migrate-decision-log", flag] + (["--update"] if flag == "--adopt-orphans" else [])
        with pytest.raises(SystemExit):
            _validate_option_combinations(parser, parser.parse_args(argv))
        assert "--migrate-decision-log and" in capsys.readouterr().err


# --- after the migration -------------------------------------------------------------------------


def test_signed_row_appends_and_legacy_rows_read_as_unsigned(tmp_path: Path,
                                                             monkeypatch: pytest.MonkeyPatch) -> None:
    out = _team(tmp_path, _legacy_bytes())
    signed = {"date": "2026-10-13", "action_reviewed": "prune", "verdict": "PASS", "conditions": "",
              "conditions_verified": "verified", "author": "security"}
    signed["signature"] = sign_decision_row(signed, key=_KEY)

    allowed, _ = check_clearance(out, action="prune")
    assert allowed                                           # unsigned legacy PASS clears pre-migration
    with pytest.raises(RuntimeError, match="lacks signing column"):
        append_signed_decision_row(out, signed, before=None)

    assert _run(out, "--yes") == 0
    allowed, reason = check_clearance(out, action="prune")
    assert not allowed                                        # the new signature column alone revokes it
    monkeypatch.setenv("AGENTTEAMS_DECISION_SIGNING_KEY", _KEY)
    allowed, reason = check_clearance(out, action="prune")
    assert not allowed and "no signature" in reason           # the intended revocation

    append_signed_decision_row(out, signed, before=None)
    allowed, reason = check_clearance(out, action="prune")
    assert allowed, reason
    read = _read_decision_rows(out)
    assert read is not None and read[0][-1]["signature"] == signed["signature"]


# --- row padding (1.0 must-fix 399/406) ----------------------------------------------------------


def test_migrated_log_accepts_a_governance_append(tmp_path: Path) -> None:
    """Before 1.0 the migrated log's short legacy rows made governance_logs refuse every append."""
    from agentteams.governance_logs import append_row, check_log

    out = _team(tmp_path, _legacy_bytes())
    assert _run(out, "--yes") == 0
    log = out / dlm.DECISION_LOG_REL
    assert check_log(log) == []
    append_row(log, {"timestamp": "2026-10-15T00:00:00Z", "requesting_agent": "orchestrator",
                     "action_reviewed": "after-migration", "verdict": "REQUESTED"})


def test_header_current_log_with_short_rows_is_padded_then_a_no_op(tmp_path: Path) -> None:
    """A log migrated by the pre-padding tool (full header, short rows) is padded by a re-run."""
    out = _team(tmp_path, _legacy_bytes())
    plan = dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    header, rest = _legacy_bytes().split(b"\n", 1)
    unpadded = header + ("," + ",".join(plan.added_columns)).encode() + b"\n" + rest
    (out / dlm.DECISION_LOG_REL).write_bytes(unpadded)
    repad = dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    assert not repad.current and not repad.added_columns and repad.padded_lines
    assert _run(out, "--yes") == 0
    assert dlm.plan_migration(out / dlm.DECISION_LOG_REL).current


def test_a_torn_row_is_refused_not_padded(tmp_path: Path) -> None:
    torn = _legacy_bytes() + b"2026-10-15T00:00:00Z,orchestrator\n"
    out = _team(tmp_path, torn)
    with pytest.raises(dlm.DecisionLogMigrationError, match="torn or truncated"):
        dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    assert _log(out) == torn


def test_padding_keeps_every_signed_payload(tmp_path: Path) -> None:
    """Padding changes no row's signed payload, so signatures and the hash chain still verify."""
    import csv
    import io

    from agentteams.cli.decision_log import _decision_signature_payload

    out = _team(tmp_path, _legacy_bytes())
    before = [_decision_signature_payload({k: v or "" for k, v in r.items() if k})
              for r in csv.DictReader(io.StringIO(_legacy_bytes().decode()))]
    assert _run(out, "--yes") == 0
    after = [_decision_signature_payload({k: v or "" for k, v in r.items() if k})
             for r in csv.DictReader(io.StringIO(_log(out).decode()))]
    assert before == after


_MIGRATED = ("timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,signature,date,scope,"
             "evidence,author,derives_from,effect_class,effect_grants,effect_targets,effect_relaxes,effect_destructive,"
             "effect_cross_repo,effect_bulk,text_digest,expires_at,sig_scheme,key_id")


def test_a_legacy_width_row_under_a_migrated_header_is_padded(tmp_path: Path) -> None:
    """#12 (baseAgent, 1.2.2): a 7-field row whose signature sits in column 7 lacks only trailing signing columns."""
    full = "2026-11-01T00:00:00Z,security,x,PASS,,verified," + "," * 16
    data = "\n".join([_MIGRATED, full, "2026-10-25T17:36:14Z,security,y,PASS,c,yes,03b4"]) + "\n"
    out = _team(tmp_path, data.encode())
    plan = dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    assert plan.padded_lines == [3]


def test_a_torn_row_under_a_migrated_header_is_refused(tmp_path: Path) -> None:
    """The signing run of a migrated legacy header reaches back to column 3; the schema's columns set the floor."""
    data = "\n".join([_MIGRATED, "2026-10-25T17:36:14Z,security,y"]) + "\n"
    out = _team(tmp_path, data.encode())
    assert dlm.narrowest_paddable(_MIGRATED.split(",")) == 6
    with pytest.raises(dlm.DecisionLogMigrationError, match="torn or truncated"):
        dlm.plan_migration(out / dlm.DECISION_LOG_REL)


def test_a_comma_split_halt_is_neither_padded_nor_hinted(tmp_path: Path) -> None:
    """@security #12 condition 1: a legacy HALT with a comma in action_reviewed parses as 7 fields with HALT in
    conditions; padding it would make the log readable and the HALT unseen."""
    from agentteams import governance_logs as gl

    split = "2026-10-25T17:36:14Z,security,merge x, then y,HALT,,"
    data = "\n".join([_MIGRATED, split]) + "\n"
    out = _team(tmp_path, data.encode())
    with pytest.raises(dlm.DecisionLogMigrationError, match="verdict cell holds no verdict word|starts with a space"):
        dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    assert not any("--migrate-decision-log" in p for p in gl.check_log(out / dlm.DECISION_LOG_REL))
    assert dlm.short_row_problem(_MIGRATED.split(","), ["2026", "s", "x", "PASS", "c", "yes", " frag"])
    # a fragment that is itself a verdict word, no leading space: caught by the non-hex signature cell
    assert dlm.short_row_problem(_MIGRATED.split(","), ["2026", "s", "x", "PASS", "HALT", "cv", "sig"])
    assert dlm.short_row_problem(_MIGRATED.split(","), ["2026", "s", "x", "PASS", "c", "yes", "03b4"]) is None


def test_a_full_row_gaining_added_columns_is_not_a_short_row(tmp_path: Path) -> None:
    """#12 regression: when migration adds columns, a row that fills its own header is padded only into the
    added ones, so the short-row checks (non-hex signature, verdict word) do not apply to it."""
    header = ("timestamp,requesting_agent,action_reviewed,verdict,conditions,conditions_verified,scope,derives_from,"
              "effect_class,effect_grants,effect_targets,effect_relaxes,effect_destructive,effect_cross_repo,"
              "effect_bulk,sig_scheme,key_id,signature,consumed")
    full = "2026-10-31,security,x,PASS,,verified,x,base,,,,,,,,ed25519,op,stub" + "0" * 64 + ","
    assert len(full.split(",")) == len(header.split(","))
    out = _team(tmp_path, "\n".join([header, full]).encode() + b"\n")
    plan = dlm.plan_migration(out / dlm.DECISION_LOG_REL)
    assert plan.added_columns and plan.padded_lines == [2]
    short = "2026-10-31,security,merge x, then y,HALT,,"        # still short of its own header: still checked
    out2 = _team(tmp_path / "b", "\n".join([header, short]).encode() + b"\n")
    with pytest.raises(dlm.DecisionLogMigrationError):
        dlm.plan_migration(out2 / dlm.DECISION_LOG_REL)


def test_no_hint_for_a_header_of_no_schema() -> None:
    """@security #12 condition 3: floor 0 means no schema; nothing is paddable."""
    assert dlm.short_row_problem(["a", "b", "signature"], ["1", "2"]) is not None


def test_include_prev_digest_opt_in_adds_column_and_preserves_payloads(tmp_path: Path) -> None:
    """--include-prev-digest appends prev_digest empty without altering existing signed payloads."""
    out = _team(tmp_path, (_LEGACY + "\n2026-10-31,security,x,PASS,,verified,\n").encode())
    log = out / dlm.DECISION_LOG_REL
    # Default migration excludes prev_digest.
    default_plan = dlm.plan_migration(log)
    assert "prev_digest" not in default_plan.added_columns
    dlm.apply_migration(default_plan, out, framework="claude")
    assert dlm.plan_migration(log).current
    # Opt-in migration adds prev_digest and pads existing rows with an empty cell.
    plan = dlm.plan_migration(log, include_prev_digest=True)
    assert plan.added_columns == ["prev_digest"]
    assert plan.padded_lines == [2]
    assert plan.new_bytes is not None
    dlm.apply_migration(plan, out, framework="claude")
    assert dlm.plan_migration(log, include_prev_digest=True).current


def test_include_prev_digest_requires_migrate_decision_log() -> None:
    """Parser validation refuses --include-prev-digest without --migrate-decision-log."""
    from agentteams.cli.app import main

    with pytest.raises(SystemExit):
        main(["--include-prev-digest"])


