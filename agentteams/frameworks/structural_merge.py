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
  (:func:`agentteams.frameworks._agents_md_rules.duplicate_rules_notice`), and the template's SECTION MANIFEST
  comment an older goose render left is dropped.
* Codex custom agents (``*.toml``): a ``model`` / ``model_reasoning_effort`` the brief now sets differently from the
  file is reported, never written (the file's top-level keys are kept, as a Claude ``model:`` line is; bl48-55), and
  so is any top-level key agentteams never writes (a hand-added ``model_provider``, say): reported, not removed.

Kept out of ``emit.py`` so that module stays clear of the CH-07 ceiling margin.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

from agentteams.agent_runtime import CODEX_AGENT_KEYS
from agentteams.frameworks._agents_md_rules import duplicate_rules_notice
from agentteams.frameworks._agents_md_slim import strip_deployed_template_manifest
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
        merged = strip_deployed_template_manifest(fresh, merged)
        merged, reorder_notice = _maybe_reorder_agents_md_governance(merged)
        if reorder_notice:
            notices.append(reorder_notice)
        notice = duplicate_rules_notice(fresh, merged)
        return merged, notices + ([notice] if notice else [])
    return merged, notices


def _maybe_reorder_agents_md_governance(text: str) -> tuple[str, str | None]:
    """Move out-of-order governance fences to the top of ``AGENTS.md`` when safe and within 24,000 B."""
    from agentteams import agents_md_order

    try:
        if not agents_md_order.governance_overruns(text):
            return text, None
        result = agents_md_order.reorder(text)
        if not result.moved or result.text == text:
            return text, None
        agents_md_order.verify_reorder(text, result.text)
        if agents_md_order._refusal(text, result.text, accept_truncated_project_rules=False) is not None:
            return text, None
    except ValueError:
        return text, None
    return result.text, (
        "moved governance sections to the top so they sit within Antigravity's 24,000 B read limit "
        f"({', '.join(result.moved)})"
    )


#: The top-level keys agentteams writes into a Codex custom agent (``codex.render_codex_agent_toml``).
_CODEX_AGENT_TOML_KEYS = frozenset({"name", "description", "developer_instructions", "sandbox_mode", *CODEX_AGENT_KEYS})


def codex_runtime_key_drift(fresh: str, merged: str) -> list[str]:
    """Report a Codex agent's runtime-key drift and any top-level key agentteams never writes.

    The fence merge keeps a TOML file's top-level keys, so a brief change to ``model`` / ``model_reasoning_effort``
    would otherwise reach new teams only, with nothing said: each differing key is reported, not written (adopt it by
    hand or with ``--overwrite``). A key outside the ones the adapter writes (a hand-added ``model_provider`` or
    ``profile``, which would route the agent's traffic or settings elsewhere) is reported on every update and never
    removed (@security C1, bl48-55). Every value is shown with ``repr``.

    Args:
        fresh: The fresh render.
        merged: The fence-merged content about to be written.

    Returns:
        One notice per differing or foreign key; one notice when the merged file does not parse as TOML; none when the
        fresh render does not parse (nothing to compare against).

    Raises:
        Nothing: a TOML parse error is turned into a notice or an empty list.
    """
    try:
        new = tomllib.loads(fresh)
    except tomllib.TOMLDecodeError:
        return []
    try:
        old = tomllib.loads(merged)
    except tomllib.TOMLDecodeError as exc:
        return [f"the on-disk Codex agent is not valid TOML ({exc}), so its model, model_reasoning_effort and other "
                "top-level keys could not be checked"]
    unset = "none (the session's)"
    notices = [f"{key}: the brief's agent_runtime gives {new.get(key, unset)!r}, the file has "
               f"{old.get(key, unset)!r}; --update keeps the file's value (edit it by hand, or re-render with "
               "--overwrite)" for key in CODEX_AGENT_KEYS if new.get(key) != old.get(key)]
    notices += [f"{key}: the file sets {old[key]!r}, a key agentteams never writes into a Codex agent; --update "
                "reports it and does not remove it (review it, and delete it by hand if it is not intended)"
                for key in sorted(set(old) - _CODEX_AGENT_TOML_KEYS)]
    return notices


__all__ = ["codex_runtime_key_drift", "post_merge_structural"]
