"""Structural ownership of a Goose recipe's top-level ``sub_recipes:`` key on merge.

Follow-up #15. The orchestrator recipe's ``sub_recipes`` list is a top-level YAML key with no
fence, so ``--update --merge`` (which fence-merges ``orchestrator.yaml`` because its
instructions carry template fences) preserved a stale on-disk list forever: delegation to a
since-removed tool agent stayed, and a newly added roster member never appeared.

The generic fence engine cannot own this key. A new fence is spliced after the nearest
preceding section's END marker, which sits *inside* the indented ``instructions: |`` block
scalar; a column-0 line there ends the scalar and corrupts the YAML. So the key is owned
structurally instead, by a **span**: the column-0 ``sub_recipes:`` line through the line before
the next column-0 key (plus the managed comment line directly above it). The span is replaced
with the fresh render's span, appended when absent, or removed when the fresh render has none.

Deliberately conservative:

- Any shape this module does not recognise — ``sub_recipes: []``, an inline comment, a
  duplicated key, nested content it cannot classify — produces a notice and **no edit**.
- After reconciling, two checks can roll the edit back (notice emitted): a structural invariant
  (the result must re-parse to exactly one ``sub_recipes`` span equal to the new block, with every
  other line unchanged), and the shallow regex checks of
  :func:`agentteams.frameworks.goose_recipe_validate._validate_recipe_yaml`. Neither is a full YAML
  parse (stdlib only), so the conservative span rules above are the main protection.
- Idempotent: reconciling an already-reconciled file returns it byte-identical.

Stdlib only; the codebase intentionally hand-parses YAML (see ``goose.py``).
"""

from __future__ import annotations

import re
from typing import Any

from agentteams.frameworks.goose_recipe_validate import _validate_recipe_yaml

#: Column-0 comment emitted directly above the key. Goose ignores comments; operators read it.
SUB_RECIPES_MANAGED_COMMENT = (
    "# agentteams-managed: sub_recipes (regenerated on --update; "
    "change delegation via the brief/roster)"
)
_MANAGED_PREFIX = "# agentteams-managed: sub_recipes"

_KEY_EXACT_RE = re.compile(r"^sub_recipes:[ \t]*$")
_KEY_ANY_RE = re.compile(r"^sub_recipes\s*:")
_RECIPE_MARKERS_RE = re.compile(r'^version:\s*"', re.MULTILINE)
_INSTRUCTIONS_RE = re.compile(r"^instructions:\s*\|", re.MULTILINE)
# A recognised entry line: optional list dash, a simple key, and a scalar value that is either
# quoted in full or a plain scalar carrying no `#` (an inline comment makes the shape unknown).
_SCALAR = r'(?:"(?:[^"\\]|\\.)*"|\'(?:[^\']|\'\')*\'|[^\s#"\'][^#]*?)'
_ENTRY_RE = re.compile(rf"^(?:[ \t]*-[ \t]+|[ \t]+)[A-Za-z_][\w-]*:(?:[ \t]+{_SCALAR})?[ \t]*$")
_NAME_RE = re.compile(rf"^[ \t]*-[ \t]+name:[ \t]+({_SCALAR})[ \t]*$")


class _Unrecognised(Exception):
    """Internal signal: the on-disk ``sub_recipes`` shape is not one this module edits."""


def is_goose_recipe(text: str) -> bool:
    """True when *text* looks like a Goose recipe (``version:`` + ``instructions: |``).

    Args:
        text: File content.

    Returns:
        Whether the reconcile applies to this file at all.
    """
    return bool(_RECIPE_MARKERS_RE.search(text) and _INSTRUCTIONS_RE.search(text))


def _span(lines: list[str]) -> tuple[int, int] | None:
    """Return the ``[start, end)`` line span owning ``sub_recipes``, or None when absent.

    Raises:
        _Unrecognised: on a duplicated key, a key with an inline value/comment, or a body line
            that is not a recognised ``key: scalar`` entry.
    """
    keys = [i for i, ln in enumerate(lines) if _KEY_ANY_RE.match(ln)]
    if not keys:
        return None
    if len(keys) > 1:
        raise _Unrecognised("the top-level sub_recipes key appears more than once")
    k = keys[0]
    if not _KEY_EXACT_RE.match(lines[k]):
        raise _Unrecognised(f"unrecognised key line {lines[k].strip()!r}")
    end = k + 1
    while end < len(lines):
        ln = lines[end]
        if ln.strip() and not ln[0].isspace() and not ln.startswith("-"):
            break
        end += 1
    # A column-0 comment followed by more indented/list lines means the list continues past a
    # comment this parser would otherwise treat as the end: unrecognised (never strand entries).
    nxt = end
    while nxt < len(lines) and (not lines[nxt].strip() or lines[nxt].startswith("#")):
        nxt += 1
    if nxt > end and nxt < len(lines) and any(ln.startswith("#") for ln in lines[end:nxt]) and (
            lines[nxt][0].isspace() or lines[nxt].startswith("-")):
        raise _Unrecognised("a column-0 comment interrupts the sub_recipes list")
    # Trailing blank lines belong to whatever follows, not to the list.
    while end > k + 1 and not lines[end - 1].strip():
        end -= 1
    for ln in lines[k + 1:end]:
        if ln.strip() and not _ENTRY_RE.match(ln):
            raise _Unrecognised(f"unrecognised sub_recipes entry {ln.strip()!r}")
    start = k - 1 if k > 0 and lines[k - 1].startswith(_MANAGED_PREFIX) else k
    return start, end


def _names(lines: list[str]) -> list[str]:
    """Return the ``- name:`` values inside a span, unquoted."""
    out: list[str] = []
    for ln in lines:
        m = _NAME_RE.match(ln)
        if m:
            out.append(m.group(1).strip().strip("\"'"))
    return out


def reconcile_sub_recipes(fresh: str, merged: str) -> tuple[str, list[str]]:
    """Make *merged*'s top-level ``sub_recipes`` span match *fresh*'s.

    Args:
        fresh: The freshly rendered recipe (authoritative for ``sub_recipes``).
        merged: The fence-merged on-disk recipe about to be written.

    Returns:
        ``(text, notices)``. ``text`` is *merged* unchanged when nothing differs, when either
        side is not a Goose recipe, when the on-disk shape is unrecognised, or when the edit
        would introduce a validation violation (rolled back). ``notices`` name the added and
        removed sub-recipe names, or why the key was left alone.

    Raises:
        Nothing: an unrecognised shape is reported as a notice, never raised.
    """
    if not (is_goose_recipe(fresh) and is_goose_recipe(merged)):
        return merged, []
    fresh_lines = fresh.splitlines()
    merged_lines = merged.splitlines()
    try:
        fresh_span = _span(fresh_lines)
    except _Unrecognised as exc:
        return merged, [f"sub_recipes: fresh render not reconcilable ({exc}); left unchanged"]
    try:
        disk_span = _span(merged_lines)
    except _Unrecognised as exc:
        return merged, [
            f"sub_recipes: on-disk shape not recognised ({exc}); left unchanged — "
            "rewrite it as a block list or delete the key and re-run --update --merge"
        ]
    if fresh_span is None and disk_span is None:
        return merged, []

    new_block: list[str] = []
    if fresh_span is not None:
        body = fresh_lines[fresh_span[0]:fresh_span[1]]
        if not body[0].startswith(_MANAGED_PREFIX):
            body = [SUB_RECIPES_MANAGED_COMMENT] + body
        new_block = body
    old_block = merged_lines[disk_span[0]:disk_span[1]] if disk_span else []
    if new_block == old_block:
        return merged, []

    if disk_span is None:
        out_lines = merged_lines + new_block
    else:
        out_lines = merged_lines[:disk_span[0]] + new_block + merged_lines[disk_span[1]:]
    text = "\n".join(out_lines).rstrip("\n") + "\n"

    try:  # structural invariant: exactly the new span, every other line untouched
        check = text.splitlines()
        span = _span(check)
        intact = (span is not None and check[span[0]:span[1]] == new_block
                  and check[:span[0]] + check[span[1]:]
                  == [ln for i, ln in enumerate(merged_lines)
                      if not (disk_span and disk_span[0] <= i < disk_span[1])])
    except _Unrecognised:
        intact = False
    if new_block and not intact:
        return merged, ["sub_recipes: reconcile rolled back — the result failed the structural "
                        "invariant; left unchanged"]

    before = set(_validate_recipe_yaml(merged))
    introduced = [v for v in _validate_recipe_yaml(text) if v not in before]
    if introduced:
        return merged, [
            f"sub_recipes: reconcile rolled back — it would introduce {introduced}; left unchanged"
        ]

    old_names, new_names = _names(old_block), _names(new_block)
    added = [n for n in new_names if n not in old_names]
    removed = [n for n in old_names if n not in new_names]
    notices: list[str] = []
    if added:
        notices.append(f"sub_recipes: added {', '.join(added)}")
    if removed:
        notices.append(
            f"sub_recipes: removed {', '.join(removed)} (kept in the merge backup; the key is "
            "agentteams-managed — change delegation via the brief/roster)"
        )
    if not added and not removed:
        notices.append("sub_recipes: entries regenerated from the current roster")
    return text, notices


_STRANDED_MARKER_RE = re.compile(r"^<!--\s*AGENTTEAMS:(BEGIN|END)\b")


def repair_stranded_markers(text: str) -> tuple[str, list[str]]:
    """Re-indent AGENTTEAMS markers stranded at column 0 inside a recipe's ``instructions: |`` block.

    An earlier merge inserted new sections before an indented marker by cutting at the marker itself, which
    left the marker at column 0 and ended the block scalar there (the recipe stopped parsing: researchteam's
    ``quality-auditor.yaml``). A column-0 line that is exactly such a marker, after ``instructions: |`` and before
    the next real top-level key, is moved back to the block's indentation.

    Args:
        text: A Goose recipe.

    Returns:
        ``(text, notices)``; unchanged when nothing is stranded or *text* is not a recipe.

    Raises:
        Nothing.
    """
    if not is_goose_recipe(text):
        return text, []
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if _INSTRUCTIONS_RE.match(ln)), None)
    if start is None:
        return text, []
    indent = next((ln[:len(ln) - len(ln.lstrip())] for ln in lines[start + 1:] if ln.strip() and ln[0].isspace()), "")
    if not indent:
        return text, []
    fixed = 0
    for i in range(start + 1, len(lines)):
        ln = lines[i]
        if _STRANDED_MARKER_RE.match(ln):
            lines[i] = indent + ln
            fixed += 1
        elif ln.strip() and not ln[0].isspace():
            break  # the next top-level key ends the block
    if not fixed:
        return text, []
    out = "\n".join(lines) + ("\n" if text.endswith("\n") else "")
    return out, [f"instructions: re-indented {fixed} AGENTTEAMS marker(s) stranded at column 0 (the recipe did not "
                 "parse as YAML)"]


_BEGIN_ANY_RE = re.compile(r"^\s*<!--\s*AGENTTEAMS:BEGIN\s+([\w.-]+)")


def _top_level_keys(lines: list[str]) -> list[str]:
    """The column-0 ``key:`` names of a recipe, in order."""
    return [m.group(1) for ln in lines for m in [re.match(r"^([A-Za-z_][\w-]*)\s*:", ln)] if m]


def _instructions_sids(text: str) -> set[str]:
    """Section ids fenced inside *text*'s ``instructions: |`` block."""
    lines = text.splitlines()
    inst = next((i for i, ln in enumerate(lines) if _INSTRUCTIONS_RE.match(ln)), None)
    if inst is None:
        return set()
    end = next((i for i in range(inst + 1, len(lines))
                if lines[i].strip() and not lines[i][0].isspace() and not lines[i].startswith("#")), len(lines))
    return {m.group(1) for ln in lines[inst + 1:end] for m in [_BEGIN_ANY_RE.match(ln)] if m}


def repair_misplaced_sections(text: str, fresh: str | None = None) -> tuple[str, list[str]]:
    """Move fenced sections stranded AFTER a recipe's ``instructions: |`` block back to its end.

    The merge's "no anchor on disk" fallback used to append a new section at the end of the FILE, under whatever
    top-level key came last (``extensions:``), so the recipe stopped parsing (researchteam's ``navigator.yaml``).
    Each complete ``BEGIN``..``END`` block found after the instructions block is moved, in order, to the end of it.

    A block is moved only when (@security, 2026-10-10): its section id is fenced inside *fresh*'s instructions
    (the render says it belongs there); no top-level key sits between its BEGIN and END; and it is not inside
    another key's block scalar (``prompt: |``, ``response: >``). After the move the recipe must keep exactly the
    same top-level keys, or nothing is changed.

    Args:
        text: A Goose recipe.
        fresh: The fresh render; without it nothing is moved.

    Returns:
        ``(text, notices)``; unchanged when nothing is misplaced, the shape is not recognised, or the move would
        drop a key or introduce a validation violation (rolled back with a notice).

    Raises:
        Nothing.
    """
    if fresh is None or not is_goose_recipe(text):
        return text, []
    belongs = _instructions_sids(fresh) - _instructions_sids(text)  # never duplicate a section already inside
    lines = text.splitlines()
    inst = next((i for i, ln in enumerate(lines) if _INSTRUCTIONS_RE.match(ln)), None)
    if inst is None:
        return text, []
    end = next((i for i in range(inst + 1, len(lines))
                if lines[i].strip() and not lines[i][0].isspace() and not lines[i].startswith("#")), None)
    if end is None:
        return text, []
    indent = next((ln[:len(ln) - len(ln.lstrip())] for ln in lines[inst + 1:end] if ln.strip()), "  ") or "  "
    moved, keep, i = [], lines[:end], end
    rest: list[str] = []
    while i < len(lines):
        m = _BEGIN_ANY_RE.match(lines[i])
        owner = next((lines[k] for k in range(i - 1, end - 1, -1)
                      if lines[k].strip() and not lines[k][0].isspace() and not lines[k].startswith(("#", "-"))), "")
        if m and m.group(1) in belongs and not re.search(r":\s*[|>][-+0-9]*\s*$", owner):
            sid = m.group(1)
            j = next((k for k in range(i + 1, len(lines))
                      if re.match(rf"^\s*<!--\s*AGENTTEAMS:END\s+{re.escape(sid)}\s*-->", lines[k])), None)
            if j is None:
                return text, [f"instructions: a section '{sid}' after the instructions block has no END; left unchanged"]
            if any(ln.strip() and not ln[0].isspace() and not ln.startswith(("#", "-", "<!--"))
                   for ln in lines[i + 1:j]):
                return text, [f"instructions: section '{sid}' spans a top-level key; left unchanged"]
            block = [ln if (not ln.strip() or ln.startswith(indent)) else indent + ln.lstrip() for ln in lines[i:j + 1]]
            moved.append((sid, block))
            while rest and not rest[-1].strip():
                rest.pop()
            i = j + 1
            while i < len(lines) and not lines[i].strip():
                i += 1
            continue
        rest.append(lines[i])
        i += 1
    if not moved:
        return text, []
    while keep and not keep[-1].strip():
        keep.pop()
    out_lines = list(keep)
    for _sid, block in moved:
        out_lines += [""] + block
    out_lines += [""] + rest
    out = "\n".join(out_lines).rstrip("\n") + "\n"
    if _top_level_keys(out.splitlines()) != _top_level_keys(lines):
        return text, ["instructions: moving misplaced sections rolled back — it would change the recipe's top-level keys"]
    before = set(_validate_recipe_yaml(text))
    introduced = [v for v in _validate_recipe_yaml(out) if v not in before]
    if introduced:
        return text, [f"instructions: moving misplaced sections rolled back — it would introduce {introduced}"]
    names = ", ".join(sid for sid, _ in moved)
    return out, [f"instructions: moved section(s) {names} back inside the instructions block (they were after "
                 "a later top-level key, so the recipe did not parse)"]


_EXT_KEY_RE = re.compile(r"^extensions\s*:")


def _key_span(lines: list[str], key_re: re.Pattern[str]) -> tuple[int, int] | None:
    """``[start, end)`` of a top-level key: its column-0 line through the line before the next column-0 key.

    Zero-indent ``- item`` lines and indented lines belong to the key; trailing blank lines do not.

    Raises:
        _Unrecognised: the key appears more than once.
    """
    keys = [i for i, ln in enumerate(lines) if key_re.match(ln)]
    if not keys:
        return None
    if len(keys) > 1:
        raise _Unrecognised("the key appears more than once")
    k = keys[0]
    end = k + 1
    while end < len(lines):
        ln = lines[end]
        if ln.strip() and not ln[0].isspace() and (ln.startswith("---") or not ln.startswith(("-", "#"))):
            break  # a top-level key, or a document marker, ends the span
        end += 1
    while end > k + 1 and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
        end -= 1
    return k, end


def _grant_map(extensions: list[dict[str, Any]] | None) -> dict[str, list[str] | None]:
    """Map each extension name to its ``available_tools`` allowlist, merging duplicates conservatively."""
    out: dict[str, list[str] | None] = {}
    for item in extensions or []:
        if not (isinstance(item, dict) and item.get("name")):
            continue
        name = str(item["name"])
        avail = item.get("available_tools")
        if name not in out:
            out[name] = list(avail) if avail is not None else None
        elif out[name] is not None:
            out[name] = None if avail is None else list(dict.fromkeys([*out[name], *avail]))
    return out


def goose_declared_exceeded(
    ext_list: list[dict[str, Any]],
    declared: frozenset[str],
    operator_ext_names: frozenset[str] = frozenset(),
) -> list[str]:
    """Return problems where *ext_list* exceeds *declared* tools (including ``agentteams_readfs`` allowlist)."""
    from agentteams.audit_agent_contract import _goose_exceeded
    from agentteams.frameworks.goose_tool_scoping import READFS_NAME, READFS_TOOLS

    exceeded = _goose_exceeded(ext_list, declared, operator_ext_names)
    grants = _grant_map(ext_list)
    if READFS_NAME in grants:
        rfs_tools = grants[READFS_NAME]
        extra_rfs = sorted(set(READFS_TOOLS) if rfs_tools is None else set(rfs_tools) - set(READFS_TOOLS))
        if extra_rfs:
            exceeded.append(f"{READFS_NAME} {', '.join(extra_rfs)}")
    return exceeded


def _extension_refusals(
    old_list: list[dict[str, Any]] | None,
    new_list: list[dict[str, Any]] | None,
    old_declared: frozenset[str] | None,
) -> list[str]:
    """Return refusal notices when *new_list* widens *old_list* or exceeds *old_declared*."""
    from agentteams.audit_agent_contract import _GOOSE_OPERATOR_TYPES
    from agentteams.frameworks.goose_recipe_read import UNPARSED
    from agentteams.frameworks.goose_tool_scoping import DISABLED, READFS_NAME

    if new_list is None:
        if old_list is not None:
            return [
                "extensions: refused to replace parsed extensions with fail-open (empty/null) extensions on "
                "--update --merge; kept on-disk extensions (use --overwrite to replace)"
            ]
        return []
    if any(isinstance(item, dict) and item.get("name") == UNPARSED for item in new_list):
        return [
            "extensions: refused to replace extensions with unrecognised shape on --update --merge; "
            "kept on-disk extensions (use --overwrite to replace)"
        ]

    old_grants = _grant_map(old_list)
    new_grants = _grant_map(new_list)
    refusals: list[str] = []

    widened = [
        name for name, old_tools in old_grants.items()
        if old_tools is not None and name in new_grants and new_grants[name] is None
    ]
    if widened:
        refusals.append(
            f"extensions: refused to widen scoped tool grants ({', '.join(widened)}) to unscoped on "
            "--update --merge; kept on-disk extensions (use --overwrite to replace)"
        )
    if READFS_NAME in old_grants and READFS_NAME not in new_grants:
        refusals.append(
            "extensions: refused to drop agentteams_readfs on --update --merge; "
            "kept on-disk extensions (use --overwrite to replace)"
        )

    if old_declared is not None:
        old_operator = frozenset(
            str(item["name"])
            for item in (old_list or [])
            if isinstance(item, dict)
            and item.get("name")
            and item["name"] != READFS_NAME
            and item.get("type") in _GOOSE_OPERATOR_TYPES
        )
        exceeded = goose_declared_exceeded(new_list, old_declared, old_operator)
        if exceeded:
            refusals.append(
                f"extensions: refused to widen grants beyond declared tools "
                f"({', '.join(sorted(old_declared)) or 'none'}) on --update --merge ({'; '.join(exceeded)}); "
                "kept on-disk extensions (use --overwrite to replace)"
            )

    if old_list is not None:
        was_unscoped_dev = ("developer" in old_grants and old_grants["developer"] is None) or (
            UNPARSED in old_grants
        )
        added_exts: list[str] = []
        added_tools: list[str] = []
        for name, new_tools in new_grants.items():
            if name in old_grants:
                old_tools = old_grants[name]
                if old_tools is not None and new_tools is not None:
                    extra = [t for t in new_tools if t not in old_tools and t != DISABLED]
                    if extra:
                        added_tools.append(f"{name} ({', '.join(extra)})")
            elif name == "analyze" and new_tools == [DISABLED]:
                continue
            elif name == READFS_NAME and was_unscoped_dev:
                continue
            else:
                added_exts.append(name)
        if added_exts:
            refusals.append(
                f"extensions: refused to add extension(s) ({', '.join(sorted(added_exts))}) not present in "
                "the base recipe on --update --merge; kept on-disk extensions (use --overwrite to replace)"
            )
        if added_tools:
            refusals.append(
                f"extensions: refused to add tool(s) ({'; '.join(added_tools)}) not present in "
                "the base recipe on --update --merge; kept on-disk extensions (use --overwrite to replace)"
            )

    return refusals


def _sync_declared_marker(
    text: str,
    old_declared: frozenset[str] | None,
    new_declared: frozenset[str] | None,
) -> str:
    """Keep ``# agentteams-declared-tools:`` aligned on accepted upgrades or strict narrowings (never widen)."""
    from agentteams.frameworks.goose_tool_scoping import DECLARED_MARKER

    if new_declared is None:
        return text
    if old_declared is None:
        line = f"{DECLARED_MARKER} {', '.join(sorted(new_declared)) or 'none'}\n"
        return re.sub(r"^(extensions\s*:)", line + r"\1", text, count=1, flags=re.MULTILINE)
    if new_declared < old_declared:
        line = f"{DECLARED_MARKER} {', '.join(sorted(new_declared)) or 'none'}"
        return re.sub(
            rf"^{re.escape(DECLARED_MARKER)}[ \t]*.*$",
            line,
            text,
            count=1,
            flags=re.MULTILINE,
        )
    return text


def reconcile_extensions(fresh: str, merged: str) -> tuple[str, list[str]]:
    """Make *merged*'s top-level ``extensions`` span match *fresh*'s (the recipe's tool grants follow the template).

    A recipe kept by the fence merge (its instructions are fenced on disk) would otherwise keep its on-disk
    ``extensions``/``available_tools`` forever, so a template fix that narrows a grant never reached it
    (@security, 2026-10-10). The grants are template-owned: derived from the agent's declared tools.

    Args:
        fresh: The freshly rendered recipe (authoritative for ``extensions``).
        merged: The fence-merged on-disk recipe about to be written.

    Returns:
        ``(text, notices)``: *merged* unchanged when the spans already match, when either side is not a recipe,
        when the fresh render has no ``extensions`` key (left alone: an absent key would load the user's
        configured extensions), or when the edit fails the checks below (rolled back with a notice).

    Raises:
        Nothing: an unrecognised shape is reported as a notice, never raised.
    """
    from agentteams.frameworks.goose_recipe_read import recipe_extension_grants
    from agentteams.frameworks.goose_tool_scoping import declared_from_marker

    if not (is_goose_recipe(fresh) and is_goose_recipe(merged)):
        return merged, []
    fresh_lines, merged_lines = fresh.splitlines(), merged.splitlines()
    try:
        fresh_span, disk_span = _key_span(fresh_lines, _EXT_KEY_RE), _key_span(merged_lines, _EXT_KEY_RE)
    except _Unrecognised as exc:
        return merged, [f"extensions: not reconcilable ({exc}); left unchanged — review the recipe's tool grants"]
    if fresh_span is None:
        return merged, []
    new_block = fresh_lines[fresh_span[0]:fresh_span[1]]
    old_block = merged_lines[disk_span[0]:disk_span[1]] if disk_span else []
    if new_block == old_block:
        return merged, []
    # Refuse silent widening or readfs removal on --update --merge: never add an extension or tool
    # that the base recipe lacked, never widen grants beyond the recipe's declared tools, never widen
    # a scoped grant to unscoped, and never drop agentteams_readfs (use --overwrite to replace).
    old_list = recipe_extension_grants(merged)
    new_list = recipe_extension_grants(fresh)
    old_declared = declared_from_marker(merged)
    new_declared = declared_from_marker(fresh)
    refusals = _extension_refusals(old_list, new_list, old_declared)
    if refusals:
        return merged, refusals
    old_grants = _grant_map(old_list)
    if disk_span is None:
        anchor = next((i for i, ln in enumerate(merged_lines) if _INSTRUCTIONS_RE.match(ln)), len(merged_lines))
        out_lines = merged_lines[:anchor] + new_block + merged_lines[anchor:]
    else:
        out_lines = merged_lines[:disk_span[0]] + new_block + merged_lines[disk_span[1]:]
    text = "\n".join(out_lines).rstrip("\n") + "\n"
    text = _sync_declared_marker(text, old_declared, new_declared)
    if recipe_extension_grants(text) != recipe_extension_grants(fresh):
        return merged, ["extensions: reconcile rolled back — the result did not reproduce the template's grants; "
                        "left unchanged — review the recipe's tool grants"]
    before = set(_validate_recipe_yaml(merged))
    introduced = [v for v in _validate_recipe_yaml(text) if v not in before]
    if introduced:
        return merged, [f"extensions: reconcile rolled back — it would introduce {introduced}; left unchanged"]
    new = _grant_map(recipe_extension_grants(text))
    changes = ([f"added {n}" for n in new if n not in old_grants]
               + [f"removed {n}" for n in old_grants if n not in new]
               + [f"{n} tools {old_grants[n]} -> {new[n]}"
                  for n in new if n in old_grants and old_grants[n] != new[n]])
    return text, [f"extensions: aligned with the template ({'; '.join(changes) or 'entries regenerated'})"]


def preserve_goose_recipe_grants(existing: str, fresh: str) -> tuple[str, list[str]]:
    """Preserve stricter on-disk grants/declared-tools when full-replacing an unfenced Goose recipe.

    Mirrors :func:`reconcile_extensions` for recipes that reach the machine-managed
    merge-overwrite path (because neither on-disk nor fresh carries ``AGENTTEAMS`` fences, e.g.
    ``team-builder.yaml``). Never widens on-disk extensions or ``# agentteams-declared-tools:``.
    """
    from agentteams.frameworks.goose_recipe_read import recipe_extension_grants
    from agentteams.frameworks.goose_tool_scoping import DECLARED_MARKER, declared_from_marker

    if not (is_goose_recipe(existing) and is_goose_recipe(fresh)):
        return fresh, []
    old_list = recipe_extension_grants(existing)
    new_list = recipe_extension_grants(fresh)
    old_declared = declared_from_marker(existing)
    new_declared = declared_from_marker(fresh)
    _reconciled, notices = reconcile_extensions(fresh, existing)
    if new_list is None and old_list is not None:
        notices = [
            "extensions: refused to replace parsed extensions with fail-open (missing/empty/null) extensions on "
            "--update --merge; kept on-disk extensions (use --overwrite to replace)"
        ]
    declared_widened = old_declared is not None and (new_declared is None or not (new_declared <= old_declared))
    ext_refused = any(
        n.startswith(("extensions: refused", "extensions: not reconcilable", "extensions: reconcile rolled back"))
        for n in notices
    )
    if not ext_refused and not declared_widened:
        return fresh, []
    if not ext_refused and declared_widened:
        out = re.sub(rf"^{re.escape(DECLARED_MARKER)}[^\n]*\n?", "", fresh, flags=re.MULTILINE)
        line = f"{DECLARED_MARKER} {', '.join(sorted(old_declared)) or 'none'}\n"
        out = re.sub(r"^(extensions\s*:)", line + r"\1", out, count=1, flags=re.MULTILINE)
        if declared_from_marker(out) != old_declared:
            return existing, [
                f"extensions: refused to widen declared tools ({', '.join(sorted(old_declared)) or 'none'}) on --update --merge"
            ]
        return out, [
            f"extensions: kept declared tools ({', '.join(sorted(old_declared)) or 'none'}) on --update --merge"
        ]

    existing_lines, fresh_lines = existing.splitlines(), fresh.splitlines()
    try:
        disk_span, fresh_span = _key_span(existing_lines, _EXT_KEY_RE), _key_span(fresh_lines, _EXT_KEY_RE)
    except _Unrecognised:
        return existing, notices
    if disk_span is None:
        return existing, notices

    old_block = existing_lines[disk_span[0]:disk_span[1]]
    if fresh_span is None:
        anchor = next((i for i, ln in enumerate(fresh_lines) if _INSTRUCTIONS_RE.match(ln)), len(fresh_lines))
        out_lines = fresh_lines[:anchor] + old_block + fresh_lines[anchor:]
    else:
        out_lines = fresh_lines[:fresh_span[0]] + old_block + fresh_lines[fresh_span[1]:]
    out = "\n".join(out_lines).rstrip("\n") + "\n"
    out = re.sub(rf"^{re.escape(DECLARED_MARKER)}[^\n]*\n?", "", out, flags=re.MULTILINE)
    if old_declared is not None:
        line = f"{DECLARED_MARKER} {', '.join(sorted(old_declared)) or 'none'}\n"
        out = re.sub(r"^(extensions\s*:)", line + r"\1", out, count=1, flags=re.MULTILINE)
    if (
        recipe_extension_grants(out) != old_list
        or declared_from_marker(out) != old_declared
    ):
        return existing, notices
    before = set(_validate_recipe_yaml(existing))
    if [v for v in _validate_recipe_yaml(out) if v not in before]:
        return existing, notices
    return out, notices


__all__ = ["SUB_RECIPES_MANAGED_COMMENT", "goose_declared_exceeded", "is_goose_recipe",
           "preserve_goose_recipe_grants", "reconcile_extensions", "reconcile_sub_recipes",
           "repair_misplaced_sections", "repair_stranded_markers"]
