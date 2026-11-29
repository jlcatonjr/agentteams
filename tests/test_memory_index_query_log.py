"""memory_index_query_log: an opt-in, local, self-ignoring log of --query-index calls (R7)."""

from __future__ import annotations

import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from agentteams import memory_index_query_log as ql

HITS = [{"path": "docs_src/a.md", "score": 1.0}, {"path": "references/b.md", "score": 0.5}]
WHEN = datetime.datetime(2026, 11, 28, 12, 0, tzinfo=datetime.timezone.utc)


def test_off_unless_the_brief_says_exactly_true(tmp_path: Path) -> None:
    for value in (None, False, "true", 1, "yes"):
        ql.maybe_record({ql.BRIEF_KEY: value} if value is not None else {}, tmp_path, "q", k=5, strategy="lexical", hits=HITS)
    assert not (tmp_path / ql.LOG_DIR_NAME).exists()
    assert ql.enabled({ql.BRIEF_KEY: True})


def test_a_query_is_appended_as_one_json_line(tmp_path: Path) -> None:
    path = ql.record(tmp_path, "where is the merge gate", k=5, strategy="lexical", hits=HITS, now=WHEN)
    ql.record(tmp_path, "x" * 900, k=3, strategy="vector", hits=[], now=WHEN)
    lines = path.read_text(encoding="utf-8").splitlines()
    first, second = (json.loads(line) for line in lines)
    assert first == {"time": "2026-11-28T12:00:00+00:00", "query": "where is the merge gate", "k": 5,
                     "strategy": "lexical", "hits": 2, "paths": ["docs_src/a.md", "references/b.md"]}
    assert len(second["query"]) == ql.MAX_QUERY_CHARS and second["hits"] == 0
    assert path == ql.log_path(tmp_path)


def test_the_folder_ignores_itself_in_git(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    ql.record(tmp_path, "secret project words", k=5, strategy="lexical", hits=HITS)
    status = subprocess.run(["git", "-C", str(tmp_path), "status", "--porcelain", "--untracked-files=all"],
                            capture_output=True, text=True, check=True).stdout
    assert status == ""  # neither the log nor the .gitignore shows up as something to commit
    assert (tmp_path / ql.LOG_DIR_NAME / ".gitignore").read_text(encoding="utf-8").splitlines()[-1] == "*"


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links")
def test_a_linked_folder_or_log_is_not_written_through(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    project = tmp_path / "project"
    project.mkdir()
    (project / ql.LOG_DIR_NAME).symlink_to(elsewhere)
    with pytest.raises(OSError, match="symbolic link or not a folder"):
        ql.record(project, "q", k=1, strategy="lexical", hits=[])
    assert list(elsewhere.iterdir()) == []
    (project / ql.LOG_DIR_NAME).unlink()
    (project / ql.LOG_DIR_NAME).mkdir()
    (project / ql.LOG_DIR_NAME / ql.LOG_NAME).symlink_to(elsewhere / "target.jsonl")
    with pytest.raises(OSError):
        ql.record(project, "q", k=1, strategy="lexical", hits=[])
    assert not (elsewhere / "target.jsonl").exists()


def test_the_log_stops_at_its_size_cap(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ql, "MAX_LOG_BYTES", 300)
    ql.record(tmp_path, "a", k=1, strategy="lexical", hits=HITS)
    before = ql.log_path(tmp_path).read_bytes()
    with pytest.raises(OSError, match="has reached 300 bytes"):
        for _ in range(10):
            ql.record(tmp_path, "a", k=1, strategy="lexical", hits=HITS)
    assert len(ql.log_path(tmp_path).read_bytes()) <= 300 and ql.log_path(tmp_path).read_bytes().startswith(before)


def test_a_failure_to_log_is_one_stderr_line_not_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / ql.LOG_DIR_NAME).write_text("a file, not a folder", encoding="utf-8")
    ql.maybe_record({ql.BRIEF_KEY: True}, tmp_path, "q", k=1, strategy="lexical", hits=[])
    err = capsys.readouterr().err
    assert err.startswith("  !  The query was not logged") and err.count("\n") == 1


def test_the_brief_key_reaches_the_manifest_and_both_schemas() -> None:
    from agentteams import ingest
    from agentteams.analyze import build_manifest

    root = Path(ql.__file__).parent
    for name in ("project-description.schema.json", "team-manifest.schema.json"):
        schema = json.loads((root / "schemas" / name).read_text(encoding="utf-8"))
        assert schema["properties"][ql.BRIEF_KEY]["type"] == "boolean"
    brief = root.parent / "examples" / "software-project" / "brief.json"
    description = ingest.load(brief)
    assert build_manifest(description)[ql.BRIEF_KEY] is False
    assert build_manifest({**description, ql.BRIEF_KEY: True})[ql.BRIEF_KEY] is True
    assert build_manifest({**description, ql.BRIEF_KEY: "true"})[ql.BRIEF_KEY] is False


@pytest.mark.parametrize("existing", ["node_modules/\n", "# empty\n", "# *\n", "*\n!memory-index-queries.jsonl\n",
                                      "*\n!*\n", "*\n  !*.jsonl\n"])
def test_an_existing_gitignore_that_does_not_ignore_everything_stops_logging(tmp_path: Path, existing: str) -> None:
    (tmp_path / ql.LOG_DIR_NAME).mkdir()
    (tmp_path / ql.LOG_DIR_NAME / ".gitignore").write_text(existing, encoding="utf-8")
    with pytest.raises(OSError, match="does not ignore everything"):
        ql.record(tmp_path, "q", k=1, strategy="lexical", hits=[])
    assert not ql.log_path(tmp_path).exists()


@pytest.mark.skipif(sys.platform == "win32", reason="symbolic links")
def test_a_linked_gitignore_stops_logging(tmp_path: Path) -> None:
    (tmp_path / ql.LOG_DIR_NAME).mkdir()
    (tmp_path / "real-ignore").write_text("*\n", encoding="utf-8")
    (tmp_path / ql.LOG_DIR_NAME / ".gitignore").symlink_to(tmp_path / "real-ignore")
    with pytest.raises(OSError):
        ql.record(tmp_path, "q", k=1, strategy="lexical", hits=[])
    assert not ql.log_path(tmp_path).exists()


def test_an_existing_gitignore_too_large_to_check_whole_stops_logging(tmp_path: Path) -> None:
    (tmp_path / ql.LOG_DIR_NAME).mkdir()
    (tmp_path / ql.LOG_DIR_NAME / ".gitignore").write_text("*\n" + "#" * 70000 + "\n!memory-index-queries.jsonl\n",
                                                          encoding="utf-8")
    with pytest.raises(OSError, match="larger than 65536 bytes"):
        ql.record(tmp_path, "q", k=1, strategy="lexical", hits=[])
    assert not ql.log_path(tmp_path).exists()


def test_an_existing_gitignore_with_comments_and_a_star_is_accepted(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    (tmp_path / ql.LOG_DIR_NAME).mkdir()
    (tmp_path / ql.LOG_DIR_NAME / ".gitignore").write_text("# kept by a person\n*\n", encoding="utf-8")
    ql.record(tmp_path, "q", k=1, strategy="lexical", hits=[])
    ignored = subprocess.run(["git", "-C", str(tmp_path), "check-ignore", "-q",
                              f"{ql.LOG_DIR_NAME}/{ql.LOG_NAME}"])
    assert ignored.returncode == 0


def test_a_secret_shaped_query_is_redacted(tmp_path: Path) -> None:
    token = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"
    ql.record(tmp_path, f"why does {token} fail", k=5, strategy="lexical", hits=HITS, now=WHEN)
    text = ql.log_path(tmp_path).read_text(encoding="utf-8")
    entry = json.loads(text)
    assert token not in text and entry["query"] is None and entry["redacted"] is True and entry["hits"] == 2


def test_a_query_that_is_not_utf8_is_logged_not_a_crash(tmp_path: Path) -> None:
    query = b"caf\xe9 index".decode("utf-8", "surrogateescape")
    ql.maybe_record({ql.BRIEF_KEY: True}, tmp_path, query, k=1, strategy="lexical", hits=[])
    assert json.loads(ql.log_path(tmp_path).read_text(encoding="ascii"))["query"] == query


@pytest.mark.parametrize("switch", [True, False])
def test_query_index_writes_the_log_only_when_switched_on(tmp_path: Path, switch: bool) -> None:
    from agentteams.cli.artifacts import _run_query_index
    from agentteams.memory_index import build_memory_index

    output_dir = tmp_path / ".github" / "agents"
    (output_dir / "references").mkdir(parents=True)
    src = tmp_path / "daily.md"
    src.write_text("# Daily\n\nSecurity gate overwrite guidance was updated.\n", encoding="utf-8")
    index = build_memory_index([src], project_name="P", framework="copilot-vscode")
    (output_dir / "references" / "memory-index.json").write_text(json.dumps(index), encoding="utf-8")
    manifest = {"project_name": "P", "framework": "copilot-vscode", "existing_project_path": str(tmp_path),
                ql.BRIEF_KEY: switch}
    assert _run_query_index(manifest, output_dir, "security overwrite guidance", 3) == 0
    log = ql.log_path(tmp_path)
    if switch:
        entry = json.loads(log.read_text(encoding="utf-8"))
        assert entry["query"] == "security overwrite guidance" and entry["hits"] == 1 and entry["k"] == 3
    else:
        assert not log.parent.exists()
