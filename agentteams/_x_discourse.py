"""_x_discourse.py — Opt-in Layer-1 X-discourse toggle, rendering, and safe emission (Phase 2).

All X-discourse artifacts remain strictly opt-in (default False) so non-research
repositories never receive X-discourse files unless ``brief.json`` sets
``"x_discourse": true`` (or ``{"enabled": true}``) or the operator/agent passes
``--x-discourse`` on the CLI.

Layer-1 vs. Layer-2 path contract (aligned with ``researchteam x-discourse init``):
  - Inside ``output_dir`` (fence-merged via ``output_plan`` -> ``emit_all``):
    - ``references/x-discourse-extraction.reference.md``
    - ``<skill_dir>/x-discourse-sweep/SKILL.md`` (or ``references/x-discourse-sweep.reference.md``)
  - At ``project_root`` (via :func:`emit_project_artifacts`, symlink-refusing):
    - ``scripts/grok_x_worker.py`` — verbatim copy of ``agentteams/data/x-discourse-worker.py``
      (zero template interpolation, SHA-256 verified against :data:`WORKER_SHA256`)
    - ``bus/wave1-request.json`` — rendered create-if-absent only (never overwrites user wave configs)
    - ``requirements-xsearch.txt`` — rendered create-if-absent only (never overwrites user wheel hashes)
  - Never emitted at ``project_root``: ``bus/xsearch.config.json``, ``bus/budget_ledger.json``,
    ``bus/x-discourse-provenance.json``, or ``denylist.txt``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from agentteams import render
from agentteams.atomicio import _atomic_write_text, read_regular_nofollow

WORKER_SHA256 = "f89930329925513b2d5961901c545e95dbce5b079128a5cc062a68993a1ab80d"
WORKER_DATA_PATH = Path(__file__).resolve().parent / "data" / "x-discourse-worker.py"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"

EXTRACTION_REFERENCE_TEMPLATE = "domain/x-discourse-extraction.reference.template.md"
SWEEP_SKILL_TEMPLATE = "domain/x-discourse-sweep.skill.template.md"
WAVE_REQUEST_TEMPLATE = "domain/x-discourse-wave.request.template.json"
REQUIREMENTS_TEMPLATE = "domain/x-discourse-requirements.template.txt"

SKILL_SLUG = "x-discourse-sweep"
PROJECT_WORKER_REL = "scripts/grok_x_worker.py"
PROJECT_WAVE_REQUEST_REL = "bus/wave1-request.json"
PROJECT_REQUIREMENTS_REL = "requirements-xsearch.txt"

_MAX_WORKER_BYTES = 512 * 1024
_MAX_ARTIFACT_BYTES = 256 * 1024
_SURFACE_PARENTS = frozenset({".github", ".claude", ".agents", ".codex", ".goose", ".grok"})


def is_enabled(description: Mapping[str, Any]) -> bool:
    """Return True only when ``x_discourse`` is explicitly opted in (default False)."""
    val = description.get("x_discourse")
    if isinstance(val, bool):
        return val
    if isinstance(val, Mapping):
        return val.get("enabled", True) is True
    return False


def sweep_skill_description(project_name: str) -> str:
    """Return the canonical one-line YAML description for ``x-discourse-sweep/SKILL.md``."""
    label = (project_name or "").strip() or "this project"
    return (
        f"Run a confined, double-audited X-discourse and scholarly-literature discovery sweep "
        f"for {label} under Gate 6 wave batching, Rank 1-3 citation segregation, and C-4 authority Tier 6 isolation."
    )


def verify_worker_bytes() -> bytes:
    """Read ``agentteams/data/x-discourse-worker.py`` without symlinks and verify its SHA-256."""
    data = read_regular_nofollow(WORKER_DATA_PATH, _MAX_WORKER_BYTES)
    digest = hashlib.sha256(data).hexdigest()
    expected = WORKER_SHA256
    if digest != expected:
        raise RuntimeError(
            f"Packaged x-discourse-worker.py SHA-256 mismatch: expected {expected}, got {digest}"
        )
    return data


def _placeholder_map(manifest: Mapping[str, Any]) -> dict[str, str]:
    auto = manifest.get("auto_resolved_placeholders")
    pmap = {str(k): str(v) for k, v in auto.items()} if isinstance(auto, Mapping) else {}
    if manifest.get("project_name"):
        pmap.setdefault("PROJECT_NAME", str(manifest["project_name"]))
    if manifest.get("primary_output_dir"):
        pmap.setdefault("PRIMARY_OUTPUT_DIR", str(manifest["primary_output_dir"]))
    return pmap


def render_project_artifact(template_rel: str, manifest: Mapping[str, Any]) -> str:
    """Render a project-root X-discourse template with single-brace substitution."""
    template_path = TEMPLATES_DIR / template_rel
    template_text = read_regular_nofollow(template_path, _MAX_ARTIFACT_BYTES).decode("utf-8")
    rendered = render.resolve_placeholders(template_text, _placeholder_map(manifest))
    if template_rel == WAVE_REQUEST_TEMPLATE:
        parsed = json.loads(rendered)
        if not isinstance(parsed, dict) or parsed.get("operator_wave_signoff") is not False:
            raise ValueError(
                "Rendered wave1-request.json must remain fail-closed with operator_wave_signoff=false"
            )
    return rendered


def resolve_project_root(
    manifest: Mapping[str, Any],
    project_root: Path,
    output_dir: Path | None = None,
) -> Path:
    """Resolve the canonical project root for project-root X-discourse artifacts."""
    existing = manifest.get("existing_project_path")
    if isinstance(existing, str) and existing.strip():
        return Path(existing).resolve()
    resolved_root = project_root.resolve()
    if output_dir is not None:
        resolved_out = output_dir.resolve()
        if resolved_root == resolved_out:
            if resolved_out.name in ("agents", "recipes") and resolved_out.parent.name in _SURFACE_PARENTS:
                return resolved_out.parent.parent
            if resolved_out.name == ".agents":
                return resolved_out.parent
    return resolved_root


def _refuse_symlink_path(target: Path, root: Path) -> Path:
    """Ensure every path segment from *root* down to *target* is non-symlinked and inside *root*."""
    root_resolved = root.resolve()
    rel = Path(target)
    if rel.is_absolute():
        raise ValueError(f"X-discourse target must be relative to project root, got {target}")
    probe = root_resolved
    for part in rel.parts:
        probe = probe / part
        if probe.is_symlink():
            raise ValueError(f"Refusing symlink in X-discourse path: {probe}")
    resolved = probe.resolve()
    if not resolved.is_relative_to(root_resolved):
        raise ValueError(f"Resolved X-discourse path {resolved} escapes project root {root_resolved}")
    return resolved


def _emit_verified_worker(
    root: Path,
    *,
    dry_run: bool,
) -> tuple[str, Path]:
    target = _refuse_symlink_path(Path(PROJECT_WORKER_REL), root)
    worker_bytes = verify_worker_bytes()
    worker_text = worker_bytes.decode("utf-8")

    existing_bytes: bytes | None = None
    if target.exists():
        existing_bytes = read_regular_nofollow(target, _MAX_WORKER_BYTES)
    if existing_bytes == worker_bytes:
        return "unchanged", target

    action = "OVERWRITE" if existing_bytes is not None else "WRITE"
    if dry_run:
        print(f"[DRY RUN] {action} {target}")
        return "written", target

    _atomic_write_text(target, worker_text)
    written_bytes = read_regular_nofollow(target, _MAX_WORKER_BYTES)
    written_sha = hashlib.sha256(written_bytes).hexdigest()
    expected = WORKER_SHA256
    if written_sha != expected:
        raise RuntimeError(
            f"Written {target} SHA-256 mismatch: expected {expected}, got {written_sha}"
        )
    return "written", target


def _emit_create_if_absent_text(
    root: Path,
    rel_path: str,
    content: str,
    *,
    dry_run: bool,
    overwrite: bool,
) -> tuple[str, Path]:
    target = _refuse_symlink_path(Path(rel_path), root)
    if target.exists():
        if not overwrite:
            return "skipped", target
        existing = read_regular_nofollow(target, _MAX_ARTIFACT_BYTES).decode("utf-8")
        if existing == content:
            return "unchanged", target
        if dry_run:
            print(f"[DRY RUN] OVERWRITE {target}")
            return "written", target
        _atomic_write_text(target, content)
        return "written", target

    if dry_run:
        print(f"[DRY RUN] WRITE {target}")
        return "written", target
    _atomic_write_text(target, content)
    return "written", target


def emit_project_artifacts(
    manifest: Mapping[str, Any],
    project_root: Path,
    *,
    output_dir: Path | None = None,
    dry_run: bool = False,
    overwrite: bool = False,
) -> dict[str, list[str]]:
    """Emit opt-in project-root X-discourse artifacts (worker, wave1-request, requirements).

    No-op when ``manifest.get("x_discourse")`` is falsy so non-opt-in projects
    never receive any X-discourse files.
    """
    summary: dict[str, list[str]] = {"written": [], "unchanged": [], "skipped": []}
    if not manifest.get("x_discourse"):
        return summary

    root = resolve_project_root(manifest, project_root, output_dir)

    status, target = _emit_verified_worker(root, dry_run=dry_run)
    summary[status].append(str(target))

    for rel_path, template_rel in (
        (PROJECT_WAVE_REQUEST_REL, WAVE_REQUEST_TEMPLATE),
        (PROJECT_REQUIREMENTS_REL, REQUIREMENTS_TEMPLATE),
    ):
        rendered = render_project_artifact(template_rel, manifest)
        status, target = _emit_create_if_absent_text(
            root, rel_path, rendered, dry_run=dry_run, overwrite=overwrite
        )
        summary[status].append(str(target))

    if not dry_run and summary["written"]:
        print(
            f"  ✓  X-discourse Layer-1 artifacts ({len(summary['written'])} written, "
            f"{len(summary['unchanged'])} unchanged, {len(summary['skipped'])} preserved)"
        )
    return summary
