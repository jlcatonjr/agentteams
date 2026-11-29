"""The install commands in the docs name the latest release.

README.md, SECURITY.md, the docs index, getting-started, the CLI reference and the release page each write
the release tag by hand in their install commands. Nothing updated them at a release, and by 1.3.3 they
named v1.0.1 and v1.2.2.
This test ties every such tag to ``capability_hints.LAST_RELEASE_TAG``, which a release pull request
already sets.

In README.md, SECURITY.md, STABILITY.md and every page under docs_src/ it checks these forms:
``agentteams.git@vX.Y.Z``, ``--branch vX.Y.Z``, ``agentteams-vX.Y.Z`` (a clone folder), ``tag -v vX.Y.Z``,
"today `vX.Y.Z`", "signed `vX.Y.Z` release" and "are at `vX.Y.Z`". It does not check the changelog, prose
that names an old release on purpose, or a tag written any other way. While ``LAST_RELEASE_TAG`` is a release candidate
the docs keep naming the last final release, so nothing is checked.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from agentteams.capability_hints import LAST_RELEASE_TAG

_ROOT = Path(__file__).resolve().parents[1]
_TAG = r"(v\d+\.\d+\.\d+(?:-rc\.\d+)?)"
_FORMS = tuple(re.compile(form.replace("TAG", _TAG)) for form in (
    r"agentteams\.git@TAG", r"--branch TAG", r"agentteams-TAG", r"tag -v TAG",
    r"today `TAG`", r"signed `TAG` release", r"are at `TAG`",
))


def _pages() -> list[Path]:
    roots = [_ROOT / name for name in ("README.md", "SECURITY.md", "STABILITY.md")]
    return [p for p in roots if p.exists()] + sorted((_ROOT / "docs_src").rglob("*.md"))


def stale_tags(text: str, current: str) -> list[tuple[int, str]]:
    """Return ``(line number, tag)`` for each install pin or "today" tag that is not ``current``."""
    found = []
    for number, line in enumerate(text.splitlines(), 1):
        for pattern in _FORMS:
            found += [(number, tag) for tag in pattern.findall(line) if tag != current and (number, tag) not in found]
    return found


def test_install_commands_name_the_latest_release() -> None:
    if "-rc." in LAST_RELEASE_TAG:
        pytest.skip("a release candidate: the docs keep naming the last final release")
    offenders = [f"{page.relative_to(_ROOT)}:{number}: {tag}" for page in _pages()
                 for number, tag in stale_tags(page.read_text(encoding="utf-8"), LAST_RELEASE_TAG)]
    assert not offenders, (f"these name a release other than {LAST_RELEASE_TAG} (capability_hints.LAST_RELEASE_TAG); "
                           "update them in the release pull request:\n" + "\n".join(offenders))


def test_the_check_finds_pins_and_today_tags() -> None:
    text = ('pip install "agentteams @ git+https://github.com/jlcatonjr/agentteams.git@v1.0.1"\n'
            "Install the latest signed release tag: today `v1.2.2`.\n"
            'pip install "agentteams[research] @ git+https://github.com/jlcatonjr/agentteams.git@v1.3.3"\n'
            "as #566 did for v1.2.1\n"
            "git clone --branch v1.2.0 https://github.com/jlcatonjr/agentteams.git agentteams-v1.2.0\n"
            "    tag -v v1.1.4 && pip install .\n"
            "Install the signed `v1.0.7` release. Today `main` and `release/1.3` are at `v1.3.2`.\n")
    assert stale_tags(text, "v1.3.3") == [(1, "v1.0.1"), (2, "v1.2.2"), (5, "v1.2.0"), (6, "v1.1.4"),
                                          (7, "v1.0.7"), (7, "v1.3.2")]
    assert any(page.name == "README.md" for page in _pages()) and len(_pages()) > 20
