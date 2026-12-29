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
