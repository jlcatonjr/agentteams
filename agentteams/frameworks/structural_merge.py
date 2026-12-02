"""Post-fence-merge steps that own unfenced structure (follow-ups #15 and #16).

Called once from :func:`agentteams.emit.emit_all`'s merge path, right after the fence merge and
the front-matter merge, for every merged file. Each step is a no-op for files it does not own:

* Goose recipes (``*.yaml``): the top-level ``sub_recipes`` and ``extensions`` keys are reconciled from the
  fresh render (:func:`agentteams.frameworks.goose_recipe_merge.reconcile_sub_recipes`, ``reconcile_extensions``).
* Every markdown agent file and goose recipe: an ``AGENTTEAMS-LEARNED`` block the fence merge
  dropped is carried back from the fresh render (which :func:`agentteams.emit.emit_all` already
  seeded from the on-disk file) — :func:`agentteams.learned_blocks.carry_block_text`.
* Instruction files (``CLAUDE.md``, ``AGENTS.md``, ``copilot-instructions.md``): a user region the template
  declares but the file predates is inserted empty, with its SECTION MANIFEST row
  (:func:`agentteams.user_regions.insert_missing_regions`).
* Repo-root ``AGENTS.md``: a remaining unfenced Constitutional Rules list beside the fenced
  baseline is reported on every run
  (:func:`agentteams.frameworks._agents_md_rules.duplicate_rules_notice`).
* Codex custom agents (``*.toml``): a ``model`` / ``model_reasoning_effort`` the brief now sets differently from the
  file is reported, never written (the file's top-level keys are kept, as a Claude ``model:`` line is; bl48-55).

Kept out of ``emit.py`` so that module stays clear of the CH-07 ceiling margin.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from agentteams.frameworks._agents_md_rules import duplicate_rules_notice
from agentteams.frameworks.goose_recipe_merge import (reconcile_extensions, reconcile_sub_recipes,
                                                      repair_misplaced_sections, repair_stranded_markers)
from agentteams.learned_blocks import carry_block_text
from agentteams.user_regions import insert_missing_regions


def post_merge_structural(rel_path: str, fresh: str, merged: str) -> tuple[str, list[str]]:
    """Apply the structural merge steps for *rel_path*.

    Args:
        rel_path: Output path relative to the agents directory.
        fresh: The fresh render of the file.
        merged: The fence-merged content about to be written.

    Returns:
        ``(content, notices)`` — *merged* (possibly reconciled) and any operator notices.
    """
    # Only agent files directly in the agents dir (emit already carried the block into `fresh`
    # for those alone); never references/, CLAUDE.md or AGENTS.md.
    notices: list[str] = []
    if "/" not in rel_path and Path(rel_path).name not in ("CLAUDE.md", "AGENTS.md"):
        merged, notices = carry_block_text(rel_path, fresh, merged)
    merged, added = insert_missing_regions(rel_path, fresh, merged)  # instruction files only
    notices += added
    if rel_path.endswith(".yaml"):
        merged, repaired = repair_stranded_markers(merged)  # before the span reconciles, which need the block intact
        notices += repaired
        merged, moved = repair_misplaced_sections(merged, fresh)
        notices += moved
        merged, more = reconcile_sub_recipes(fresh, merged)
        merged, grants = reconcile_extensions(fresh, merged)  # tool grants follow the template (@security)
        return merged, notices + list(more) + list(grants)
    if rel_path.endswith(".toml") and "/" not in rel_path:  # a Codex custom agent, never ../config.toml
        return merged, notices + codex_runtime_key_drift(fresh, merged)
    if Path(rel_path).name == "AGENTS.md":
        notice = duplicate_rules_notice(fresh, merged)
        return merged, notices + ([notice] if notice else [])
    return merged, notices


def codex_runtime_key_drift(fresh: str, merged: str) -> list[str]:
    """Report each ``model`` / ``model_reasoning_effort`` the fresh Codex render sets differently from the merged file.

    The fence merge keeps a TOML file's top-level keys, so a brief change to either would otherwise reach new teams
    only, with nothing said. Reported, not written: adopt it by hand or with ``--overwrite``.

    Args:
        fresh: The fresh render.
        merged: The fence-merged content about to be written.

    Returns:
        One notice per differing key (none when either side is not TOML).
    """
    from agentteams.agent_runtime import CODEX_AGENT_KEYS

    try:
        new, old = tomllib.loads(fresh), tomllib.loads(merged)
    except tomllib.TOMLDecodeError:
        return []
    unset = "none (the session's)"
    return [f"{key}: the brief's agent_runtime gives {new.get(key, unset)}, the file has {old.get(key, unset)}; "
            "--update keeps the file's value (edit it by hand, or re-render with --overwrite)"
            for key in CODEX_AGENT_KEYS if new.get(key) != old.get(key)]


__all__ = ["codex_runtime_key_drift", "post_merge_structural"]
