"""script_census check: recurrence of families and fragments, declared exceptions, a content-keyed baseline."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from agentteams import script_census as sc
from agentteams import script_census_check as chk

pytest.importorskip("jsonschema")

CONFIG = {
    "family_rules": [{"family": "cli", "content": r"argparse\.ArgumentParser\("}],
    "fragment_rules": [{"fragment": "update-set", "pattern": r"^UPDATE \w+ SET"},
                       {"fragment": "main-guard", "pattern": r"^if __name__ == .__main__.:"}],
}


@pytest.fixture()
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    for n in range(3):
        (scripts / f"tool{n}.py").write_text(
            f"import argparse\np = argparse.ArgumentParser()  # {n}\nif __name__ == '__main__':\n    pass\n", encoding="utf-8")
    for n in range(2):
        (scripts / f"fix{n}.sql").write_text(f"UPDATE t SET a = {n};\n", encoding="utf-8")
    (scripts / "notes.py").write_text("# update the plan and SET expectations\n", encoding="utf-8")
    (tmp_path / "references").mkdir()
    (tmp_path / "references" / "script-census.json").write_text(json.dumps(CONFIG), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _rows() -> list[dict[str, str]]:
    return sc.inventory(["scripts"])[0]


def _found(rows: list[dict[str, str]] | None = None, threshold: int = 3) -> list[chk.Recurrence]:
    return chk.recurrences(rows if rows is not None else _rows(), CONFIG, threshold=threshold, max_bytes=sc.MAX_BYTES,
                           timeout=30)[0]


def test_recurrence_needs_the_threshold_of_distinct_scripts(repo: Path) -> None:
    assert [(r.id, r.count) for r in _found()] == [("family-recurrence:cli", 3), ("fragment-recurrence:main-guard", 3)]
    ids = [r.id for r in _found(threshold=2)]
    assert "fragment-recurrence:update-set" in ids  # two scripts: a recurrence only at threshold 2
    assert all(not i.endswith(":unclassified") for i in ids)


def test_identical_copies_count_once(repo: Path) -> None:
    (repo / "scripts" / "fix2.sql").write_text("UPDATE t SET a = 1;\n", encoding="utf-8")  # the bytes of fix1.sql
    found = {r.id: r for r in _found()}
    assert "fragment-recurrence:update-set" not in found
    (repo / "scripts" / "fix3.sql").write_text("UPDATE t SET a = 3;\n", encoding="utf-8")
    hit = {r.id: r for r in _found()}["fragment-recurrence:update-set"]
    assert hit.count == 3 and len(hit.paths) == 4


def test_a_baseline_is_keyed_by_content_so_a_rename_does_not_fail_it(repo: Path) -> None:
    baseline_path = repo / "references" / "census-baseline.json"
    chk.write_baseline(chk.baseline_from(_found(), {}, threshold=3), baseline_path)
    (repo / "scripts" / "tool0.py").rename(repo / "scripts" / "renamed.py")
    new, held, _, stale = chk.compare(_found(), {}, chk.load_baseline(baseline_path, threshold=3))
    assert new == [] and len(held) == 2 and stale == []
    (repo / "scripts" / "tool9.py").write_text("import argparse\nargparse.ArgumentParser()  # new\n", encoding="utf-8")
    new, held, _, _ = chk.compare(_found(), {}, chk.load_baseline(baseline_path, threshold=3))
    assert [r.id for r in new] == ["family-recurrence:cli"]  # a script the baseline has not seen


def test_a_recurrence_that_has_gone_is_reported_stale(repo: Path) -> None:
    baseline_path = repo / "b.json"
    chk.write_baseline(chk.baseline_from(_found(), {}, threshold=3), baseline_path)
    (repo / "scripts" / "tool2.py").unlink()
    new, held, _, stale = chk.compare(_found(), {}, chk.load_baseline(baseline_path, threshold=3))
    assert new == [] and held == [] and stale == ["family-recurrence:cli", "fragment-recurrence:main-guard"]


def test_a_declared_recurrence_is_listed_not_counted_and_not_baselined(repo: Path) -> None:
    path = repo / "declared.json"
    path.write_text(json.dumps({"recurrences": [
        {"signal": "fragment-recurrence", "key": "main-guard", "reason": "every script has one"}]}), encoding="utf-8")
    declared = chk.load_declared(path)
    new, _, declared_found, _ = chk.compare(_found(), declared, {})
    assert [r.id for r in new] == ["family-recurrence:cli"] and declared_found == ["fragment-recurrence:main-guard"]
    assert list(chk.baseline_from(_found(), declared, threshold=3)["recurrences"]) == ["family-recurrence:cli"]


@pytest.mark.parametrize("data", [
    {"recurrences": [{"signal": "fragment-recurrence", "key": "x"}]},
    {"recurrences": [{"signal": "other", "key": "x", "reason": "r"}]},
    {"recurrences": [{"signal": "fragment-recurrence", "key": "x", "reason": " "}]},
    {"recurrences": [], "extra": 1},
    [],
])
def test_a_bad_declared_file_is_refused(repo: Path, data: object) -> None:
    path = repo / "declared.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(sc.CensusError, match="declared.json"):
        chk.load_declared(path)


def test_a_baseline_of_another_threshold_or_shape_is_refused(repo: Path) -> None:
    path = repo / "b.json"
    chk.write_baseline(chk.baseline_from(_found(), {}, threshold=3), path)
    with pytest.raises(sc.CensusError, match="made with threshold 3"):
        chk.load_baseline(path, threshold=4)
    path.write_text(json.dumps({"version": 1, "threshold": 3, "recurrences": {"k": {"paths": []}}}), encoding="utf-8")
    with pytest.raises(sc.CensusError, match="has no 'content' list"):
        chk.load_baseline(path, threshold=3)
    path.write_text("{}", encoding="utf-8")
    with pytest.raises(sc.CensusError, match="is not a census baseline"):
        chk.load_baseline(path, threshold=3)


def test_writing_a_baseline_is_refused_for_an_absolute_root_or_a_secret(repo: Path) -> None:
    target = repo / "b.json"
    absolute = sc.inventory([str(repo / "scripts")])[0]
    with pytest.raises(sc.CensusError, match="absolute path"):
        chk.write_baseline(chk.baseline_from(_found(absolute), {}, threshold=3), target)
    secret = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    found = [chk.Recurrence("fragment-recurrence", "x", [f"scripts/{secret}.py"], ["0" * 64])]
    with pytest.raises(sc.CensusError, match="secret scanner found"):
        chk.write_baseline(chk.baseline_from(found, {}, threshold=3), target)
    assert not target.exists()
    link = repo / "link.json"
    link.symlink_to(repo / "elsewhere.json")
    with pytest.raises(OSError):
        chk.write_baseline(chk.baseline_from(_found(), {}, threshold=3), link)
    assert not (repo / "elsewhere.json").exists()


def test_bad_input_is_refused(repo: Path) -> None:
    with pytest.raises(sc.CensusError, match="at least 2"):
        chk.recurrences(_rows(), CONFIG, threshold=1, max_bytes=sc.MAX_BYTES, timeout=30)
    with pytest.raises(sc.CensusError, match="no 'sha256'"):
        chk.recurrences([{"path": "tool0.py", "root": "scripts"}], CONFIG, max_bytes=sc.MAX_BYTES, timeout=30)


def _run(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, argv: list[str], stdin: str) -> tuple[int, str, str]:
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    code = sc.main(argv)
    out = capsys.readouterr()
    return code, out.out, out.err


def test_cli_exit_codes_and_columns(repo: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    code, inventory_csv, _ = _run(capsys, monkeypatch, ["inventory", "scripts"], "")
    code, out, err = _run(capsys, monkeypatch, ["check"], inventory_csv)
    rows = list(csv.DictReader(io.StringIO(out), delimiter="\t"))
    assert code == 1 and list(rows[0]) == list(chk.CHECK_COLUMNS) and len(rows) == 2 and "new: 2" in err
    assert rows[0]["paths"].split() == ["scripts/tool0.py", "scripts/tool1.py", "scripts/tool2.py"]
    code, _, err = _run(capsys, monkeypatch, ["check", "--write-baseline", "b.json"], inventory_csv)
    assert code == 0 and "wrote 2 recurrence(s)" in err
    code, out, err = _run(capsys, monkeypatch, ["check", "--baseline", "b.json"], inventory_csv)
    assert code == 0 and out == "signal\tkey\tcount\tpaths\n" and "held by the baseline: 2" in err
    code, _, err = _run(capsys, monkeypatch, ["check", "--threshold", "1"], inventory_csv)
    assert code == 2 and "at least 2" in err
    code, _, err = _run(capsys, monkeypatch, ["check", "--baseline", "missing.json"], inventory_csv)
    assert code == 2 and "missing.json" in err
    with pytest.raises(SystemExit):  # argparse: the two are exclusive
        sc.main(["check", "--baseline", "b.json", "--write-baseline", "c.json"])
