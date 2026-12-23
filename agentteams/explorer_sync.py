"""explorer_sync.py — Fail-closed Obsidian Signal explorer & API docs synchronization checker.

Implements P1–P3 of the Automated Obsidian Explorer & API Documentation Sync Protocol:

* **P3 (Major-Feature Tab Registry):** Validates ``docs_src/explorer-features.json``
  against the HTML entry page (``docs_src/landing/index.html`` or ``docs_src/explorer/index.html``)
  and the repository's public Python modules and subpackages so no public subsystem can ship
  without either a dedicated landing-page tab in ``tabs[]`` or an explicit mapping in
  ``integrated_features[]``, and no removed module lingers as a stale entry.
* **Exposure Gate:** Fails closed if any explorer asset or manifest embeds local home paths
  (``/Users/...``, ``/home/...``, ``C:\\Users\\...``) or credential-shaped tokens.
* **P1/P2 Unified Docs Sync Check (``--check-docs-sync``):** Combines the feature-tab sync check
  with deterministic index freshness (``scripts/build_landing_index.py --check`` or
  ``scripts/build_api_site.py --check``) and API-reference parity
  (``scripts/check_api_doc_parity.py --check``) when present.

Stdlib only (reuses :func:`agentteams.atomicio.read_regular_nofollow`).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow

MANIFEST_REL = "docs_src/explorer-features.json"
MAX_MANIFEST_BYTES = 1_048_576
MAX_ASSET_BYTES = 8_388_608

_EXPLORER_ENTRY_CANDIDATES: tuple[str, ...] = (
    "docs_src/landing/index.html",
    "docs_src/explorer/index.html",
)
_IGNORED_PKG_DIRS: frozenset[str] = frozenset({
    "tests", "scripts", "docs", "docs_src", "examples", "plans", "references",
    "build", "dist", "tmp", "memories", "workSummaries", "docs_hooks",
})
_VIEW_ATTR_RE = re.compile(r"""data-view\s*=\s*["']([A-Za-z0-9_-]+)["']""")
_VIEW_ID_RE = re.compile(r"""id\s*=\s*["']view-([A-Za-z0-9_-]+)["']""")
_ARIA_VIEW_RE = re.compile(r"""aria-controls\s*=\s*["']view-([A-Za-z0-9_-]+)["']""")
_SAFE_REL_RE = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9._/-]{1,240}$")
_SAFE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_EXPOSURE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("macos-home", re.compile(r"/Users/[A-Za-z0-9_-]+")),
    ("linux-home", re.compile(r"/home/[A-Za-z0-9_-]+")),
    ("windows-home", re.compile(r"C:\\\\?Users\\\\?[A-Za-z0-9_-]+")),
    ("github-pat", re.compile(r"ghp_[A-Za-z0-9]{20,}")),
    ("api-sk-token", re.compile(r"sk-[A-Za-z0-9]{20,}")),
)


@dataclass
class ExplorerSyncReport:
    """Result of validating ``docs_src/explorer-features.json`` against the repository."""

    ok: bool
    project_root: str
    manifest_path: str
    explorer_entry: str = ""
    package_name: str = ""
    declared_tabs: list[str] = field(default_factory=list)
    html_views: list[str] = field(default_factory=list)
    missing_tab_views: list[str] = field(default_factory=list)
    missing_integrated_targets: list[str] = field(default_factory=list)
    unregistered_modules: list[str] = field(default_factory=list)
    stale_module_refs: list[str] = field(default_factory=list)
    exposure_hits: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return asdict(self)


def _safe_rel_path(project_root: Path, rel: str, label: str) -> Path:
    clean = rel.strip().replace("\\", "/")
    if not _SAFE_REL_RE.fullmatch(clean):
        raise ValueError(f"{label} must be a safe repo-relative path, got {rel!r}")
    root_res = project_root.resolve()
    target = (root_res / clean).resolve()
    try:
        target.relative_to(root_res)
    except ValueError as exc:
        raise ValueError(f"{label} escapes project_root: {rel!r}") from exc
    return target


def _read_utf8_nofollow(path: Path, max_bytes: int = MAX_ASSET_BYTES) -> str:
    return read_regular_nofollow(path, max_bytes).decode("utf-8")


def _discover_package(project_root: Path, configured: str | None = None) -> tuple[str, Path]:
    if configured is not None and configured.strip():
        pkg_name = configured.strip().rstrip("/")
        pkg_dir = _safe_rel_path(project_root, pkg_name, "package_dir")
        if not (pkg_dir / "__init__.py").is_file():
            raise ValueError(f"configured package_dir {pkg_name!r} has no __init__.py")
        return pkg_dir.name, pkg_dir

    candidates: list[Path] = []
    for child in sorted(project_root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        if child.name.startswith((".", "_")) or child.name in _IGNORED_PKG_DIRS:
            continue
        if (child / "__init__.py").is_file():
            candidates.append(child)
    if len(candidates) == 1:
        return candidates[0].name, candidates[0]
    if (project_root / "agentteams" / "__init__.py").is_file():
        return "agentteams", project_root / "agentteams"
    raise ValueError(
        f"cannot uniquely discover Python package directory under {project_root} "
        f"(found {[c.name for c in candidates]}); set package_dir in {MANIFEST_REL}"
    )


def _discover_public_modules(pkg_name: str, pkg_dir: Path) -> list[str]:
    """Return dotted names ``<pkg>.<mod>`` for all public top-level modules and subpackages."""
    found: set[str] = set()
    for py in pkg_dir.glob("*.py"):
        if py.is_symlink() or py.stem == "__init__" or py.stem.startswith("_"):
            continue
        found.add(f"{pkg_name}.{py.stem}")
    for sub in pkg_dir.iterdir():
        if sub.is_dir() and not sub.is_symlink() and not sub.name.startswith("_"):
            if (sub / "__init__.py").is_file():
                found.add(f"{pkg_name}.{sub.name}")
    return sorted(found)


def _module_ref_exists(project_root: Path, pkg_name: str, pkg_dir: Path, mod_ref: str) -> bool:
    """True if *mod_ref* resolves to an existing module, subpackage, or private module file."""
    clean = mod_ref.strip()
    if not clean or ".." in clean or "/" in clean or "\\" in clean:
        return False
    parts = clean.split(".")
    if parts[0] != pkg_name:
        candidate = project_root / Path(*parts)
        return candidate.with_suffix(".py").is_file() or (candidate / "__init__.py").is_file()
    rel_parts = parts[1:]
    if not rel_parts:
        return (pkg_dir / "__init__.py").is_file()
    target = pkg_dir.joinpath(*rel_parts)
    return target.with_suffix(".py").is_file() or (target / "__init__.py").is_file()


def _extract_html_views(html_text: str) -> set[str]:
    views: set[str] = set()
    views.update(_VIEW_ATTR_RE.findall(html_text))
    views.update(_VIEW_ID_RE.findall(html_text))
    views.update(_ARIA_VIEW_RE.findall(html_text))
    return views


def scan_public_exposure(paths: list[Path], project_root: Path) -> list[str]:
    """Scan *paths* for absolute home paths or credential-shaped tokens."""
    hits: list[str] = []
    root_res = project_root.resolve()
    for path in sorted(paths):
        if path.is_symlink() or not path.is_file():
            continue
        rel = str(path.resolve().relative_to(root_res))
        try:
            text = _read_utf8_nofollow(path, MAX_ASSET_BYTES)
        except (OSError, ValueError, UnicodeDecodeError) as exc:
            hits.append(f"{rel} [unreadable]: {exc}")
            continue
        for label, pat in _EXPOSURE_PATTERNS:
            m = pat.search(text)
            if m:
                hits.append(f"{rel} [{label}]: {m.group(0)}")
    return hits


def check_explorer_feature_sync(
    project_root: Path,
    *,
    manifest_rel: str = MANIFEST_REL,
) -> ExplorerSyncReport:
    """Validate ``docs_src/explorer-features.json`` against the explorer HTML and public modules."""
    root = project_root.resolve()
    manifest_path = _safe_rel_path(root, manifest_rel, "manifest_rel")
    report = ExplorerSyncReport(
        ok=False,
        project_root=str(root),
        manifest_path=str(manifest_path),
    )

    try:
        raw_manifest = _read_utf8_nofollow(manifest_path, MAX_MANIFEST_BYTES)
        manifest = json.loads(raw_manifest)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        report.errors.append(f"unreadable explorer-features manifest ({manifest_rel}): {exc}")
        return report

    if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
        report.errors.append("explorer-features.json must be a JSON object with schema_version == 1")
        return report

    entry_rel = manifest.get("explorer_entry")
    if not isinstance(entry_rel, str) or not entry_rel.strip():
        report.errors.append("explorer-features.json must declare non-empty string 'explorer_entry'")
        return report
    report.explorer_entry = entry_rel.strip()

    try:
        entry_path = _safe_rel_path(root, report.explorer_entry, "explorer_entry")
        entry_html = _read_utf8_nofollow(entry_path, MAX_ASSET_BYTES)
    except (OSError, ValueError, UnicodeDecodeError) as exc:
        report.errors.append(f"unreadable explorer_entry {report.explorer_entry!r}: {exc}")
        return report

    html_views = _extract_html_views(entry_html)
    report.html_views = sorted(html_views)

    tabs = manifest.get("tabs")
    integrated = manifest.get("integrated_features")
    if not isinstance(tabs, list) or not isinstance(integrated, list):
        report.errors.append("explorer-features.json must define list fields 'tabs' and 'integrated_features'")
        return report

    try:
        pkg_name, pkg_dir = _discover_package(root, manifest.get("package_dir"))
    except ValueError as exc:
        report.errors.append(str(exc))
        return report
    report.package_name = pkg_name

    covered_modules: set[str] = set()
    declared_tabs: list[str] = []
    seen_tab_ids: set[str] = set()

    for idx, tab in enumerate(tabs):
        if not isinstance(tab, dict):
            report.errors.append(f"tabs[{idx}] must be an object")
            continue
        tid = str(tab.get("id") or "").strip()
        label = str(tab.get("label") or "").strip()
        mods = tab.get("modules")
        cli_groups = tab.get("cli_groups")
        if not _SAFE_ID_RE.fullmatch(tid) or not label:
            report.errors.append(f"tabs[{idx}] must define valid 'id' and non-empty 'label'")
            continue
        if tid in seen_tab_ids:
            report.errors.append(f"duplicate tab id {tid!r} in tabs[]")
            continue
        seen_tab_ids.add(tid)
        declared_tabs.append(tid)
        if tid not in html_views:
            report.missing_tab_views.append(tid)
        has_mods = isinstance(mods, list) and any(isinstance(m, str) and m.strip() for m in mods)
        has_cli = isinstance(cli_groups, list) and any(isinstance(c, str) and c.strip() for c in cli_groups)
        if not (has_mods or has_cli):
            report.errors.append(f"tabs[{idx}] ({tid!r}) must list at least one module or cli_group")
            continue
        if isinstance(mods, list):
            for mod_ref in mods:
                if not isinstance(mod_ref, str) or not mod_ref.strip():
                    report.errors.append(f"tabs[{idx}] ({tid!r}) contains invalid module entry {mod_ref!r}")
                    continue
                clean_ref = mod_ref.strip()
                covered_modules.add(clean_ref)
                if not _module_ref_exists(root, pkg_name, pkg_dir, clean_ref):
                    report.stale_module_refs.append(clean_ref)

    report.declared_tabs = declared_tabs

    for idx, feat in enumerate(integrated):
        if not isinstance(feat, dict):
            report.errors.append(f"integrated_features[{idx}] must be an object")
            continue
        fname = str(feat.get("feature") or "").strip()
        target_tab = str(feat.get("integrated_in_tab") or "").strip()
        mods = feat.get("modules")
        if not fname or not _SAFE_ID_RE.fullmatch(target_tab):
            report.errors.append(f"integrated_features[{idx}] must define 'feature' and valid 'integrated_in_tab'")
            continue
        if target_tab not in html_views:
            report.missing_integrated_targets.append(f"{fname}->{target_tab}")
        if not isinstance(mods, list) or not mods:
            report.errors.append(f"integrated_features[{idx}] ({fname!r}) must define non-empty 'modules'")
            continue
        for mod_ref in mods:
            if not isinstance(mod_ref, str) or not mod_ref.strip():
                report.errors.append(f"integrated_features[{idx}] ({fname!r}) contains invalid module entry {mod_ref!r}")
                continue
            clean_ref = mod_ref.strip()
            covered_modules.add(clean_ref)
            if not _module_ref_exists(root, pkg_name, pkg_dir, clean_ref):
                report.stale_module_refs.append(clean_ref)

    exempt = {
        str(x).strip()
        for x in (manifest.get("exempt_internal_modules") or [])
        if isinstance(x, str) and x.strip()
    }
    public_modules = _discover_public_modules(pkg_name, pkg_dir)
    for pub in public_modules:
        if pub not in covered_modules and pub not in exempt:
            report.unregistered_modules.append(pub)

    asset_paths = [manifest_path, entry_path]
    for child in sorted(entry_path.parent.rglob("*")):
        if child.is_symlink() or not child.is_file():
            continue
        if child.suffix in {".html", ".mjs", ".js", ".json", ".css"}:
            asset_paths.append(child)
    report.exposure_hits = scan_public_exposure(asset_paths, root)

    report.ok = not (
        report.errors
        or report.missing_tab_views
        or report.missing_integrated_targets
        or report.unregistered_modules
        or report.stale_module_refs
        or report.exposure_hits
    )
    return report


def _run_script_check(script_path: Path, args: list[str], cwd: Path) -> dict[str, Any]:
    res = subprocess.run(
        [sys.executable, str(script_path), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )
    return {
        "script": str(script_path.relative_to(cwd)),
        "returncode": res.returncode,
        "ok": res.returncode == 0,
        "output": (res.stdout + ("\n" + res.stderr if res.stderr else "")).strip(),
    }


def check_docs_sync(project_root: Path) -> dict[str, Any]:
    """Run P1–P3 docs synchronization checks for *project_root* (fail-closed)."""
    root = project_root.resolve()
    manifest_file = root / MANIFEST_REL
    has_explorer = manifest_file.exists() or any((root / c).exists() for c in _EXPLORER_ENTRY_CANDIDATES)

    result: dict[str, Any] = {
        "ok": True,
        "project_root": str(root),
        "feature_sync": None,
        "subchecks": [],
        "errors": [],
    }

    if has_explorer:
        fs_report = check_explorer_feature_sync(root)
        result["feature_sync"] = fs_report.as_dict()
        if not fs_report.ok:
            result["ok"] = False

    for rel, args in (
        ("scripts/build_landing_index.py", ["--check"]),
        ("scripts/build_api_site.py", ["--check"]),
        ("scripts/check_api_doc_parity.py", ["--check"]),
    ):
        sp = root / rel
        if sp.is_file() and not sp.is_symlink():
            sub = _run_script_check(sp, args, root)
            result["subchecks"].append(sub)
            if not sub["ok"]:
                result["ok"] = False

    if not has_explorer and not result["subchecks"]:
        result["ok"] = False
        result["errors"].append(f"no explorer manifest ({MANIFEST_REL}) or doc-sync check scripts found under {root}")

    return result


def format_explorer_report(report: ExplorerSyncReport) -> str:
    """Format a human-readable summary of :class:`ExplorerSyncReport`."""
    lines = [
        f"EXPLORER FEATURE SYNC REPORT — {report.package_name or Path(report.project_root).name}",
        f"Manifest      : {report.manifest_path}",
        f"Explorer entry: {report.explorer_entry or '(unresolved)'}",
        f"Declared tabs : {', '.join(report.declared_tabs) or '(none)'}",
    ]
    if report.missing_tab_views:
        lines.append(f"FAIL missing HTML view(s) for tabs[]: {report.missing_tab_views}")
    if report.missing_integrated_targets:
        lines.append(f"FAIL missing target tab(s) for integrated_features[]: {report.missing_integrated_targets}")
    if report.unregistered_modules:
        lines.append(
            f"FAIL unregistered public module(s) ({len(report.unregistered_modules)}): "
            + ", ".join(report.unregistered_modules[:20])
            + (" ..." if len(report.unregistered_modules) > 20 else "")
        )
    if report.stale_module_refs:
        lines.append(f"FAIL stale module reference(s): {report.stale_module_refs}")
    if report.exposure_hits:
        lines.append(f"FAIL public-site exposure hit(s): {report.exposure_hits}")
    for err in report.errors:
        lines.append(f"FAIL error: {err}")
    lines.append(f"OVERALL: {'PASS' if report.ok else 'FAIL'}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for ``python -m agentteams.explorer_sync``."""
    parser = argparse.ArgumentParser(description="Check Obsidian explorer feature-tab & docs sync (P1-P3).")
    parser.add_argument("--project", type=Path, default=Path("."), help="Repository root (default: .)")
    parser.add_argument("--check", action="store_true", help="Exit 1 on any sync gap or exposure hit.")
    parser.add_argument("--full-docs-sync", action="store_true", help="Also run index & API doc parity checks.")
    parser.add_argument("--json", action="store_true", help="Emit JSON report.")
    args = parser.parse_args(argv)

    if args.full_docs_sync:
        res = check_docs_sync(args.project)
        if args.json:
            print(json.dumps(res, indent=2))
        else:
            if res["feature_sync"] is not None:
                fs = res["feature_sync"]
                print(format_explorer_report(ExplorerSyncReport(**fs)))
            for sub in res["subchecks"]:
                print(f"[{'PASS' if sub['ok'] else 'FAIL'}] {sub['script']}")
                if not sub["ok"] and sub["output"]:
                    print(sub["output"])
            for err in res["errors"]:
                print(f"FAIL: {err}")
        return 0 if res["ok"] else 1

    report = check_explorer_feature_sync(args.project)
    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(format_explorer_report(report))
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
