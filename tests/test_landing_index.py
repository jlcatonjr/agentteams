"""Regression tests for the Obsidian Signal landing page index, hook, glossary, and exposure invariants."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

from docs_hooks.promote_landing import on_post_build

REPO_ROOT = Path(__file__).resolve().parents[1]
LANDING_DIR = REPO_ROOT / "docs_src" / "landing"


def test_landing_index_is_up_to_date() -> None:
    """`scripts/build_landing_index.py --check` must pass so api-cli-index.json never drifts."""
    res = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "build_landing_index.py"), "--check"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"api-cli-index.json is stale:\n{res.stdout}\n{res.stderr}"


def test_promote_landing_hook_promotes_and_unlinks(tmp_path: Path) -> None:
    """on_post_build promotes landing/index.html to root and unlinks the duplicate subpath HTML."""
    landing_dir = tmp_path / "landing"
    landing_dir.mkdir()
    (tmp_path / "index.html").write_text("old mkdocs index", encoding="utf-8")
    (landing_dir / "index.html").write_text("obsidian signal root", encoding="utf-8")
    (landing_dir / "controller.mjs").write_text("export {};", encoding="utf-8")

    on_post_build({"site_dir": str(tmp_path)})

    assert (tmp_path / "index.html").read_text(encoding="utf-8") == "obsidian signal root"
    assert not (landing_dir / "index.html").exists(), "duplicate /landing/index.html must be unlinked"
    assert (landing_dir / "controller.mjs").is_file(), "landing JS assets must remain intact"


def test_landing_glossary_terms_and_exposure() -> None:
    """Every <dfn data-term> in index.html must exist in runtime.mjs GLOSSARY, with zero local-path exposure."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")
    index_json = (LANDING_DIR / "api-cli-index.json").read_text(encoding="utf-8")

    terms = set(re.findall(r'<dfn\s+data-term="([^"]+)"', html))
    assert terms, "expected <dfn data-term=...> elements in docs_src/landing/index.html"
    missing = [t for t in sorted(terms) if f'"{t}"' not in runtime]
    assert not missing, f"missing GLOSSARY entries in runtime.mjs: {missing}"

    data = json.loads(index_json)
    assert data["stats"]["api_modules"] >= 150
    assert data["stats"]["cli_flags"] >= 150

    bad_patterns = (
        r"/Users/[A-Za-z0-9_-]+",
        r"/home/[A-Za-z0-9_-]+",
        r"C:\\Users\\[A-Za-z0-9_-]+",
        r"ghp_[A-Za-z0-9]{20,}",
        r"sk-[A-Za-z0-9]{20,}",
    )
    for name, text in (
        ("index.html", html),
        ("runtime.mjs", runtime),
        ("controller.mjs", controller),
        ("api-cli-index.json", index_json),
    ):
        for pat in bad_patterns:
            m = re.search(pat, text)
            assert m is None, f"public-site exposure pattern {pat!r} matched {m.group(0)!r} in {name}"


def test_landing_ux_patterns_and_action_taxonomy() -> None:
    """Landing page preserves 0px-drift grid dock, unobstructed click tooltips, and doc-link separation."""
    html = (LANDING_DIR / "index.html").read_text(encoding="utf-8")
    controller = (LANDING_DIR / "controller.mjs").read_text(encoding="utf-8")
    runtime = (LANDING_DIR / "runtime.mjs").read_text(encoding="utf-8")

    assert "overflow-wrap: anywhere;" in html
    assert "overflow-wrap: normal;" in html
    assert "grid-template-columns: repeat(9, minmax(0, 1fr));" in html
    assert "grid-template-columns: repeat(auto-fit, minmax(135px, 1fr));" in html
    assert ".dock-btn[data-rel=\"true\"] .rel-dot" in html
    assert "a.doc-link" in html
    assert "action-group-docs" in html
    assert "action-group-docs" in controller
    assert "action-group-docs" in runtime
    assert ':focus-visible' in controller
    assert "suppressTipUntil" in controller
    assert 'data-view="ci"' in html
    assert 'id="view-ci"' in html
    assert 'data-view="bus"' in html
    assert 'id="view-bus"' in html
    assert "evaluateCiCostModel" in runtime
    assert "evaluateLocalCiGate" in runtime
    assert "CI_MATRIX_ROWS" in runtime
    assert "BUS_NODES" in runtime
    assert "renderBusExplorerSvg" in runtime
    assert "renderCiView" in controller
    assert "redrawBusExplorer" in controller
