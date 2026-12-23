"""comm_graph — Layer 1 Standard Communications Graph Template Engine.

Provides the generic, zero-dependency, offline-safe HTML viewer template and
``agent-comm-graph/v1`` validator for ``agentteams`` and downstream project teams.
Downstream projects consume this module as their canonical Layer 1 baseline and
layer domain-specific exporters, motif interpreters, and branding on top.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import html
import json
from pathlib import Path
import re
from typing import Any

#: Supported schema identifier for Layer 1 communication graph datasets.
SCHEMA_VERSION: str = "agent-comm-graph/v1"

#: Default bundled Layer 1 HTML viewer template path.
DEFAULT_TEMPLATE_PATH: Path = Path(__file__).resolve().parent / "comm_graph_template.html"

#: Backward-compatible alias matching reference preview scripts.
DEFAULT_TEMPLATE: Path = DEFAULT_TEMPLATE_PATH

_HOME_PATH_RE = re.compile(r"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|[A-Za-z]:\\\\Users\\\\[A-Za-z0-9._-]+\\\\)")
_EXTERNAL_URL_RE = re.compile(r"https?://(?!www\.w3\.org/2000/svg\b)", re.IGNORECASE)


def validate_dataset(ds: dict[str, Any], *, max_edge_label: int = 18) -> None:
    """Validate structural integrity and OPSEC invariants of an ``agent-comm-graph/v1`` dataset.

    Edge labels longer than *max_edge_label* characters are truncated in place to
    ``max_edge_label - 1`` characters plus ``"…"``.

    Args:
        ds: Candidate ``agent-comm-graph/v1`` dataset mapping.
        max_edge_label: Maximum allowed rendered character length for ``edges[*].label``.

    Raises:
        ValueError: If *ds* violates required schema fields, lane/node/edge referential
            integrity, chapter/group ``nodeIds`` integrity, or Rule S-8 OPSEC home-path checks.
    """
    if not isinstance(ds, dict):
        raise ValueError("Dataset must be a dictionary.")
    if max_edge_label < 2:
        raise ValueError(f"max_edge_label must be >= 2, got {max_edge_label}")
    if ds.get("schema") != SCHEMA_VERSION:
        raise ValueError(f"Unsupported schema: {ds.get('schema')!r}; expected {SCHEMA_VERSION!r}")
    for key in ("id", "title", "lanes", "nodes"):
        val = ds.get(key)
        if not val:
            raise ValueError(f"Dataset missing required field {key!r}")

    lanes = ds["lanes"]
    nodes = ds["nodes"]
    if not isinstance(lanes, list) or not all(isinstance(item, dict) and item.get("id") for item in lanes):
        raise ValueError(f"Dataset {ds['id']!r} lanes must be a non-empty list of dicts with 'id'.")
    if not isinstance(nodes, list) or not all(isinstance(item, dict) and item.get("id") for item in nodes):
        raise ValueError(f"Dataset {ds['id']!r} nodes must be a non-empty list of dicts with 'id'.")

    lane_ids = {str(lane["id"]) for lane in lanes}
    node_ids: set[str] = set()
    for node in nodes:
        nid = str(node["id"])
        if nid in node_ids:
            raise ValueError(f"Duplicate node id {nid!r} in {ds['id']!r}")
        node_ids.add(nid)
        lane_ref = str(node.get("lane") or "")
        if lane_ref not in lane_ids:
            raise ValueError(f"Node {nid!r} references unknown lane {lane_ref!r}")

    edges = ds.get("edges", [])
    if not isinstance(edges, list):
        raise ValueError(f"Dataset {ds['id']!r} edges must be a list.")
    for edge in edges:
        if not isinstance(edge, dict):
            raise ValueError(f"Edge {edge!r} in {ds['id']!r} must be a dict.")
        src = str(edge.get("from") or "")
        dst = str(edge.get("to") or "")
        if src not in node_ids or dst not in node_ids:
            raise ValueError(f"Edge {edge!r} in {ds['id']!r} references unknown node")
        lbl = str(edge.get("label") or "")
        if len(lbl) > max_edge_label:
            edge["label"] = lbl[: max_edge_label - 1] + "…"

    interp = ds.get("interpretation")
    if isinstance(interp, dict):
        for ch in interp.get("chapters", []):
            if not isinstance(ch, dict):
                raise ValueError(f"Invalid chapter entry in {ds['id']!r}: {ch!r}")
            missing = [nid for nid in ch.get("nodeIds", []) if nid not in node_ids]
            if missing:
                raise ValueError(f"Chapter {ch.get('id')!r} has invalid nodeIds: {missing}")
        for grp in interp.get("groups", []):
            if not isinstance(grp, dict):
                raise ValueError(f"Invalid group entry in {ds['id']!r}: {grp!r}")
            missing = [nid for nid in grp.get("nodeIds", []) if nid not in node_ids]
            if missing:
                raise ValueError(f"Group {grp.get('id')!r} has invalid nodeIds: {missing}")

    serialized = json.dumps(ds, ensure_ascii=False)
    if _HOME_PATH_RE.search(serialized):
        raise ValueError(f"OPSEC violation: raw home path detected in dataset {ds['id']!r}")


def render_viewer_html(
    datasets: Sequence[dict[str, Any]],
    *,
    viewer_title: str = "Agent Communications Explorer (agent-comm-graph/v1)",
    app_heading: str = "Agent Communications Explorer",
    dataset_label: str = "Session:",
    template_path: Path = DEFAULT_TEMPLATE_PATH,
) -> str:
    """Render a standalone zero-dependency offline HTML viewer from the Layer 1 template.

    Args:
        datasets: Non-empty sequence of ``agent-comm-graph/v1`` dataset dicts.
        viewer_title: Document ``<title>`` text.
        app_heading: Top-level ``<h1>`` heading text.
        dataset_label: Label shown next to the dataset ``<select>`` switcher.
        template_path: Path to the HTML viewer template (defaults to :data:`DEFAULT_TEMPLATE_PATH`).

    Returns:
        Self-contained HTML document string with embedded JSON datasets and zero external
        resource URLs in the HTML/CSS/JS viewer shell.

    Raises:
        ValueError: If *datasets* is empty, any dataset fails :func:`validate_dataset`,
            template slots are missing, the HTML template shell embeds external URLs, or
            the rendered HTML violates Rule S-8 OPSEC home-path checks.
    """
    ds_list = list(datasets)
    if not ds_list:
        raise ValueError("At least one dataset is required")
    for ds in ds_list:
        validate_dataset(ds)

    tpl = Path(template_path).read_text(encoding="utf-8")
    if _EXTERNAL_URL_RE.search(tpl):
        raise ValueError("Offline violation: external http(s):// URL in viewer template shell")
    for label_val in (viewer_title, app_heading, dataset_label):
        if _EXTERNAL_URL_RE.search(str(label_val)):
            raise ValueError("Offline violation: external http(s):// URL in viewer header metadata")

    safe_json = json.dumps(ds_list, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")
    rendered, n1 = re.subn(
        r'<title id="viewer-title">.*?</title>',
        lambda _: f'<title id="viewer-title">{html.escape(viewer_title)}</title>',
        tpl,
        count=1,
        flags=re.S,
    )
    rendered, n2 = re.subn(
        r'<h1 id="app-heading">.*?</h1>',
        lambda _: f'<h1 id="app-heading">{html.escape(app_heading)}</h1>',
        rendered,
        count=1,
        flags=re.S,
    )
    rendered, n3 = re.subn(
        r'<span id="dataset-label">.*?</span>',
        lambda _: f'<span id="dataset-label">{html.escape(dataset_label)}</span>',
        rendered,
        count=1,
        flags=re.S,
    )
    rendered, n4 = re.subn(
        r'<script id="embedded-datasets" type="application/json">.*?</script>',
        lambda _: f'<script id="embedded-datasets" type="application/json">{safe_json}</script>',
        rendered,
        count=1,
        flags=re.S,
    )
    if (n1, n2, n3, n4) != (1, 1, 1, 1):
        raise ValueError(f"Template slot mismatch: {(n1, n2, n3, n4)}")

    if _HOME_PATH_RE.search(rendered):
        raise ValueError("OPSEC violation: raw home path in rendered HTML")
    return rendered


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for rendering a Layer 1 ``agent-comm-graph/v1`` HTML viewer.

    Args:
        argv: Optional CLI argument sequence (defaults to ``sys.argv[1:]``).

    Returns:
        Process exit code (``0`` on success).
    """
    ap = argparse.ArgumentParser(description="Render a Layer 1 standard agent-comm-graph/v1 HTML viewer.")
    ap.add_argument("--title", default="Agent Communications Explorer — Standard Template (agent-comm-graph/v1)")
    ap.add_argument("--heading", default="Agent Communications Explorer")
    ap.add_argument("--dataset-label", default="Session:")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("datasets", nargs="+", type=Path)
    args = ap.parse_args(list(argv) if argv is not None else None)

    loaded = [json.loads(p.read_text(encoding="utf-8")) for p in args.datasets]
    out_html = render_viewer_html(
        loaded,
        viewer_title=args.title,
        app_heading=args.heading,
        dataset_label=args.dataset_label,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(out_html, encoding="utf-8")
    print(f"[Layer 1] Rendered {len(loaded)} dataset(s) -> {args.out} ({len(out_html):,} bytes)")
    return 0


__all__ = [
    "DEFAULT_TEMPLATE",
    "DEFAULT_TEMPLATE_PATH",
    "SCHEMA_VERSION",
    "main",
    "render_viewer_html",
    "validate_dataset",
]
