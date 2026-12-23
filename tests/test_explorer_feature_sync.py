"""Regression tests for P1–P3 Obsidian explorer feature-tab sync and docs workflows."""
from __future__ import annotations

import json
import re
from pathlib import Path

from agentteams.explorer_sync import check_docs_sync, check_explorer_feature_sync

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_repo_explorer_feature_sync_passes() -> None:
    report = check_explorer_feature_sync(REPO_ROOT)
    assert report.ok, (
        f"explorer-features.json sync failed: "
        f"missing_views={report.missing_tab_views}, "
        f"unregistered={report.unregistered_modules}, "
        f"stale={report.stale_module_refs}, "
        f"exposure={report.exposure_hits}, "
        f"errors={report.errors}"
    )
    assert "start" in report.declared_tabs
    assert "start" in report.html_views
    assert "bus" in report.declared_tabs
    assert "bus" in report.html_views


def test_explorer_sync_fails_closed_on_unregistered_module(tmp_path: Path) -> None:
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "alpha.py").write_text("x = 1\n", encoding="utf-8")
    (pkg / "beta.py").write_text("y = 2\n", encoding="utf-8")

    landing = tmp_path / "docs_src" / "landing"
    landing.mkdir(parents=True)
    (landing / "index.html").write_text(
        '<button data-view="overview"></button><section id="view-overview"></section>',
        encoding="utf-8",
    )

    manifest = {
        "schema_version": 1,
        "explorer_entry": "docs_src/landing/index.html",
        "tabs": [
            {"id": "overview", "label": "Overview", "modules": ["mypkg.alpha"]},
        ],
        "integrated_features": [],
    }
    (tmp_path / "docs_src" / "explorer-features.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )

    report = check_explorer_feature_sync(tmp_path)
    assert not report.ok
    assert report.unregistered_modules == ["mypkg.beta"]


def test_explorer_sync_fails_closed_on_missing_tab_view_and_stale_ref(tmp_path: Path) -> None:
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "alpha.py").write_text("x = 1\n", encoding="utf-8")

    landing = tmp_path / "docs_src" / "landing"
    landing.mkdir(parents=True)
    (landing / "index.html").write_text(
        '<button data-view="overview"></button><section id="view-overview"></section>',
        encoding="utf-8",
    )

    manifest = {
        "schema_version": 1,
        "explorer_entry": "docs_src/landing/index.html",
        "tabs": [
            {"id": "bus", "label": "Message Bus", "modules": ["mypkg.alpha", "mypkg.gone"]},
        ],
        "integrated_features": [
            {"feature": "f1", "integrated_in_tab": "missing_tab", "modules": ["mypkg.alpha"]},
        ],
    }
    (tmp_path / "docs_src" / "explorer-features.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )

    report = check_explorer_feature_sync(tmp_path)
    assert not report.ok
    assert report.missing_tab_views == ["bus"]
    assert report.missing_integrated_targets == ["f1->missing_tab"]
    assert report.stale_module_refs == ["mypkg.gone"]


def test_docs_workflows_include_p1_p2_gates_and_never_trigger_on_dev() -> None:
    docs_yml = (REPO_ROOT / ".github" / "workflows" / "docs.yml").read_text(encoding="utf-8")
    sync_yml = (REPO_ROOT / ".github" / "workflows" / "docs-sync-on-merge.yml").read_text(encoding="utf-8")

    assert "pull_request:" in docs_yml
    assert "release:" in docs_yml
    assert "build_landing_index.py --check" in docs_yml
    assert "check_api_doc_parity.py --check" in docs_yml
    assert "check_explorer_feature_sync.py --check" in docs_yml
    assert "mkdocs build --strict" in docs_yml

    assert "push:" in sync_yml
    assert "release:" in sync_yml
    assert "chore/docs-explorer-sync" in sync_yml
    assert "docs-feature-sync" in sync_yml

    for name, text in (("docs.yml", docs_yml), ("docs-sync-on-merge.yml", sync_yml)):
        on_block = re.sub(r"(?m)^\s*#.*$", "", text.split("\njobs:", 1)[0])
        assert "'**'" not in on_block and '"**"' not in on_block, name
        assert not re.search(r"\bdev\b", on_block), f"{name} must not trigger on dev"


def test_full_docs_sync_passes_when_index_fresh() -> None:
    # Verify check_docs_sync succeeds cleanly when repo index and parity are current.
    res = check_docs_sync(REPO_ROOT)
    assert res["ok"], f"check_docs_sync failed: {res}"


def test_explorer_sync_scans_nested_guides_html_and_skips_symlinks(tmp_path: Path) -> None:
    """check_explorer_feature_sync scans docs_src/landing/guides/*.html recursively and skips symlinks."""
    pkg = tmp_path / "mypkg"
    pkg.mkdir()
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "alpha.py").write_text("x = 1\n", encoding="utf-8")

    landing = tmp_path / "docs_src" / "landing"
    guides = landing / "guides"
    guides.mkdir(parents=True)
    (landing / "index.html").write_text(
        '<button data-view="overview"></button><section id="view-overview"></section>',
        encoding="utf-8",
    )
    (guides / "leaky.html").write_text(
        "<p>bad path /Users/alice/secret</p>", encoding="utf-8"
    )
    outside = tmp_path / "outside.html"
    outside.write_text("<p>clean</p>", encoding="utf-8")
    (guides / "sym.html").symlink_to(outside)

    manifest = {
        "schema_version": 1,
        "explorer_entry": "docs_src/landing/index.html",
        "tabs": [
            {"id": "overview", "label": "Overview", "modules": ["mypkg.alpha"]},
        ],
        "integrated_features": [],
    }
    (tmp_path / "docs_src" / "explorer-features.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )

    report = check_explorer_feature_sync(tmp_path)
    assert not report.ok
    assert any("leaky.html" in hit for hit in report.exposure_hits)
