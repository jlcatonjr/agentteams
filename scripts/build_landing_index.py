#!/usr/bin/env python3
"""Build the JSON index (`docs_src/landing/api-cli-index.json`) for the Obsidian Signal landing page.

Extracts:
  - Package metadata (version, description, license, URLs) from `pyproject.toml`.
  - Documented public API modules and symbols from `docs_src/api-reference/index.md`
    and each `docs_src/api-reference/<slug>.md`.
  - Documented CLI flags from `docs_src/cli-reference.md`.

Stdlib only. Location-agnostic: resolves paths from this script's own location.

    python3 scripts/build_landing_index.py          # write
    python3 scripts/build_landing_index.py --check  # exit 1 if out of date
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_SRC = REPO_ROOT / "docs_src"
API_DIR = DOCS_SRC / "api-reference"
CLI_DOC = DOCS_SRC / "cli-reference.md"
OUT_PATH = DOCS_SRC / "landing" / "api-cli-index.json"
REPO_URL = "https://github.com/jlcatonjr/agentteams"

_TABLE_ROW_RE = re.compile(
    r"^\|\s*\[`([^`]+)`\]\(([^)]+\.md)\)\s*\|\s*(.+?)\s*\|$"
)
_SOURCE_RE = re.compile(r">\s*\*Source:\s*`([^`]+)`\*")
_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_H3_CODE_RE = re.compile(r"^###\s+`([^`]+)`(?:\s*/\s*`([^`]+)`)?.*$")
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def _clean_md(text: str) -> str:
    """Strip inline markdown formatting to concise plain text."""
    text = _MD_LINK_RE.sub(r"\1", text)
    text = text.replace("`", "").replace("**", "").replace("*", "")
    return " ".join(text.split())


def _infer_kind(section: str, raw_sig: str) -> str:
    """Infer symbol kind from the parent section heading and signature."""
    sec = section.lower()
    name = raw_sig.split("(", 1)[0].strip()
    if "exception" in sec or "error" in sec or name.endswith(("Error", "Exception")):
        return "exception"
    if "class" in sec or "dataclass" in sec or "type" in sec:
        return "class"
    if "constant" in sec or "data" in sec or "variable" in sec:
        return "constant"
    if "function" in sec or "method" in sec or "helper" in sec or "(" in raw_sig:
        return "function"
    if name.isupper() and "_" in name:
        return "constant"
    if name[:1].isupper() and not name.isupper():
        return "class"
    return "function"


def _extract_first_paragraph(lines: list[str], start: int) -> str:
    """Extract the first prose paragraph starting at line index `start`."""
    para: list[str] = []
    i = start
    while i < len(lines):
        s = lines[i].strip()
        if not s:
            if para:
                break
            i += 1
            continue
        if s.startswith((">", "#", "---", "```", "|", "![", "<")):
            if para:
                break
            if s.startswith("```"):
                i += 1
                while i < len(lines) and not lines[i].strip().startswith("```"):
                    i += 1
            i += 1
            continue
        if s.startswith(("**Args", "**Returns", "**Raises", "**Behavior", "- ")):
            if para:
                break
            i += 1
            continue
        para.append(s)
        i += 1
    return _clean_md(" ".join(para))[:260]


def _parse_api_module(slug_md: str, mod_name: str, group: str, role: str) -> dict[str, Any]:
    """Parse one `docs_src/api-reference/<slug>.md` file into an index entry."""
    path = API_DIR / slug_md
    slug = slug_md[:-3]
    text = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""
    lines = text.splitlines()

    src_match = _SOURCE_RE.search(text)
    source_path = src_match.group(1) if src_match else ""
    if source_path and not (REPO_ROOT / source_path).exists():
        source_path = ""

    symbols: list[dict[str, Any]] = []
    current_section = ""
    for idx, line in enumerate(lines):
        m2 = _H2_RE.match(line)
        if m2:
            current_section = m2.group(1).strip()
            continue
        m3 = _H3_CODE_RE.match(line)
        if m3:
            raw_sig = m3.group(1).strip()
            sym_name = raw_sig.split("(", 1)[0].strip()
            if not sym_name or sym_name.startswith("--"):
                continue
            kind = _infer_kind(current_section, raw_sig)
            summary = _extract_first_paragraph(lines, idx + 1)
            symbols.append({
                "name": sym_name,
                "signature": raw_sig,
                "kind": kind,
                "summary": summary or role,
                "doc_href": f"./api-reference/{slug}/",
                "source_url": f"{REPO_URL}/blob/main/{source_path}" if source_path else "",
            })

    if not symbols:
        symbols.append({
            "name": mod_name,
            "signature": f"agentteams.{mod_name.replace('-', '_')}",
            "kind": "module",
            "summary": role,
            "doc_href": f"./api-reference/{slug}/",
            "source_url": f"{REPO_URL}/blob/main/{source_path}" if source_path else "",
        })

    return {
        "module": f"agentteams.{mod_name.replace('-', '_')}",
        "slug": slug,
        "group": group,
        "role": role,
        "doc_href": f"./api-reference/{slug}/",
        "source_path": source_path,
        "source_url": f"{REPO_URL}/blob/main/{source_path}" if source_path else "",
        "symbols": symbols,
    }


def _parse_api_index() -> list[dict[str, Any]]:
    """Parse `docs_src/api-reference/index.md` for all module groups and pages."""
    text = (API_DIR / "index.md").read_text(encoding="utf-8")
    modules: list[dict[str, Any]] = []
    seen_slugs: set[str] = set()
    current_group = "General"

    for line in text.splitlines():
        m2 = _H2_RE.match(line)
        if m2:
            current_group = m2.group(1).strip()
            continue
        mr = _TABLE_ROW_RE.match(line.strip())
        if mr:
            mod_name = mr.group(1).strip()
            slug_md = mr.group(2).strip()
            role = _clean_md(mr.group(3).strip())
            if slug_md in seen_slugs or not (API_DIR / slug_md).is_file():
                continue
            seen_slugs.add(slug_md)
            modules.append(_parse_api_module(slug_md, mod_name, current_group, role))

    return modules


def _parse_cli_flags() -> dict[str, Any]:
    """Extract documented CLI flags from `docs_src/cli-reference.md`."""
    text = CLI_DOC.read_text(encoding="utf-8")
    lines = text.splitlines()
    symbols: list[dict[str, Any]] = []
    seen: set[str] = set()

    for idx, line in enumerate(lines):
        m3 = _H3_CODE_RE.match(line)
        if not m3:
            continue
        primary = m3.group(1).strip()
        alias = m3.group(2).strip() if m3.group(2) else ""
        if not primary.startswith("-"):
            continue
        flag_name = primary.split()[0]
        if flag_name in seen:
            continue
        seen.add(flag_name)
        sig = f"{primary} / {alias}" if alias else primary
        summary = _extract_first_paragraph(lines, idx + 1)
        symbols.append({
            "name": flag_name,
            "signature": f"agentteams {sig}",
            "kind": "cli-flag",
            "summary": summary or f"CLI option {flag_name}.",
            "doc_href": "./cli-reference/",
            "source_url": f"{REPO_URL}/blob/main/build_team.py",
        })

    return {
        "module": "agentteams CLI",
        "slug": "cli-reference",
        "group": "CLI Reference",
        "role": "Command-line flags and modes for the `agentteams` entry point (`build_team.py`).",
        "doc_href": "./cli-reference/",
        "source_path": "build_team.py",
        "source_url": f"{REPO_URL}/blob/main/build_team.py",
        "symbols": symbols,
    }


def build_index() -> dict[str, Any]:
    """Assemble the full JSON payload for the landing page explorer."""
    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]
    api_modules = _parse_api_index()
    cli_module = _parse_cli_flags()
    modules = [cli_module, *api_modules]

    total_symbols = sum(len(m["symbols"]) for m in modules)
    return {
        "name": project["name"],
        "version": project["version"],
        "description": project["description"],
        "license": project.get("license", {}).get("text", "MIT"),
        "repo_url": REPO_URL,
        "site_url": project.get("urls", {}).get("Documentation", "https://jlcatonjr.github.io/agentteams/"),
        "stats": {
            "api_modules": len(api_modules),
            "cli_flags": len(cli_module["symbols"]),
            "total_symbols": total_symbols,
        },
        "modules": modules,
    }


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for generating or checking `docs_src/landing/api-cli-index.json`."""
    parser = argparse.ArgumentParser(description="Build docs_src/landing/api-cli-index.json")
    parser.add_argument("--check", action="store_true", help="Exit 1 if the index is missing or stale.")
    args = parser.parse_args(argv)

    payload = build_index()
    rendered = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

    if args.check:
        if not OUT_PATH.is_file():
            print(f"MISSING: {OUT_PATH.relative_to(REPO_ROOT)}", file=sys.stderr)
            return 1
        current = OUT_PATH.read_text(encoding="utf-8")
        if current != rendered:
            print(f"STALE: {OUT_PATH.relative_to(REPO_ROOT)} — run python3 scripts/build_landing_index.py", file=sys.stderr)
            return 1
        print(
            f"OK: {OUT_PATH.relative_to(REPO_ROOT)} is current "
            f"({payload['stats']['api_modules']} API modules, {payload['stats']['cli_flags']} CLI flags, "
            f"{payload['stats']['total_symbols']} symbols)"
        )
        return 0

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(rendered, encoding="utf-8")
    print(
        f"Wrote {OUT_PATH.relative_to(REPO_ROOT)} "
        f"({payload['stats']['api_modules']} API modules, {payload['stats']['cli_flags']} CLI flags, "
        f"{payload['stats']['total_symbols']} symbols)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
