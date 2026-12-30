"""prose_metrics.py — generic, bounded-pattern prose metrics CLI (#392 Item 6).

Counts configured prose markers (em-dashes per paragraph, semicolons, negation-assertion,
herald enumerations, filler openings, or project-supplied patterns) across Markdown or HTML
files matched by ``--glob``, with zero hard-coded paths.

Security & safety:
- Rejects regex patterns longer than :data:`MAX_PATTERN_LEN` or containing nested quantifiers
  (ReDoS guard); literal checks are matched with ``str.count`` / case-insensitive literal scan.
- With no ``--config``, reports default marker counts and exits ``0``.
- With thresholds configured via ``--config``, exits ``1`` when any file or aggregate metric
  exceeds its threshold, ``0`` otherwise.

Usage::

    python -m agentteams.prose_metrics --glob "chapters/*.md" --json
    python -m agentteams.prose_metrics --glob "docs/*.html" --config brief.json --json
"""

from __future__ import annotations

import argparse
import glob
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

#: Maximum allowed length for a user-supplied regex pattern (ReDoS guard).
MAX_PATTERN_LEN = 200
#: Maximum file size read per matched path (4 MiB).
MAX_FILE_BYTES = 4 * 1024 * 1024
#: Reject nested quantifiers such as ``(a+)+``, ``(.*)*``, ``([a-z]+){2,}``.
_NESTED_QUANTIFIER_RE = re.compile(r"\([^)]*[+*?}][^)]*\)\s*[+*{]")

#: Built-in default checks used when ``--config`` is omitted (report-only, threshold=None).
DEFAULT_CHECKS: tuple[dict[str, Any], ...] = (
    {"name": "em_dash_per_paragraph", "literal": "\u2014", "unit": "per_paragraph", "threshold": None},
    {"name": "semicolons", "literal": ";", "unit": "total", "threshold": None},
    {
        "name": "negation_assertion",
        "pattern": r"\bnot\s+(?:just|merely|only)\b[^.!?\n]{0,80}\bbut\b",
        "unit": "total",
        "threshold": None,
    },
    {
        "name": "herald_enumerations",
        "pattern": r"\b(?:first|second|third|finally),\s",
        "unit": "total",
        "threshold": None,
    },
    {
        "name": "filler_openings",
        "pattern": r"\b(?:it is important to note|in conclusion|this highlights)\b",
        "unit": "total",
        "threshold": None,
    },
)


class _HTMLTextExtractor(HTMLParser):
    """Strip HTML tags and ignore ``<script>`` / ``<style>`` blocks, preserving paragraph breaks."""

    _BLOCK_TAGS = frozenset({"p", "div", "li", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "tr", "br"})

    def __init__(self) -> None:
        super().__init__()
        self._skip = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in ("script", "style"):
            self._skip += 1
        elif t in self._BLOCK_TAGS and not self._skip:
            self._parts.append("\n\n")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in ("script", "style") and self._skip > 0:
            self._skip -= 1
        elif t in self._BLOCK_TAGS and not self._skip:
            self._parts.append("\n\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self._parts.append(data)

    def text(self) -> str:
        return "".join(self._parts)


def extract_prose(raw: str, *, suffix: str) -> str:
    """Extract plain prose text from Markdown or HTML content."""
    if suffix.lower() in (".html", ".htm"):
        parser = _HTMLTextExtractor()
        parser.feed(raw)
        parser.close()
        return parser.text()
    # Strip fenced code blocks from Markdown so code semicolons/dashes do not inflate prose counts.
    return re.sub(r"(?m)^(`{3,}|~{3,})[^\n]*\n[\s\S]*?^\1\s*$", "\n", raw)


def validate_pattern(pattern: str) -> re.Pattern[str]:
    """Compile a bounded regex pattern, raising ``ValueError`` on overly long or ReDoS-prone patterns."""
    if not isinstance(pattern, str) or not pattern:
        raise ValueError("pattern must be a non-empty string")
    if len(pattern) > MAX_PATTERN_LEN:
        raise ValueError(f"pattern exceeds maximum length of {MAX_PATTERN_LEN} characters")
    if _NESTED_QUANTIFIER_RE.search(pattern):
        raise ValueError(f"refusing potentially catastrophic nested-quantifier regex: {pattern!r}")
    try:
        return re.compile(pattern, re.IGNORECASE)
    except re.error as exc:
        raise ValueError(f"invalid regex {pattern!r}: {exc}") from exc


def load_checks(config_path: Path | None) -> tuple[list[dict[str, Any]], bool]:
    """Load check specifications from ``config_path`` (or defaults when ``None``).

    Returns ``(checks, has_thresholds)``. Accepts either a standalone JSON object/list of check
    dicts or a project brief JSON carrying ``voice_governance.mechanical_checks``.
    """
    if config_path is None:
        return [dict(c) for c in DEFAULT_CHECKS], False
    data = json.loads(config_path.read_text(encoding="utf-8"))
    raw_checks: Any
    if isinstance(data, list):
        raw_checks = data
    elif isinstance(data, dict):
        if isinstance(data.get("checks"), list):
            raw_checks = data["checks"]
        elif isinstance((data.get("voice_governance") or {}).get("mechanical_checks"), list):
            raw_checks = data["voice_governance"]["mechanical_checks"]
        else:
            raw_checks = []
    else:
        raise ValueError("config must be a JSON object or array of check specs")
    checks: list[dict[str, Any]] = []
    has_thresholds = False
    for idx, item in enumerate(raw_checks):
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or f"check_{idx + 1}").strip()
        unit = str(item.get("unit") or "total").strip()
        if unit not in ("total", "per_paragraph", "per_1k_words"):
            raise ValueError(f"unsupported unit {unit!r} for check {name!r}")
        thr = item.get("threshold")
        if thr is not None:
            thr = float(thr)
            has_thresholds = True
        entry: dict[str, Any] = {"name": name, "unit": unit, "threshold": thr}
        if "literal" in item and item["literal"]:
            entry["literal"] = str(item["literal"])
        elif "pattern" in item and item["pattern"]:
            validate_pattern(str(item["pattern"]))
            entry["pattern"] = str(item["pattern"])
        else:
            raise ValueError(f"check {name!r} must specify 'literal' or 'pattern'")
        checks.append(entry)
    if not checks:
        return [dict(c) for c in DEFAULT_CHECKS], False
    return checks, has_thresholds


def measure_text(text: str, checks: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute paragraph/word counts and each configured metric over extracted prose text."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    words = re.findall(r"\b\w+\b", text)
    para_count = max(len(paragraphs), 1)
    word_count = len(words)
    metrics: dict[str, Any] = {}
    violations: list[dict[str, Any]] = []

    for chk in checks:
        if "literal" in chk:
            raw_count = text.lower().count(chk["literal"].lower())
        else:
            rx = validate_pattern(chk["pattern"])
            raw_count = len(rx.findall(text))
        unit = chk.get("unit", "total")
        if unit == "per_paragraph":
            value = round(raw_count / para_count, 4)
        elif unit == "per_1k_words":
            value = round((raw_count * 1000.0) / max(word_count, 1), 4)
        else:
            value = raw_count
        thr = chk.get("threshold")
        exceeded = thr is not None and value > thr
        metrics[chk["name"]] = {
            "count": raw_count,
            "value": value,
            "unit": unit,
            "threshold": thr,
            "exceeded": exceeded,
        }
        if exceeded:
            violations.append({"check": chk["name"], "value": value, "threshold": thr, "unit": unit})

    return {
        "paragraphs": len(paragraphs),
        "words": word_count,
        "metrics": metrics,
        "violations": violations,
    }


def run_metrics(patterns: list[str], *, config_path: Path | None = None) -> tuple[dict[str, Any], int]:
    """Measure all files matching ``patterns`` and return ``(report_dict, exit_code)``."""
    checks, _has_thresholds = load_checks(config_path)
    matched_paths: list[Path] = []
    seen: set[Path] = set()
    for pat in patterns:
        for hit in sorted(glob.glob(pat, recursive=True)):
            p = Path(hit)
            if p.is_file() and p not in seen:
                seen.add(p)
                matched_paths.append(p)

    files_report: dict[str, Any] = {}
    total_violations = 0
    for path in matched_paths:
        raw_bytes = path.read_bytes()
        if len(raw_bytes) > MAX_FILE_BYTES:
            raise ValueError(f"{path} exceeds maximum size of {MAX_FILE_BYTES} bytes")
        prose = extract_prose(raw_bytes.decode("utf-8", errors="replace"), suffix=path.suffix)
        res = measure_text(prose, checks)
        files_report[path.as_posix()] = res
        total_violations += len(res["violations"])

    report = {
        "files_scanned": len(matched_paths),
        "violations": total_violations,
        "files": files_report,
    }
    return report, (1 if total_violations > 0 else 0)


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for ``python -m agentteams.prose_metrics``."""
    parser = argparse.ArgumentParser(
        prog="python -m agentteams.prose_metrics",
        description="Count configured prose markers across Markdown/HTML files with bounded patterns.",
    )
    parser.add_argument("--glob", dest="globs", action="append", required=True,
                        help="Glob pattern(s) matching Markdown or HTML files to measure (repeatable).")
    parser.add_argument("--config", type=Path, default=None,
                        help="Optional JSON config or project brief with voice_governance.mechanical_checks.")
    parser.add_argument("--json", action="store_true", dest="as_json",
                        help="Emit machine-readable JSON output.")
    args = parser.parse_args(argv)
    try:
        report, rc = run_metrics(args.globs, config_path=args.config)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if args.as_json:
        print(json.dumps(report, indent=2))
    else:
        print(f"prose_metrics: scanned {report['files_scanned']} file(s), {report['violations']} violation(s)")
        for fname, info in report["files"].items():
            summary = ", ".join(f"{k}={v['value']}" for k, v in info["metrics"].items())
            print(f"  {fname}: {summary}")
    return rc


__all__ = [
    "DEFAULT_CHECKS",
    "MAX_FILE_BYTES",
    "MAX_PATTERN_LEN",
    "extract_prose",
    "load_checks",
    "main",
    "measure_text",
    "run_metrics",
    "validate_pattern",
]


if __name__ == "__main__":
    raise SystemExit(main())
