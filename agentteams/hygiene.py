"""hygiene.py — Provenance-scoped deliverable AST hygiene linter (``--check-hygiene``).

Enforces ``CH-32`` / ``BH-12`` / ``CH-05`` against Code-as-Content embedding and
unlinked sibling declarative stores across all git-tracked non-test ``.py`` files
and asset directories, strictly honoring ``CH-30`` (*No Exemption Without
Provenance*: zero filename-glob triggers or exemptions).

Surface separation:
    This module inspects deliverable source code and asset directories ONLY.
    Cross-surface agent control-plane checks live exclusively in :mod:`agentteams.doctor`.

Exit codes (CLI / pre-commit):
    ``0``  Clean — zero hygiene findings.
    ``1``  Findings detected (or unreadable target root).

Pre-commit invocation::

    agentteams --check-hygiene --project .
    python -m agentteams.hygiene --project . --json
"""

from __future__ import annotations

import argparse
import ast
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from agentteams.atomicio import read_regular_nofollow

_LOG = logging.getLogger(__name__)

#: Maximum bytes read per source/asset file (8 MiB).
MAX_FILE_BYTES = 8 * 1024 * 1024
#: Maximum bytes read from a ``.bib`` header when checking generator provenance.
_BIB_HEADER_BYTES = 4096

_SKIP_WALK_DIRS: frozenset[str] = frozenset({
    ".git", "__pycache__", ".venv", "venv", ".tox", ".nox",
    ".mypy_cache", ".pytest_cache", ".ruff_cache", "node_modules",
    "dist", "build", ".eggs",
})
_TEST_DIR_NAMES: frozenset[str] = frozenset({"tests", "test"})

_ARGPARSE_CALL_ATTRS: frozenset[str] = frozenset({
    "add_argument", "add_parser", "add_argument_group", "add_mutually_exclusive_group",
})
_DIAGNOSTIC_CALL_ATTRS: frozenset[str] = frozenset({
    "append", "extend", "warn", "warning", "error", "info", "debug",
    "exception", "critical", "print", "write",
})
_DIAGNOSTIC_CALL_NAMES: frozenset[str] = frozenset({"print"})
_SCHEMA_DICT_KEYS: frozenset[str] = frozenset({
    "description", "help", "summary", "common_patterns", "api_surface",
})
_TEMPLATE_PLACEHOLDER_RE = re.compile(r"\{[A-Z][A-Z0-9_]*\}")

_CODE_OR_UI_MARKERS: tuple[str, ...] = (
    "function(", "document.getElementById", "#!/", "const ", "def ", "class ",
    "<!--", "AGENTTEAMS:",
)
_SENTENCE_RE = re.compile(r"[A-Za-z][^.!?]*[.!?](?:\s|$)")
_LATEX_TABULAR_RE = re.compile(r"\\begin\{tabular\}.*?\\end\{tabular\}", re.DOTALL)
_HTML_TABLE_RE = re.compile(r"<table\b[^>]*>.*?</table>", re.IGNORECASE | re.DOTALL)
_HTML_TR_TD_RE = re.compile(r"<tr\b[^>]*>.*?<td\b", re.IGNORECASE | re.DOTALL)
_GENERATOR_COMMENT_RE = re.compile(
    r"(?:generated\s+(?:from|by)|auto-?generated|do\s+not\s+edit|@comment\s*\{\s*generated)",
    re.IGNORECASE,
)
_PARITY_FN_RE = re.compile(r"def\s+[A-Za-z0-9_]*parity[A-Za-z0-9_]*\s*\(", re.IGNORECASE)
_MANIFEST_NAMES: tuple[str, ...] = (
    "manifest.json", "bibliography-manifest.json", "provenance.json",
)


@dataclass(frozen=True)
class HygieneFinding:
    """One deterministic deliverable hygiene finding."""

    rule_id: str
    detector: str
    file: str
    line: int
    end_line: int
    message: str
    remediation: str


@dataclass
class HygieneReport:
    """Result of running ``--check-hygiene`` on a repository."""

    project_root: str
    scanned_py_files: int
    scanned_asset_pairs: int
    findings: list[HygieneFinding] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        """Return True when zero hygiene findings were detected."""
        return not self.findings

    def as_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable report dictionary."""
        return {
            "ok": self.ok,
            "project_root": self.project_root,
            "scanned_py_files": self.scanned_py_files,
            "scanned_asset_pairs": self.scanned_asset_pairs,
            "finding_count": len(self.findings),
            "findings": [asdict(f) for f in self.findings],
        }


def _require_root(project_root: Path | str) -> Path:
    if not isinstance(project_root, (Path, str)):
        raise TypeError(f"project_root must be Path or str, got {type(project_root).__name__}")
    root = Path(project_root).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"project root does not exist: {root}")
    return root


def _read_text_safe(path: Path, max_bytes: int = MAX_FILE_BYTES) -> str | None:
    try:
        raw = read_regular_nofollow(path, max_bytes)
    except (OSError, ValueError):
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _load_pyproject_testpaths(root: Path) -> tuple[Path, ...]:
    """Read pytest ``testpaths`` from ``pyproject.toml`` when present (directory provenance)."""
    pyproject = root / "pyproject.toml"
    if pyproject.is_symlink() or not pyproject.is_file():
        return ()
    text = _read_text_safe(pyproject, max_bytes=1024 * 1024)
    if text is None:
        return ()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        return ()
    pytest_cfg = data.get("tool", {}).get("pytest", {}).get("ini_options", {})
    raw_paths = pytest_cfg.get("testpaths")
    if isinstance(raw_paths, str):
        raw_paths = [raw_paths]
    if not isinstance(raw_paths, list):
        return ()
    resolved: list[Path] = []
    for item in raw_paths:
        if not isinstance(item, str) or not item.strip():
            continue
        cand = (root / item.strip()).resolve()
        if cand.is_relative_to(root):
            resolved.append(cand)
    return tuple(resolved)


def _is_test_provenance(rel: Path, abs_path: Path, testpaths: tuple[Path, ...]) -> bool:
    """Exclude tests strictly by directory/manifest provenance (CH-30; never by filename globs)."""
    if any(part in _TEST_DIR_NAMES for part in rel.parts[:-1]):
        return True
    resolved = abs_path.resolve()
    return any(resolved == tp or resolved.is_relative_to(tp) for tp in testpaths)


def _git_tracked_files(root: Path) -> list[str] | None:
    """Return git-tracked repo-relative POSIX paths, or None if unavailable/empty."""
    if not (root / ".git").exists() or shutil.which("git") is None:
        return None
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z"],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    entries = [p for p in proc.stdout.decode("utf-8", errors="surrogateescape").split("\x00") if p]
    return entries if entries else None


def _walk_repo_files(root: Path) -> list[str]:
    """Walk regular non-symlinked files under *root* when git tracking is absent."""
    collected: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        cur = Path(dirpath)
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d in _SKIP_WALK_DIRS or d.endswith(".egg-info"):
                continue
            dp = cur / d
            if dp.is_symlink():
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs
        for fname in sorted(filenames):
            fp = cur / fname
            if fp.is_symlink():
                continue
            try:
                rel = fp.relative_to(root).as_posix()
            except ValueError as exc:
                _LOG.debug("skipping path outside root %s: %s", fp, exc)
                continue
            collected.append(rel)
    return collected


def _discover_files(root: Path) -> tuple[list[tuple[str, Path]], list[tuple[str, Path]], list[tuple[str, Path]]]:
    """Discover ``(non_test_py, all_py, all_files)`` with CH-30 directory provenance."""
    rel_paths = _git_tracked_files(root)
    if rel_paths is None:
        rel_paths = _walk_repo_files(root)
    testpaths = _load_pyproject_testpaths(root)

    non_test_py: list[tuple[str, Path]] = []
    all_py: list[tuple[str, Path]] = []
    all_files: list[tuple[str, Path]] = []
    for rel_str in sorted(set(rel_paths)):
        cand = root / rel_str
        if cand.is_symlink() or not cand.is_file():
            continue
        try:
            resolved = cand.resolve()
        except OSError as exc:
            _LOG.debug("skipping unresolvable %s: %s", rel_str, exc)
            continue
        if not resolved.is_relative_to(root):
            continue
        rel = Path(rel_str)
        all_files.append((rel_str, cand))
        if rel.suffix == ".py":
            all_py.append((rel_str, cand))
            if not _is_test_provenance(rel, cand, testpaths):
                non_test_py.append((rel_str, cand))
    return non_test_py, all_py, all_files


def _strip_docstrings(tree: ast.AST) -> None:
    """Remove ``body[0]`` string-literal docstrings from Module/ClassDef/FunctionDef/AsyncFunctionDef."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                node.body = node.body[1:]


def _mark_subtree(node: ast.AST, target: set[int]) -> None:
    for sub in ast.walk(node):
        target.add(id(sub))


def _collect_exclusions(tree: ast.AST) -> tuple[set[int], set[int]]:
    """Collect AST node ids excluded as dynamic templates or non-prose metadata.

    Returns:
        ``(dynamic_template_ids, prose_metadata_ids)``:
        - ``dynamic_template_ids`` applies to ALL detectors (JoinedStr with FormattedValue,
          ``.format(...)`` template receivers, ``%``-format LHS templates).
        - ``prose_metadata_ids`` additionally excludes ``argparse`` CLI help calls,
          diagnostic/logging append calls, and schema ``description``/``help``/``summary``
          dict entries for ``static-prose-ast``.
    """
    dynamic_ids: set[int] = set()
    prose_meta_ids: set[int] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr) and any(isinstance(v, ast.FormattedValue) for v in node.values):
            _mark_subtree(node, dynamic_ids)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            attr = node.func.attr
            if attr == "format":
                if isinstance(node.func.value, (ast.Constant, ast.BinOp)):
                    _mark_subtree(node.func.value, dynamic_ids)
            elif attr in _ARGPARSE_CALL_ATTRS:
                _mark_subtree(node, prose_meta_ids)
            elif attr in _DIAGNOSTIC_CALL_ATTRS:
                _mark_subtree(node, prose_meta_ids)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _DIAGNOSTIC_CALL_NAMES:
            _mark_subtree(node, prose_meta_ids)
        elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
            if isinstance(node.left, (ast.Constant, ast.BinOp)):
                _mark_subtree(node.left, dynamic_ids)
        elif isinstance(node, ast.Dict):
            for k, v in zip(node.keys, node.values):
                if isinstance(k, ast.Constant) and k.value in _SCHEMA_DICT_KEYS:
                    _mark_subtree(v, prose_meta_ids)

    return dynamic_ids, prose_meta_ids


def _static_str_value(node: ast.AST, skip_ids: set[int]) -> str | None:
    """Return static string value for Constant or constant-only ``+`` chain, else None."""
    if id(node) in skip_ids:
        return None
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr) and not any(isinstance(v, ast.FormattedValue) for v in node.values):
        parts = [v.value for v in node.values if isinstance(v, ast.Constant) and isinstance(v.value, str)]
        return "".join(parts)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        left = _static_str_value(node.left, skip_ids)
        right = _static_str_value(node.right, skip_ids)
        if left is not None and right is not None:
            return left + right
    return None


def _prose_metrics(text: str) -> tuple[int, int] | None:
    """Return ``(words, sentences)`` when *text* looks like natural-language prose, else None."""
    s = text.strip()
    if not s or any(marker in s for marker in _CODE_OR_UI_MARKERS):
        return None
    if _TEMPLATE_PLACEHOLDER_RE.search(s):
        return None
    words = len(s.split())
    sentences = len(_SENTENCE_RE.findall(s))
    return words, sentences


def _iter_static_strings(node: ast.AST, skip_ids: set[int]) -> list[tuple[int, int, str]]:
    """Yield ``(lineno, end_lineno, text)`` for static string nodes not in *skip_ids*."""
    found: list[tuple[int, int, str]] = []
    visited_binops: set[int] = set()

    for sub in ast.walk(node):
        if id(sub) in skip_ids or id(sub) in visited_binops:
            continue
        if isinstance(sub, ast.BinOp) and isinstance(sub.op, ast.Add):
            val = _static_str_value(sub, skip_ids)
            if val is not None:
                for inner in ast.walk(sub):
                    visited_binops.add(id(inner))
                found.append((sub.lineno, getattr(sub, "end_lineno", sub.lineno), val))
                continue
        if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
            found.append((sub.lineno, getattr(sub, "end_lineno", sub.lineno), sub.value))
        elif isinstance(sub, ast.JoinedStr) and not any(isinstance(v, ast.FormattedValue) for v in sub.values):
            val = _static_str_value(sub, skip_ids)
            if val is not None:
                found.append((sub.lineno, getattr(sub, "end_lineno", sub.lineno), val))
    return found


def _check_static_tabular(rel: str, tree: ast.AST, dynamic_ids: set[int]) -> list[HygieneFinding]:
    """Flag static multi-row LaTeX tabular or HTML table literals lacking runtime interpolation."""
    findings: list[HygieneFinding] = []
    for lineno, end_line, text in _iter_static_strings(tree, dynamic_ids):
        flagged = False
        for m in _LATEX_TABULAR_RE.finditer(text):
            rows = [seg for seg in m.group(0).split("\\\\") if "&" in seg]
            if len(rows) >= 2:
                findings.append(HygieneFinding(
                    rule_id="CH-32 / BH-12",
                    detector="static-tabular-literal",
                    file=rel,
                    line=lineno,
                    end_line=end_line,
                    message=(
                        f"Static multi-row LaTeX tabular literal ({len(rows)} data rows) embedded in Python code "
                        "without runtime interpolation."
                    ),
                    remediation=(
                        "Compute table rows dynamically from the canonical dataset/artifact and emit via an "
                        "interpolated template."
                    ),
                ))
                flagged = True
                break
        if flagged:
            continue
        for m in _HTML_TABLE_RE.finditer(text):
            body = m.group(0)
            if "escHtml(" in body or "${" in body:
                continue
            rows = _HTML_TR_TD_RE.findall(body)
            if len(rows) >= 2:
                findings.append(HygieneFinding(
                    rule_id="CH-32 / BH-12",
                    detector="static-tabular-literal",
                    file=rel,
                    line=lineno,
                    end_line=end_line,
                    message=(
                        f"Static multi-row HTML table literal ({len(rows)} rows) embedded in Python code "
                        "without runtime interpolation."
                    ),
                    remediation=(
                        "Compute table rows dynamically from the canonical dataset/artifact and emit via an "
                        "interpolated template."
                    ),
                ))
                break
    return findings


def _is_non_diagnostic_call(call: ast.Call) -> bool:
    if isinstance(call.func, ast.Attribute):
        return call.func.attr not in _DIAGNOSTIC_CALL_ATTRS and call.func.attr not in _ARGPARSE_CALL_ATTRS
    if isinstance(call.func, ast.Name):
        return call.func.id not in _DIAGNOSTIC_CALL_NAMES
    return True


def _check_prose_in_scope(rel: str, scope: ast.AST, skip_ids: set[int]) -> HygieneFinding | None:
    """Detect ``static-prose-ast`` inside one function or module assignment scope."""
    # 1. Non-diagnostic constructor/builder call trees assembling prose blocks
    # Count distinct Call nodes (not multiple strings in a single list argument of one Call).
    call_hits: list[tuple[int, int, int, int]] = []
    for node in ast.walk(scope):
        if not isinstance(node, ast.Call) or id(node) in skip_ids or not _is_non_diagnostic_call(node):
            continue
        direct_words = 0
        direct_sents = 0
        min_line = node.lineno
        max_line = getattr(node, "end_lineno", node.lineno)
        for arg in list(node.args) + [kw.value for kw in node.keywords]:
            # Only inspect direct string args or nested list/tuple/constant-add args (not nested Calls,
            # which are counted as their own Call nodes).
            if isinstance(arg, ast.Call):
                continue
            for lineno, end_line, val in _iter_static_strings(arg, skip_ids):
                metrics = _prose_metrics(val)
                if metrics is None:
                    continue
                words, sents = metrics
                if words >= 15 and sents >= 1:
                    direct_words += words
                    direct_sents += sents
                    min_line = min(min_line, lineno)
                    max_line = max(max_line, end_line)
        if direct_words >= 15 and direct_sents >= 1:
            call_hits.append((min_line, max_line, direct_words, direct_sents))
    if len(call_hits) >= 3:
        total_words = sum(item[2] for item in call_hits)
        total_sents = sum(item[3] for item in call_hits)
        if total_words >= 110 and total_sents >= 5:
            return HygieneFinding(
                rule_id="CH-32 / BH-12",
                detector="static-prose-ast",
                file=rel,
                line=min(item[0] for item in call_hits),
                end_line=max(item[1] for item in call_hits),
                message=(
                    f"Static multi-paragraph prose AST builder calls ({len(call_hits)} calls, "
                    f"{total_words} words, {total_sents} sentences) embedded in Python source."
                ),
                remediation=(
                    "Store document prose in declarative Markdown/JSON artifacts outside .py modules and "
                    "read/render it dynamically."
                ),
            )

    # 2. High-volume static prose literals or multi-block containers
    multi_blocks: list[tuple[int, int, int, int]] = []
    for lineno, end_line, val in _iter_static_strings(scope, skip_ids):
        metrics = _prose_metrics(val)
        if metrics is None:
            continue
        words, sents = metrics
        paras = len([p for p in val.strip().split("\n\n") if len(p.split()) >= 15])
        if words >= 1000 and paras >= 10 and sents >= 20:
            return HygieneFinding(
                rule_id="CH-32 / BH-12",
                detector="static-prose-ast",
                file=rel,
                line=lineno,
                end_line=end_line,
                message=(
                    f"Monolithic static prose literal ({words} words, {paras} paragraphs, "
                    f"{sents} sentences) embedded in Python source."
                ),
                remediation=(
                    "Move static prose content to external declarative files and load/render via templates."
                ),
            )
        if words >= 30 and sents >= 2:
            multi_blocks.append((lineno, end_line, words, sents))

    if len(multi_blocks) >= 6:
        total_words = sum(item[2] for item in multi_blocks)
        total_sents = sum(item[3] for item in multi_blocks)
        if total_words >= 500 and total_sents >= 15:
            return HygieneFinding(
                rule_id="CH-32 / BH-12",
                detector="static-prose-ast",
                file=rel,
                line=min(item[0] for item in multi_blocks),
                end_line=max(item[1] for item in multi_blocks),
                message=(
                    f"Static multi-paragraph prose payload ({len(multi_blocks)} blocks, "
                    f"{total_words} words, {total_sents} sentences) embedded in Python source."
                ),
                remediation=(
                    "Move static prose blocks to declarative content files outside Python modules."
                ),
            )
    return None


def _check_static_prose(rel: str, tree: ast.Module, skip_ids: set[int]) -> list[HygieneFinding]:
    findings: list[HygieneFinding] = []
    seen_ranges: set[tuple[int, int]] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            finding = _check_prose_in_scope(rel, node, skip_ids)
            if finding is not None:
                seen_ranges.add((finding.line, finding.end_line))
                findings.append(finding)
    # Inspect each top-level module statement independently so unrelated constants do not aggregate.
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        mod_finding = _check_prose_in_scope(rel, stmt, skip_ids)
        if mod_finding is not None and (mod_finding.line, mod_finding.end_line) not in seen_ranges:
            seen_ranges.add((mod_finding.line, mod_finding.end_line))
            findings.append(mod_finding)
    return findings


def _has_generator_contract(json_path: Path, bib_path: Path, stem: str) -> bool:
    """Return True when sibling ``.json``/``.bib`` declares a deterministic generator contract."""
    bib_text = _read_text_safe(bib_path, max_bytes=_BIB_HEADER_BYTES)
    if bib_text and _GENERATOR_COMMENT_RE.search(bib_text):
        return True
    json_text = _read_text_safe(json_path, max_bytes=1024 * 1024)
    if json_text:
        try:
            data = json.loads(json_text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            for key in ("generated_from", "generator", "_generated", "source_contract"):
                if data.get(key):
                    return True
    for manifest_name in _MANIFEST_NAMES:
        cand = json_path.parent / manifest_name
        if cand.is_symlink() or not cand.is_file():
            continue
        m_text = _read_text_safe(cand, max_bytes=512 * 1024)
        if m_text and f"{stem}.json" in m_text and f"{stem}.bib" in m_text:
            return True
    return False


def _has_parity_verifier(all_py: list[tuple[str, Path]], json_name: str, bib_name: str) -> bool:
    """Return True when tracked Python code or tests implement a parity check linking both files."""
    for _, py_path in all_py:
        text = _read_text_safe(py_path)
        if text is None:
            continue
        if json_name in text and bib_name in text:
            return True
        if _PARITY_FN_RE.search(text) and ".json" in text and ".bib" in text:
            return True
    return False


def _check_sibling_stores(
    all_files: list[tuple[str, Path]],
    all_py: list[tuple[str, Path]],
) -> tuple[list[HygieneFinding], int]:
    """Detect co-located ``<stem>.json`` + ``<stem>.bib`` pairs lacking generator/parity linkage."""
    by_dir_stem: dict[tuple[Path, str], dict[str, tuple[str, Path]]] = {}
    for rel_str, path in all_files:
        rel = Path(rel_str)
        if rel.suffix in (".json", ".bib"):
            by_dir_stem.setdefault((rel.parent, rel.stem), {})[rel.suffix] = (rel_str, path)

    findings: list[HygieneFinding] = []
    pair_count = 0
    for (_, stem), suffixes in sorted(by_dir_stem.items(), key=lambda item: str(item[0][0] / item[0][1])):
        if ".json" not in suffixes or ".bib" not in suffixes:
            continue
        pair_count += 1
        json_rel, json_path = suffixes[".json"]
        bib_rel, bib_path = suffixes[".bib"]
        if _has_generator_contract(json_path, bib_path, stem):
            continue
        if _has_parity_verifier(all_py, f"{stem}.json", f"{stem}.bib"):
            continue
        findings.append(HygieneFinding(
            rule_id="CH-32 / CH-05 / BH-12",
            detector="unlinked-sibling-store",
            file=json_rel,
            line=1,
            end_line=1,
            message=(
                f"Unlinked sibling declarative stores `{json_rel}` and `{bib_rel}` have no declared "
                "generator contract or tracked parity verifier."
            ),
            remediation=(
                f"Derive one file deterministically from the other with a provenance header, or add a "
                f"fail-closed parity check comparing `{stem}.json` and `{stem}.bib`."
            ),
        ))
    return findings, pair_count


def scan_hygiene(project_root: Path | str) -> HygieneReport:
    """Run provenance-scoped AST and sibling-store hygiene checks on *project_root*.

    Args:
        project_root: Repository root directory to inspect.

    Returns:
        :class:`HygieneReport` summarizing scanned counts and any findings.

    Raises:
        TypeError: If *project_root* is not a Path or str.
        FileNotFoundError: If *project_root* does not exist.
    """
    root = _require_root(project_root)
    non_test_py, all_py, all_files = _discover_files(root)
    findings: list[HygieneFinding] = []

    for rel_str, py_path in non_test_py:
        source = _read_text_safe(py_path)
        if source is None:
            continue
        try:
            tree = ast.parse(source, filename=rel_str)
        except SyntaxError as exc:
            _LOG.debug("skipping unparseable %s: %s", rel_str, exc)
            continue
        _strip_docstrings(tree)
        dynamic_ids, prose_meta_ids = _collect_exclusions(tree)
        findings.extend(_check_static_tabular(rel_str, tree, dynamic_ids))
        findings.extend(_check_static_prose(rel_str, tree, dynamic_ids | prose_meta_ids))

    pair_findings, pair_count = _check_sibling_stores(all_files, all_py)
    findings.extend(pair_findings)
    findings.sort(key=lambda f: (f.file, f.line, f.detector))

    return HygieneReport(
        project_root=str(root),
        scanned_py_files=len(non_test_py),
        scanned_asset_pairs=pair_count,
        findings=findings,
    )


def format_report(report: HygieneReport) -> str:
    """Format a :class:`HygieneReport` as human-readable text."""
    lines = [
        f"agentteams --check-hygiene — {report.project_root} "
        f"({report.scanned_py_files} non-test .py file(s), {report.scanned_asset_pairs} sibling pair(s))"
    ]
    if not report.findings:
        lines.append("  ✓  OK   0 hygiene finding(s).")
        return "\n".join(lines)
    for finding in report.findings:
        lines.append(
            f"  ✗  [{finding.rule_id}] {finding.detector} {finding.file}:{finding.line}-{finding.end_line}: "
            f"{finding.message}"
        )
        lines.append(f"       remediation: {finding.remediation}")
    lines.append(f"  ✗  {len(report.findings)} hygiene finding(s).")
    return "\n".join(lines)


def run_check_hygiene(project: str | None = None, *, as_json: bool = False) -> int:
    """CLI handler for ``agentteams --check-hygiene``."""
    try:
        report = scan_hygiene(Path(project or ".").resolve())
    except (FileNotFoundError, TypeError, OSError) as exc:
        if as_json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2))
        else:
            print(f"Error: {exc}", file=sys.stderr)
        return 1
    if as_json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(format_report(report))
    return 0 if report.ok else 1


def main(argv: list[str] | None = None) -> int:
    """Standalone CLI entry point (``python -m agentteams.hygiene``)."""
    parser = argparse.ArgumentParser(
        prog="python -m agentteams.hygiene",
        description="Provenance-scoped deliverable AST hygiene linter (CH-32 / BH-12 / CH-30).",
    )
    parser.add_argument("--project", default=".", help="Repository root to inspect (default: .)")
    parser.add_argument("--json", action="store_true", help="Emit JSON output on stdout")
    args = parser.parse_args(argv)
    return run_check_hygiene(args.project, as_json=bool(args.json))


__all__ = [
    "HygieneFinding",
    "HygieneReport",
    "format_report",
    "main",
    "run_check_hygiene",
    "scan_hygiene",
]

if __name__ == "__main__":
    raise SystemExit(main())
