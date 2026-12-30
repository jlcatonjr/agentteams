"""Offline verification tests for Phase 1 X-discourse worker & domain templates."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WORKER_PATH = REPO_ROOT / "agentteams" / "data" / "x-discourse-worker.py"
DOMAIN_DIR = REPO_ROOT / "agentteams" / "templates" / "domain"

ARTIFACTS = (
    WORKER_PATH,
    DOMAIN_DIR / "x-discourse-extraction.reference.template.md",
    DOMAIN_DIR / "x-discourse-sweep.skill.template.md",
    DOMAIN_DIR / "x-discourse-wave.request.template.json",
    DOMAIN_DIR / "x-discourse-requirements.template.txt",
)

# Assembled dynamically so this test file itself never triggers a raw repo-wide leak grep.
_FORBIDDEN_PRIVATE_TOKENS = (
    "Projects-" + "private",
    "Agentic" + "Capital",
    "ConfinementAnd" + "TeamTraders",
    "HayekTeams" + "AndGovernance",
    "kevin_" + "cda",
    "solo-det-" + "retry",
    "MultiAgentX" + "DiscourseReview",
)


def _load_worker_module():
    spec = importlib.util.spec_from_file_location("x_discourse_worker", WORKER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def test_all_five_artifacts_exist() -> None:
    for path in ARTIFACTS:
        assert path.is_file(), f"Missing expected X-discourse artifact: {path}"


def test_worker_self_test_passes_offline() -> None:
    proc = subprocess.run(
        [sys.executable, str(WORKER_PATH), "--self-test"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"--self-test failed:\n{proc.stdout}\n{proc.stderr}"
    assert "SELF_TEST_PASS" in proc.stdout


def test_worker_dry_run_and_config_validation(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    bus.mkdir()
    config_path = bus / "xsearch.config.json"
    config_path.write_text(
        json.dumps({"project_slug": "demo-review", "hard_cap_usd": 12.5, "denylist": ["SecretTitle"]}),
        encoding="utf-8",
    )
    req_path = bus / "wave1-request.json"
    req_path.write_text(
        (DOMAIN_DIR / "x-discourse-wave.request.template.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    reply_path = bus / "wave1-reply.json"
    ledger_path = bus / "budget_ledger.json"

    proc = subprocess.run(
        [
            sys.executable,
            str(WORKER_PATH),
            "--request",
            str(req_path),
            "--reply",
            str(reply_path),
            "--ledger",
            str(ledger_path),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"--dry-run failed:\n{proc.stdout}\n{proc.stderr}"
    reply = json.loads(reply_path.read_text(encoding="utf-8"))
    assert reply["status"] == "DRY_RUN_OK"
    assert reply["content_authority"] == "tier-6-inert"
    assert reply["non_citable_lead"] is True
    assert reply["project_slug"] == "demo-review"
    assert len(reply["leads"]) == 3


def test_worker_rejects_wave3_without_operator_signoff(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    bus.mkdir()
    (bus / "xsearch.config.json").write_text(
        json.dumps({"project_slug": "demo-review", "hard_cap_usd": 15.0}),
        encoding="utf-8",
    )
    req_data = json.loads(
        (DOMAIN_DIR / "x-discourse-wave.request.template.json").read_text(encoding="utf-8")
    )
    req_data["wave_id"] = "wave3"
    req_data["operator_wave_signoff"] = False
    req_path = bus / "wave3-request.json"
    req_path.write_text(json.dumps(req_data), encoding="utf-8")

    reply_path = bus / "wave3-reply.json"
    ledger_path = bus / "budget_ledger.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(WORKER_PATH),
            "--request",
            str(req_path),
            "--reply",
            str(reply_path),
            "--ledger",
            str(ledger_path),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    reply = json.loads(reply_path.read_text(encoding="utf-8"))
    assert reply["status"] == "IP_SCRUB_REJECTED"


def test_worker_rejects_denylist_hit_fail_closed(tmp_path: Path) -> None:
    bus = tmp_path / "bus"
    bus.mkdir()
    (bus / "xsearch.config.json").write_text(
        json.dumps({"project_slug": "demo-review", "hard_cap_usd": 15.0}),
        encoding="utf-8",
    )
    denylist = tmp_path / "denylist.txt"
    denylist.write_text("# comment\nUnpublishedManuscriptAlpha\n", encoding="utf-8")

    req_data = json.loads(
        (DOMAIN_DIR / "x-discourse-wave.request.template.json").read_text(encoding="utf-8")
    )
    req_data["themes"][0]["research_focus"] = "Compare against UnpublishedManuscriptAlpha"
    req_path = bus / "wave1-request.json"
    req_path.write_text(json.dumps(req_data), encoding="utf-8")

    reply_path = bus / "wave1-reply.json"
    ledger_path = bus / "budget_ledger.json"
    proc = subprocess.run(
        [
            sys.executable,
            str(WORKER_PATH),
            "--request",
            str(req_path),
            "--reply",
            str(reply_path),
            "--ledger",
            str(ledger_path),
            "--denylist",
            str(denylist),
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
    reply = json.loads(reply_path.read_text(encoding="utf-8"))
    assert reply["status"] == "IP_SCRUB_REJECTED"


def test_worker_enforces_x_search_only_tool_surface_and_config_bounds() -> None:
    mod = _load_worker_module()
    source = WORKER_PATH.read_text(encoding="utf-8")
    assert '"tools": [{"type": "x_search"}]' in source
    assert "follow_redirects=False" in source

    with pytest.raises(mod.SchemaValidationError):
        mod.validate_project_slug("Bad_Slug")
    with pytest.raises(mod.SchemaValidationError):
        mod.validate_hard_cap_usd(float("inf"))
    with pytest.raises(mod.SchemaValidationError):
        mod.validate_hard_cap_usd(101.0)
    with pytest.raises(mod.SchemaValidationError):
        mod.validate_hard_cap_usd(0.0)


def test_markdown_templates_follow_single_brace_and_fence_conventions() -> None:
    allowed_placeholders = {"PROJECT_NAME", "PRIMARY_OUTPUT_DIR"}
    for name in (
        "x-discourse-extraction.reference.template.md",
        "x-discourse-sweep.skill.template.md",
    ):
        text = (DOMAIN_DIR / name).read_text(encoding="utf-8")
        assert "{{" not in text and "}}" not in text, f"Double-brace placeholder in {name}"
        found = set(re.findall(r"\{([A-Z][A-Z0-9_]*)\}", text))
        assert found <= allowed_placeholders, f"Unexpected placeholders in {name}: {found - allowed_placeholders}"
        assert "AGENTTEAMS:BEGIN" in text and "AGENTTEAMS:END" in text


def test_wave_request_and_requirements_templates_are_valid() -> None:
    mod = _load_worker_module()
    req_text = (DOMAIN_DIR / "x-discourse-wave.request.template.json").read_text(encoding="utf-8")
    req_data = json.loads(req_text)
    assert req_data["operator_wave_signoff"] is False
    parsed = mod.WaveRequest.from_dict(req_data)
    assert parsed.wave_id == "wave1" and len(parsed.themes) == 3

    reqs_text = (DOMAIN_DIR / "x-discourse-requirements.template.txt").read_text(encoding="utf-8")
    assert "--no-deps --only-binary=:all: --require-hashes" in reqs_text
    assert "Rule S-10" in reqs_text
    assert "httpx==" in reqs_text and "pydantic==" in reqs_text


def test_zero_private_repo_leakage_across_all_x_discourse_artifacts() -> None:
    for path in ARTIFACTS:
        text = path.read_text(encoding="utf-8")
        for token in _FORBIDDEN_PRIVATE_TOKENS:
            assert token.lower() not in text.lower(), f"Leaked private token {token!r} in {path}"


def test_x_discourse_feature_catalog_and_schema_default_off(capsys: pytest.CaptureFixture[str]) -> None:
    from agentteams import brief_schema, feature_catalog
    from agentteams.cli import app

    entry = feature_catalog.entries_by_key()["x_discourse"]
    assert entry.default is False
    assert entry.recommended is False
    assert entry.quick_setup_default is False
    assert entry.impact == "security"

    rc = app.main(["--list-features", "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    matches = [f for f in payload["features"] if f["key"] == "x_discourse"]
    assert len(matches) == 1
    assert matches[0]["default"] is False
    assert matches[0]["quick_setup_default"] is False

    base = {"project_name": "DemoProj", "project_goal": "Test schema validation for x_discourse toggle."}
    assert brief_schema.schema_errors({**base, "x_discourse": False}) == []
    assert brief_schema.schema_errors({**base, "x_discourse": True}) == []
    assert brief_schema.schema_errors({**base, "x_discourse": {"enabled": True}}) == []
    assert brief_schema.schema_errors({**base, "x_discourse": {"enabled": False}}) == []
    assert brief_schema.schema_errors({**base, "x_discourse": "invalid"}) != []
    assert brief_schema.schema_errors({**base, "x_discourse": {"enabled": True, "unknown": 1}}) != []


def test_x_discourse_default_off_emits_zero_files(tmp_path: Path) -> None:
    from agentteams import analyze
    from agentteams.cli import app

    base = {
        "project_name": "NeutralRepo",
        "project_goal": "Build a standard Python CLI without X-discourse scaffolding.",
        "primary_output_dir": "src/",
        "privilege_profile": "cooperative",
    }
    m_omitted = analyze.build_manifest(dict(base), framework="claude")
    m_false = analyze.build_manifest({**base, "x_discourse": False}, framework="claude")
    m_obj_false = analyze.build_manifest({**base, "x_discourse": {"enabled": False}}, framework="claude")
    assert "x_discourse" not in m_omitted
    assert json.dumps(m_omitted, sort_keys=True) == json.dumps(m_false, sort_keys=True)
    assert json.dumps(m_omitted, sort_keys=True) == json.dumps(m_obj_false, sort_keys=True)

    repo = tmp_path / "neutral"
    repo.mkdir()
    brief = repo / "brief.json"
    brief.write_text(json.dumps(base), encoding="utf-8")

    rc = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--no-coord",
        "--yes",
    ])
    assert rc == 0
    assert not (repo / "scripts" / "grok_x_worker.py").exists()
    assert not (repo / "bus" / "wave1-request.json").exists()
    assert not (repo / "requirements-xsearch.txt").exists()
    assert not (repo / ".claude" / "agents" / "references" / "x-discourse-extraction.reference.md").exists()
    assert not (repo / ".claude" / "skills" / "x-discourse-sweep" / "SKILL.md").exists()


def test_x_discourse_opt_in_via_brief_emits_all_five_artifacts_and_passes_scan(tmp_path: Path) -> None:
    import hashlib
    from agentteams import scan
    from agentteams.cli import app

    repo = tmp_path / "discourse-brief"
    repo.mkdir()
    brief = repo / "brief.json"
    brief.write_text(
        json.dumps({
            "project_name": "DiscourseBriefProj",
            "project_goal": "Run opt-in Layer-1 X-discourse discovery and literature synthesis.",
            "primary_output_dir": "deliverables/",
            "privilege_profile": "cooperative",
            "x_discourse": True,
        }),
        encoding="utf-8",
    )

    rc = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--no-coord",
        "--yes",
    ])
    assert rc == 0

    ref_file = repo / ".claude" / "agents" / "references" / "x-discourse-extraction.reference.md"
    skill_file = repo / ".claude" / "skills" / "x-discourse-sweep" / "SKILL.md"
    worker_file = repo / "scripts" / "grok_x_worker.py"
    wave_file = repo / "bus" / "wave1-request.json"
    reqs_file = repo / "requirements-xsearch.txt"

    for p in (ref_file, skill_file, worker_file, wave_file, reqs_file):
        assert p.is_file(), f"Missing opt-in artifact: {p}"

    # Zero ResearchTeam workspace discovery files at repo root
    assert not (repo / "bus" / "xsearch.config.json").exists()
    assert not (repo / "bus" / "budget_ledger.json").exists()
    assert not (repo / "bus" / "x-discourse-provenance.json").exists()

    # Exact verbatim SHA-256 match against packaged worker
    expected_sha = hashlib.sha256(WORKER_PATH.read_bytes()).hexdigest()
    actual_sha = hashlib.sha256(worker_file.read_bytes()).hexdigest()
    assert actual_sha == expected_sha

    ref_text = ref_file.read_text(encoding="utf-8")
    assert "DiscourseBriefProj" in ref_text
    assert "deliverables/" in ref_text
    assert "{PROJECT_NAME}" not in ref_text
    assert "{PRIMARY_OUTPUT_DIR}" not in ref_text

    skill_text = skill_file.read_text(encoding="utf-8")
    assert "name: x-discourse-sweep" in skill_text
    assert "DiscourseBriefProj" in skill_text
    assert "deliverables/" in skill_text
    assert "{PROJECT_NAME}" not in skill_text

    wave_data = json.loads(wave_file.read_text(encoding="utf-8"))
    assert wave_data["operator_wave_signoff"] is False
    assert "httpx==" in reqs_file.read_text(encoding="utf-8")

    scan_report = scan.scan_directory(repo / ".claude" / "agents")
    assert scan_report.high_count == 0, f"Unexpected high-severity scan findings: {scan_report.findings}"


def test_x_discourse_cli_flag_dry_run_and_codex_skill_path(tmp_path: Path) -> None:
    from agentteams.cli import app

    repo = tmp_path / "discourse-cli"
    repo.mkdir()
    brief = repo / "brief.json"
    brief.write_text(
        json.dumps({
            "project_name": "DiscourseCliProj",
            "project_goal": "Verify --x-discourse CLI opt-in and --dry-run behavior.",
            "primary_output_dir": "out/",
            "privilege_profile": "cooperative",
        }),
        encoding="utf-8",
    )

    rc_dry = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "codex",
        "--x-discourse",
        "--dry-run",
        "--no-coord",
        "--yes",
    ])
    assert rc_dry == 0
    assert not (repo / "scripts" / "grok_x_worker.py").exists()
    assert not (repo / "bus" / "wave1-request.json").exists()

    rc_live = app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "codex",
        "--x-discourse",
        "--no-coord",
        "--yes",
    ])
    assert rc_live == 0
    assert (repo / ".codex" / "agents" / "references" / "x-discourse-extraction.reference.md").is_file()
    assert (repo / ".agents" / "skills" / "x-discourse-sweep" / "SKILL.md").is_file()
    assert (repo / "scripts" / "grok_x_worker.py").is_file()
    assert (repo / "bus" / "wave1-request.json").is_file()
    assert (repo / "requirements-xsearch.txt").is_file()


def test_x_discourse_merge_safety_preserves_customizations_and_refuses_symlinks(tmp_path: Path) -> None:
    import hashlib
    from agentteams import _x_discourse
    from agentteams.cli import app

    repo = tmp_path / "discourse-merge"
    repo.mkdir()
    brief = repo / "brief.json"
    brief.write_text(
        json.dumps({
            "project_name": "MergeProj",
            "project_goal": "Verify idempotent --update --merge preservation for x_discourse.",
            "primary_output_dir": "src/",
            "privilege_profile": "cooperative",
            "x_discourse": {"enabled": True},
        }),
        encoding="utf-8",
    )

    assert app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--no-coord",
        "--yes",
    ]) == 0

    # Customize user-owned files and project notes
    custom_wave = '{"wave_id": "wave1", "operator_wave_signoff": false, "custom": true}\n'
    wave_file = repo / "bus" / "wave1-request.json"
    wave_file.write_text(custom_wave, encoding="utf-8")

    reqs_file = repo / "requirements-xsearch.txt"
    custom_reqs = reqs_file.read_text(encoding="utf-8") + "# custom-hash-pin\n"
    reqs_file.write_text(custom_reqs, encoding="utf-8")

    ledger_file = repo / "bus" / "budget_ledger.json"
    custom_ledger = '{"spent_usd": 3.5}\n'
    ledger_file.write_text(custom_ledger, encoding="utf-8")

    ref_file = repo / ".claude" / "agents" / "references" / "x-discourse-extraction.reference.md"
    ref_file.write_text(ref_file.read_text(encoding="utf-8") + "\nCustom team note preserved.\n", encoding="utf-8")

    # Tamper worker script to confirm --update --merge repairs it back to verified SHA-256
    worker_file = repo / "scripts" / "grok_x_worker.py"
    worker_file.write_text("# drifted\n", encoding="utf-8")

    assert app.main([
        "--description", str(brief),
        "--project", str(repo),
        "--framework", "claude",
        "--update",
        "--merge",
        "--no-coord",
        "--yes",
    ]) == 0

    assert wave_file.read_text(encoding="utf-8") == custom_wave
    assert reqs_file.read_text(encoding="utf-8") == custom_reqs
    assert ledger_file.read_text(encoding="utf-8") == custom_ledger
    assert "Custom team note preserved." in ref_file.read_text(encoding="utf-8")
    assert hashlib.sha256(worker_file.read_bytes()).hexdigest() == _x_discourse.WORKER_SHA256

    # Symlink refusal check
    outside = tmp_path / "outside.py"
    outside.write_text("pwned", encoding="utf-8")
    worker_file.unlink()
    worker_file.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink"):
        _x_discourse.emit_project_artifacts({"x_discourse": True, "project_name": "MergeProj"}, repo)
    assert outside.read_text(encoding="utf-8") == "pwned"
