#!/usr/bin/env python3
"""Deterministic 2-page US Letter PDF generator for the Getting Started drop-in guides.

Reads only repo-local ``docs_src/landing/guides/*.html`` sources (refusing
symlinks and path traversal), renders them via headless Chromium/Playwright with
external network requests blocked, and emits exact 2-page US Letter PDFs
(``612x792 pt``):

- ``docs_src/landing/guides/agentteams-editor-setup-guide.pdf``
- ``docs_src/landing/guides/agentteams-startup-guide.pdf``

Use ``--check`` in browser-free CI to verify that both PDFs exist, start with
``%PDF-``, render as exactly 2 US Letter pages, and contain zero local home-path
leaks.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
GUIDES_DIR = REPO_ROOT / "docs_src" / "landing" / "guides"

GUIDE_STEMS = (
    "agentteams-editor-setup-guide",
    "agentteams-startup-guide",
)

EXPECTED_PAGES = 2
LETTER_WIDTH_PT = 612.0
LETTER_HEIGHT_PT = 792.0
LETTER_TOLERANCE_PT = 2.0

_HOME_PATH_RE = re.compile(
    rb"(?:/Users/[A-Za-z0-9._-]+/|/home/[A-Za-z0-9._-]+/|C:\\\\Users\\\\[A-Za-z0-9._-]+\\\\)"
)


def _safe_guide_path(stem: str, suffix: str) -> Path:
    if ".." in stem or "/" in stem or "\\" in stem:
        raise ValueError(f"Unsafe guide stem: {stem!r}")
    path = (GUIDES_DIR / f"{stem}{suffix}").resolve()
    guides_root = GUIDES_DIR.resolve()
    if guides_root not in path.parents:
        raise ValueError(f"Path escapes guides directory: {path}")
    if path.is_symlink():
        raise ValueError(f"Symlink refused: {path}")
    return path


def inspect_pdf(pdf_path: Path) -> tuple[int, tuple[float, float], int]:
    """Validate PDF magic header, exact 2-page count, US Letter size, and zero home-path leaks."""
    if pdf_path.is_symlink() or not pdf_path.is_file():
        raise ValueError(f"Expected regular PDF file at {pdf_path}")
    raw = pdf_path.read_bytes()
    if not raw.startswith(b"%PDF-"):
        raise ValueError(f"Invalid PDF header in {pdf_path}")
    if _HOME_PATH_RE.search(raw):
        raise ValueError(f"OPSEC violation: raw home path found in {pdf_path}")

    page_count: int
    box_w: float
    box_h: float

    try:
        from pypdf import PdfReader  # type: ignore[import-not-found]

        reader = PdfReader(str(pdf_path))
        page_count = len(reader.pages)
        mb = reader.pages[0].mediabox
        box_w = float(mb.width)
        box_h = float(mb.height)
    except ImportError:
        # Fallback parser: count `/Type /Page` (not `/Pages`) and inspect `/MediaBox`.
        page_matches = re.findall(rb"/Type\s*/Page(?![A-Za-z])", raw)
        page_count = len(page_matches)
        mb_match = re.search(
            rb"/MediaBox\s*\[\s*([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s+([0-9.]+)\s*\]",
            raw,
        )
        if not mb_match:
            raise ValueError(f"Could not parse /MediaBox in {pdf_path}")
        x0, y0, x1, y1 = (float(mb_match.group(i)) for i in range(1, 5))
        box_w = x1 - x0
        box_h = y1 - y0

    if page_count != EXPECTED_PAGES:
        raise ValueError(
            f"Expected exactly {EXPECTED_PAGES} pages in {pdf_path.name}, got {page_count}"
        )
    if (
        abs(box_w - LETTER_WIDTH_PT) > LETTER_TOLERANCE_PT
        or abs(box_h - LETTER_HEIGHT_PT) > LETTER_TOLERANCE_PT
    ):
        raise ValueError(
            f"Expected US Letter ({LETTER_WIDTH_PT}x{LETTER_HEIGHT_PT} pt) in {pdf_path.name}, "
            f"got {box_w:.1f}x{box_h:.1f} pt"
        )
    return page_count, (box_w, box_h), len(raw)


def render_guide_pdfs() -> list[tuple[str, int, tuple[float, float], int]]:
    """Render both committed HTML guides to exact 2-page US Letter PDFs via Playwright."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError(
            "Playwright is required to regenerate the guide PDFs. "
            "Install playwright and Chromium (`pip install playwright && playwright install chromium`), "
            "or run with `--check` in browser-free CI."
        ) from exc

    results: list[tuple[str, int, tuple[float, float], int]] = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            context = browser.new_context()
            page = context.new_page()

            def _block_external(route: Any) -> None:
                url = route.request.url
                if url.startswith(("about:", "data:")):
                    route.continue_()
                else:
                    route.abort()

            page.route("**/*", _block_external)

            for stem in GUIDE_STEMS:
                html_path = _safe_guide_path(stem, ".html")
                pdf_path = _safe_guide_path(stem, ".pdf")
                if not html_path.is_file():
                    raise FileNotFoundError(f"Missing guide HTML source: {html_path}")
                html_text = html_path.read_text(encoding="utf-8")
                page.set_content(html_text, wait_until="load")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(pdf_path),
                    format="Letter",
                    print_background=True,
                    prefer_css_page_size=True,
                )
                pages, dims, size = inspect_pdf(pdf_path)
                results.append((pdf_path.name, pages, dims, size))
        finally:
            browser.close()
    return results


def check_guide_pdfs() -> int:
    """Browser-free CI check verifying both HTML sources and generated PDFs."""
    for stem in GUIDE_STEMS:
        html_path = _safe_guide_path(stem, ".html")
        pdf_path = _safe_guide_path(stem, ".pdf")
        if not html_path.is_file():
            raise FileNotFoundError(f"Missing guide HTML source: {html_path}")
        if _HOME_PATH_RE.search(html_path.read_bytes()):
            raise ValueError(f"OPSEC violation: raw home path found in {html_path}")
        pages, (w, h), size = inspect_pdf(pdf_path)
        print(f"OK: {pdf_path.relative_to(REPO_ROOT)} ({pages} pages, {w:.0f}x{h:.0f} pt, {size:,} bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build or check the 2-page US Letter drop-in PDF guides."
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate both committed PDFs without launching a browser.",
    )
    args = parser.parse_args(argv)
    if args.check:
        return check_guide_pdfs()
    for name, pages, (w, h), size in render_guide_pdfs():
        print(f"Generated docs_src/landing/guides/{name} ({pages} pages, {w:.0f}x{h:.0f} pt, {size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
