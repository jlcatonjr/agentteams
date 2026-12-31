"""Shorten a freshly rendered repo-root ``AGENTS.md`` so it fits Codex's 32 KiB read limit.

Two template-owned sections get a shorter body in ``AGENTS.md`` only (``CLAUDE.md`` and
``copilot-instructions.md`` keep the full text). Both keep their fence id and version, so a merge replaces the
body in place; a fence that merely vanished from the render would be kept on disk as an orphan.

* ``dev_merge_rule``: when the project has no ``.agentteams/dev-merge-authorization.json``, the authorization
  cannot be in force, so the body becomes :data:`DEV_MERGE_STUB_BODY`, which authorizes nothing. Presence
  alone decides: a file that is there but does not verify keeps the full rule, HALT and refusal terms included.
  ``agentteams --merge-pr`` reads the signed file, never this text, so the stub can only withhold a permission.
* ``agent_team``: each agent is listed by handle; ``@orchestrator`` keeps its line, which is an instruction.

The shared render step (``cli.render_pipeline``) calls :func:`slim_rendered_agents_md`, so ``--check`` and ``--update``
compare what is written; convert and interop call it BEFORE the adapter's ownership guard: after it,
the content may be another owner's on-disk file, which is never shortened here.

Exporting a team restores the full rule (:func:`expand_dev_merge_stub`), and a sync hub keeps its descriptions
(:func:`restore_roster_descriptions`). A first ``--sync-init`` or one-off interop from an ``AGENTS.md`` pin has no
source for them, so its target lists handles only.

Integrity-pinned (``agentteams/integrity.py``): it replaces a template-authoritative rule in every ``AGENTS.md``.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

#: The signed file whose presence keeps the full rule (``cli.dev_merge.AUTH_FILE_REL``; a test ties the two).
DEV_MERGE_AUTH_REL = ".agentteams/dev-merge-authorization.json"
#: The signed file whose presence keeps the full managed-merge rule (``cli.managed_merge.AUTH_FILE_REL``).
MANAGED_MERGE_AUTH_REL = ".agentteams/managed-merge-authorization.json"

#: The short body. It names no merge route and no permission, and does not say what is enough for any branch.
DEV_MERGE_STUB_BODY = """\
## Integration-branch merge authorization (a bounded constraint-relaxing authorization)

Not in force: `.agentteams/dev-merge-authorization.json` was absent when this file was rendered. This section authorizes
no merge; the GitHub management section and the gate's prompts apply in full. Once the operator has signed that file,
`agentteams --update --merge` restores the full rule.
"""

#: The short body when ``.agentteams/managed-merge-authorization.json`` is absent; authorizes nothing.
MANAGED_MERGE_STUB_BODY = """\
## Managed-repository merge authorization

Not in force (`.agentteams/managed-merge-authorization.json` absent); authorizes no merge.
"""

_INSTRUCTIONS_TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "copilot-instructions.template.md"
_HANDLE_LINE_RE = re.compile(r"^(- `@(?!orchestrator`)[A-Za-z0-9_-]+`) — [^\n]*$", re.MULTILINE)

#: The instructions template's own SECTION MANIFEST comment: its exact header line and table lines only.
#: The strip runs after placeholders are resolved, so a looser pattern would let a brief value holding a fake
#: opener swallow governance text up to the real comment's ``-->`` (security review).
TEMPLATE_MANIFEST_RE = re.compile(
    r"^<!--\nSECTION MANIFEST — copilot-instructions\.template\.md\n(?:\|[^\n]*\n)+-->[ \t]*\n(?:[ \t]*\n)*",
    re.MULTILINE)


def short_fence(fence_id: str, block: str) -> str:
    """The ``AGENTS.md`` short form of one fenced *block*, keeping its own BEGIN and END lines (so its version).

    Args:
        fence_id: The fence's section id.
        block: The exact fenced block, markers included.

    Returns:
        The short form; *block* unchanged for a section that has none. Idempotent.
    """
    if fence_id == "dev_merge_rule":
        begin, rest = block.split("\n", 1)
        return f"{begin}\n{DEV_MERGE_STUB_BODY}{rest[rest.rindex('<!--'):]}"
    if fence_id == "managed_merge_rule":
        begin, rest = block.split("\n", 1)
        return f"{begin}\n{MANAGED_MERGE_STUB_BODY}{rest[rest.rindex('<!--'):]}"
    if fence_id == "agent_team":
        return _HANDLE_LINE_RE.sub(r"\1", block)
    return block


def is_short_form_of(fence_id: str, short: str, full: str) -> bool:
    """Whether *short* is the ``AGENTS.md`` short form of *full* (surrounding whitespace ignored).

    A ``dev_merge_rule`` counts only when *full* is the shipped template's own text: the stub carries none of the
    original, so it could otherwise vouch for an edited rule.

    Args:
        fence_id: The fence's section id.
        short: The candidate short block.
        full: The candidate full block.

    Returns:
        True only when the two differ and shortening *full* gives *short*.
    """
    if fence_id == "dev_merge_rule" and full.strip() != template_dev_merge_block().strip():
        return False
    if fence_id == "managed_merge_rule" and full.strip() != template_managed_merge_block().strip():
        return False
    return short.strip() != full.strip() and short_fence(fence_id, full).strip() == short.strip()


def template_managed_merge_block() -> str:
    """The shipped template's full ``managed_merge_rule`` block (it holds no placeholder)."""
    from agentteams.fences import _extract_fenced_regions

    regions = _extract_fenced_regions(_INSTRUCTIONS_TEMPLATE.read_text(encoding="utf-8"))
    if not isinstance(regions, dict) or "managed_merge_rule" not in regions:
        raise ValueError(f"{_INSTRUCTIONS_TEMPLATE.name}: no managed_merge_rule section")
    return regions["managed_merge_rule"]


def template_dev_merge_block() -> str:
    """The shipped template's full ``dev_merge_rule`` block (it holds no placeholder).

    Returns:
        The fenced block, markers included.

    Raises:
        ValueError: The shipped template's fences do not parse or lack the section.
    """
    from agentteams.fences import _extract_fenced_regions

    regions = _extract_fenced_regions(_INSTRUCTIONS_TEMPLATE.read_text(encoding="utf-8"))
    if not isinstance(regions, dict) or "dev_merge_rule" not in regions:
        raise ValueError(f"{_INSTRUCTIONS_TEMPLATE.name}: no dev_merge_rule section")
    return regions["dev_merge_rule"]


def expand_dev_merge_stub(text: str) -> str:
    """Replace short dev-merge / managed-merge notices in an exported instruction file with the template's full rules.

    Args:
        text: An instruction file's content.

    Returns:
        *text*, unchanged when its fences do not parse or it does not hold a stub notice.
    """
    from agentteams.unfenced import validate_fences

    for sid, full_fn in (("dev_merge_rule", template_dev_merge_block),
                         ("managed_merge_rule", template_managed_merge_block)):
        if sid not in text:
            continue
        spans = validate_fences(text)
        for span in spans if not isinstance(spans, str) else []:
            block = text[span.start:span.end]
            full = full_fn()
            if span.sid == sid and is_short_form_of(span.sid, block, full):
                text = text[:span.start] + full.strip() + block[len(block.rstrip()):] + text[span.end:]
                break
    return text


def restore_roster_descriptions(pin_text: str, hub_text: str) -> tuple[str, list[str]]:
    """Give a pin's handle-only roster the descriptions the hub holds, so ``CLAUDE.md`` and Copilot keep them.

    Args:
        pin_text: The pin's deployed instructions.
        hub_text: The hub's current instructions.

    Returns:
        ``(text, notices)``; the notice says the descriptions are the hub's. *pin_text* is unchanged when either
        side's fences do not parse or no bare handle has a description in the hub.
    """
    from agentteams.fences import _extract_fenced_regions

    ours, hub = _extract_fenced_regions(pin_text), _extract_fenced_regions(hub_text)
    if not isinstance(ours, dict) or not isinstance(hub, dict) or "agent_team" not in ours:
        return pin_text, []
    known = {m.group(1): m.group(0) for m in _HANDLE_LINE_RE.finditer(hub.get("agent_team", ""))}
    roster = ours["agent_team"]
    full = "\n".join(known.get(line, line) for line in roster.split("\n"))
    if full == roster:
        return pin_text, []
    return pin_text.replace(roster, full, 1), [
        "agent_team: the pin's AGENTS.md lists handles only, so the descriptions are the hub's own"]


def slim_agents_md(content: str, project_root: Path) -> str:
    """Shorten a rendered ``AGENTS.md`` body for the project at *project_root*.

    Only exact spans from the strict fence parser are replaced. Text whose fences do not parse (a brief value or an
    imported file holding a stray marker) is returned unchanged: a looser match could run from the stray BEGIN to the
    real END and delete the governance sections between them (security review F1).

    Args:
        content: A fresh render (never an on-disk file).
        project_root: The directory holding ``AGENTS.md``.

    Returns:
        The shortened text.
    """
    from agentteams.unfenced import validate_fences

    spans = validate_fences(content)
    if isinstance(spans, str):
        return content
    wanted = {"agent_team"}
    if os.path.lexists(Path(project_root) / DEV_MERGE_AUTH_REL):  # a dangling link still counts as present
        content = expand_dev_merge_stub(content)  # an imported notice would be false here
        spans = validate_fences(content)
        if isinstance(spans, str):  # pragma: no cover - the template block is well formed
            return content
    else:
        wanted.add("dev_merge_rule")
    if not os.path.lexists(Path(project_root) / MANAGED_MERGE_AUTH_REL):
        wanted.add("managed_merge_rule")
    for span in sorted((s for s in spans if s.sid in wanted), key=lambda s: s.start, reverse=True):
        content = content[:span.start] + short_fence(span.sid, content[span.start:span.end]) + content[span.end:]
    return content


def slim_rendered_agents_md(rendered: list[tuple[str, str]], output_dir: Path) -> list[tuple[str, str]]:
    """Apply :func:`slim_agents_md` to the ``AGENTS.md`` among freshly rendered files.

    Args:
        rendered: ``(rel_path, content)`` pairs relative to *output_dir*.
        output_dir: The agents output directory.

    Returns:
        The pairs, every other file untouched.
    """
    return [(rel, slim_agents_md(text, Path(os.path.normpath(Path(output_dir) / rel)).parent)
             if Path(rel).name == "AGENTS.md" else text) for rel, text in rendered]


def strip_deployed_template_manifest(fresh: str, merged: str) -> str:
    """Drop the template's SECTION MANIFEST comment an older goose render left in a deployed ``AGENTS.md``.

    It sits outside every fence, so a merge keeps it forever although it is only a template-author's note.

    Args:
        fresh: The fresh render; nothing is dropped while it still carries the comment.
        merged: The merged content about to be written.

    Returns:
        *merged* without the first exact copy of the comment.
    """
    return merged if TEMPLATE_MANIFEST_RE.search(fresh) else TEMPLATE_MANIFEST_RE.sub("", merged, count=1)


__all__ = [
    "DEV_MERGE_AUTH_REL",
    "DEV_MERGE_STUB_BODY",
    "TEMPLATE_MANIFEST_RE",
    "expand_dev_merge_stub",
    "is_short_form_of",
    "restore_roster_descriptions",
    "short_fence",
    "slim_agents_md",
    "slim_rendered_agents_md",
    "strip_deployed_template_manifest",
    "template_dev_merge_block",
]
