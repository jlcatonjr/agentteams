"""MkDocs hook: promote the unified Obsidian Signal landing page to `_site/index.html`.

Copies `_site/landing/index.html` to `_site/index.html` and unlinks `_site/landing/index.html`
so relative `./` asset URLs only resolve from the site root and `/landing/` cannot serve
broken relative paths. Preserves `docs_src/index.md` and every existing MkDocs nav route.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def on_post_build(config: dict[str, Any]) -> None:
    """Promote `landing/index.html` to site root and remove the duplicate subpath HTML.

    Args:
        config: MkDocs build configuration mapping containing ``site_dir``.

    Returns:
        None.

    Raises:
        OSError: If reading, writing, or unlinking the built landing file fails.
    """
    site_dir = Path(config["site_dir"])
    landing = site_dir / "landing" / "index.html"
    if landing.is_file():
        (site_dir / "index.html").write_text(
            landing.read_text(encoding="utf-8"), encoding="utf-8"
        )
        landing.unlink()
