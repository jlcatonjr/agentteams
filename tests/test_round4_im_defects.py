"""Regression tests for the Round-4 defects reported by infrastructure-management (2026-W50, rows 1-4)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import build_team
from agentteams import coord, ingest
from agentteams.cli.security_gate import _INTEL_BEARING_PLACEHOLDERS, _INTEL_DIGEST_PLACEHOLDER
from agentteams.drift import _VOLATILE_AUTO_RESOLVED_PLACEHOLDERS, compute_manifest_fingerprint


# --- Row 1: --coord-status --json and --coord-watch used `json` without importing it -----------------

def test_coord_status_json_prints_the_report(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    report = {"teams": [{"team": "alpha", "new": 2}], "alerts": []}
    monkeypatch.setattr(coord, "fleet_status", lambda bus_dir, team_roots_file=None: report)
    assert build_team.main(["--coord-status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == report


@pytest.mark.parametrize(("changed", "code"), [(True, 0), (False, 124)])
def test_coord_watch_prints_json_and_reports_change(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], changed: bool, code: int
) -> None:
    result = {"changed": changed, "team": "alpha", "count": int(changed)}
    seen: dict[str, object] = {}

    def fake_watch(bus_dir: Path, *, team: str, once: bool) -> dict[str, object]:
        seen.update(team=team, once=once)
        return result

    monkeypatch.setattr(coord, "watch_inbox", fake_watch)
    assert build_team.main(["--coord-watch", "alpha"]) == code
    assert json.loads(capsys.readouterr().out) == result
    assert seen == {"team": "alpha", "once": True}


# --- Row 2: --sync-* with --check wrote the files and exited 0 ---------------------------------------

@pytest.mark.parametrize("flag", ["--sync-project-rules", "--sync-carveouts"])
def test_sync_flags_refuse_check(flag: str, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        build_team.main([flag, "--check"])
    assert excinfo.value.code == 2
    err = capsys.readouterr().err
    assert flag in err and "--dry-run" in err


# --- Row 3: a brief field of the wrong type ended in a traceback --------------------------------------

@pytest.mark.parametrize(
    ("brief", "names"),
    [
        ({"project_goal": 7}, "project_goal"),
        ({"project_goal": "g", "components": "api"}, "components"),
        ({"project_goal": "g", "components": ["api"]}, "components[0]"),
        ({"project_goal": "g", "components": [{"slug": 3}]}, "slug"),
        ({"project_goal": "g", "tools": "python"}, "tools"),
        ({"project_goal": "g", "tools": ["python"]}, "tools[0]"),
    ],
)
def test_validate_names_the_wrongly_typed_field(brief: dict[str, object], names: str) -> None:
    errors = ingest.validate(brief)
    assert errors and any(names in e for e in errors)


@pytest.mark.parametrize(("tools", "names"), [("python", "'tools'"), (["python"], "'tools[0]'")])
def test_directory_supplement_refuses_wrongly_typed_tools(tmp_path: Path, tools: object, names: str) -> None:
    with pytest.raises(ValueError, match="must be") as excinfo:
        ingest._supplement_from_directory({"project_goal": "g", "tools": tools}, tmp_path)
    assert names in str(excinfo.value)


def test_cli_reports_a_wrongly_typed_brief_without_a_traceback(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps({"project_goal": "A CSV converter.", "tools": "python"}), encoding="utf-8")
    try:
        code = build_team.main(["--description", str(brief), "--project", str(tmp_path), "--dry-run"])
    except SystemExit as exc:
        code = exc.code
    captured = capsys.readouterr()
    assert code not in (0, None)
    assert "tools" in captured.err + captured.out
    assert "Traceback" not in captured.err + captured.out


# --- Row 4: --check failed straight after generate because the payload digest entered the fingerprint -

def _manifest(placeholders: dict[str, str]) -> dict[str, object]:
    return {"project_name": "p", "auto_resolved_placeholders": {"PROJECT_NAME": "p", **placeholders}}


def test_fingerprint_ignores_the_intel_payload_digest() -> None:
    assert compute_manifest_fingerprint(_manifest({_INTEL_DIGEST_PLACEHOLDER: "a" * 64})) == \
        compute_manifest_fingerprint(_manifest({_INTEL_DIGEST_PLACEHOLDER: "b" * 64}))


def test_every_digest_input_is_excluded_or_fingerprinted_itself() -> None:
    """Leaving the digest out must hide nothing: each input is volatile too, or moves the fingerprint alone."""
    assert _INTEL_DIGEST_PLACEHOLDER in _VOLATILE_AUTO_RESOLVED_PLACEHOLDERS
    for key in _INTEL_BEARING_PLACEHOLDERS:
        if key in _VOLATILE_AUTO_RESOLVED_PLACEHOLDERS:
            continue
        assert compute_manifest_fingerprint(_manifest({key: "one"})) != \
            compute_manifest_fingerprint(_manifest({key: "two"})), key


@pytest.mark.parametrize("key", ["SECURITY_DATA_AGE_HOURS", "SECURITY_DATA_FRESHNESS_STATUS"])
def test_fingerprint_ignores_clock_derived_freshness_values(key: str) -> None:
    assert compute_manifest_fingerprint(_manifest({key: "0.00"})) == compute_manifest_fingerprint(_manifest({key: "9.50"}))


def test_fingerprint_ignores_the_disk_roster_but_not_the_team() -> None:
    base = {"project_name": "p", "agent_slug_list": ["orchestrator"]}
    assert compute_manifest_fingerprint(base) == \
        compute_manifest_fingerprint({**base, "existing_agent_slugs": ["orchestrator", "extra"]})
    assert compute_manifest_fingerprint(base) != \
        compute_manifest_fingerprint({**base, "agent_slug_list": ["orchestrator", "extra"]})


def test_content_match_maps_planned_agent_paths_to_the_adapters(tmp_path: Path) -> None:
    """The structural diff says ``x.agent.md``; Claude writes ``x.md``. Unmapped, no agent file was ever demoted."""
    from agentteams.cli.render_pipeline import _make_content_matches
    from agentteams.frameworks.registry import FRAMEWORKS

    adapter = FRAMEWORKS["claude"]()
    from agentteams import emit

    body = "---\nname: Navigator\n---\n# Navigator\n"
    body = emit._ensure_project_notes_section("navigator.md", emit._normalize_generated_content("navigator.md", body))
    (tmp_path / "navigator.md").write_text(body, encoding="utf-8")
    rendered = {"navigator.md": body}
    assert _make_content_matches(tmp_path, rendered, set(), adapter=adapter)("navigator.agent.md") is True
    assert _make_content_matches(tmp_path, rendered, set())("navigator.agent.md") is False  # the old behaviour
    changed = {"navigator.md": body.replace("# Navigator", "# Navigator 2")}
    assert _make_content_matches(tmp_path, changed, set(), adapter=adapter)("navigator.agent.md") is False


def _goal_only_team(tmp_path: Path) -> tuple[Path, Path]:
    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps({"project_goal": "A small tool that converts CSV files to JSON."}), encoding="utf-8")
    return brief, tmp_path / ".claude" / "agents"


def test_check_passes_after_update_merge(tmp_path: Path) -> None:
    """IM's second observation: generate, --update --merge, then --check (twice) exits 0."""
    from tests._fresh_intel import run_build

    brief, output = _goal_only_team(tmp_path)
    assert run_build(brief, tmp_path, "claude", output).returncode == 0
    updated = run_build(brief, tmp_path, "claude", output, "--update", "--merge")
    assert updated.returncode == 0, updated.stdout + updated.stderr
    for _ in range(2):
        checked = run_build(brief, tmp_path, "claude", output, "--check", seed=False)
        assert checked.returncode == 0, checked.stdout + checked.stderr


def test_check_still_fails_on_an_edit_inside_a_generated_region(tmp_path: Path) -> None:
    """The stable fingerprint must not cost the tamper check: it used to ride on the fingerprint always moving."""
    from tests._fresh_intel import run_build

    brief, output = _goal_only_team(tmp_path)
    assert run_build(brief, tmp_path, "claude", output).returncode == 0
    nav = output / "navigator.md"
    text = nav.read_text(encoding="utf-8")
    assert "<!-- AGENTTEAMS:END" in text
    nav.write_text(text.replace("<!-- AGENTTEAMS:END", "tampered\n<!-- AGENTTEAMS:END", 1), encoding="utf-8")
    checked = run_build(brief, tmp_path, "claude", output, "--check", seed=False)
    assert checked.returncode == 1, checked.stdout + checked.stderr
    assert "navigator.agent.md" in checked.stdout


def test_check_passes_on_an_untouched_team_from_an_older_fingerprint_algo(tmp_path: Path) -> None:
    """A forced re-evaluation (algo bump) re-renders the team; an untouched Claude team must still pass."""
    from tests._fresh_intel import run_build

    brief, output = _goal_only_team(tmp_path)
    assert run_build(brief, tmp_path, "claude", output).returncode == 0
    log_path = output / "references" / "build-log.json"
    log = json.loads(log_path.read_text(encoding="utf-8"))
    log["fingerprint_algo_version"] -= 1
    log_path.write_text(json.dumps(log, indent=2), encoding="utf-8")
    checked = run_build(brief, tmp_path, "claude", output, "--check", seed=False)
    assert checked.returncode == 0, checked.stdout + checked.stderr


def test_check_passes_straight_after_generate_when_intel_was_refreshed(tmp_path: Path) -> None:
    """End to end: a goal-only team, generate, then --check against a newer intel snapshot exits 0."""
    from datetime import UTC, datetime, timedelta

    from tests._fresh_intel import run_build

    brief = tmp_path / "brief.json"
    brief.write_text(json.dumps({"project_goal": "A small tool that converts CSV files to JSON."}), encoding="utf-8")
    output = tmp_path / ".claude" / "agents"
    built = run_build(brief, tmp_path, "claude", output)
    assert built.returncode == 0, built.stdout + built.stderr

    # A later run fetches again: same advisories, a new generation time, hence a new payload digest.
    cache = output / "references" / "security-vulnerability-watch.json"
    payload = json.loads(cache.read_text(encoding="utf-8"))
    payload["generated_at"] = (datetime.now(UTC) - timedelta(minutes=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cache.write_text(json.dumps(payload), encoding="utf-8")

    checked = run_build(brief, tmp_path, "claude", output, "--check", seed=False)
    assert checked.returncode == 0, checked.stdout + checked.stderr
